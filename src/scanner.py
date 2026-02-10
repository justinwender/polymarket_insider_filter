from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from src.allium_client import AlliumClient
from src.models import FilterResult, FlaggedWallet, ScanResult
from src.scorer import build_flagged_wallet
from src.filters.base import BaseFilter
from src.filters.new_wallet import NewWalletFilter
from src.filters.large_first_bet import LargeFirstBetFilter
from src.filters.late_timing import LateTimingFilter
from src.filters.fast_withdrawal import FastWithdrawalFilter
from src.filters.market_selection import MarketSelectionFilter
from src.filters.win_rate import WinRateFilter
from src.filters.no_hedging import NoHedgingFilter
from src.filters.concentrated import ConcentratedFilter
from src.filters.funding_cluster import FundingClusterFilter
from src.filters.liquidity_ratio import LiquidityRatioFilter
from config.settings import Settings

logger = logging.getLogger(__name__)


def _load_sql(name: str) -> str:
    from pathlib import Path
    return (Path(__file__).resolve().parent / "queries" / name).read_text()


class Scanner:
    """Orchestrates the full scan pipeline."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = AlliumClient(
            api_key=settings.allium_api_key,
            base_url=settings.allium_base_url,
            poll_interval=settings.allium_poll_interval_seconds,
            max_poll_seconds=settings.allium_max_poll_seconds,
        )
        self.filters: list[BaseFilter] = [
            NewWalletFilter(self.client, settings),
            LargeFirstBetFilter(self.client, settings),
            LateTimingFilter(self.client, settings),
            FastWithdrawalFilter(self.client, settings),
            MarketSelectionFilter(self.client, settings),
            WinRateFilter(self.client, settings),
            NoHedgingFilter(self.client, settings),
            ConcentratedFilter(self.client, settings),
            FundingClusterFilter(self.client, settings),
            LiquidityRatioFilter(self.client, settings),
        ]

    async def scan(
        self,
        lookback_days: int | None = None,
        market_slugs: list[str] | None = None,
        min_confidence: float = 25.0,
    ) -> ScanResult:
        lookback = lookback_days or self.settings.lookback_days
        scan_start = datetime.now(timezone.utc)

        # Step 1: Fetch candidate wallets
        logger.info("Fetching candidate wallets (lookback=%dd)...", lookback)
        candidates = await self._fetch_candidates(lookback, market_slugs)
        wallet_addresses = [c["wallet"] for c in candidates]
        logger.info("Found %d candidate wallets", len(wallet_addresses))

        if not wallet_addresses:
            return ScanResult(
                scan_start=scan_start,
                scan_end=datetime.now(timezone.utc),
                lookback_days=lookback,
                total_wallets_scanned=0,
                flagged_wallets=[],
            )

        # Step 2: Run all filters in parallel, in batches to respect query limits
        all_filter_results = await self._run_all_filters(wallet_addresses, lookback)

        # Step 3: Score and build flagged wallets
        candidate_map = {c["wallet"]: c for c in candidates}
        flagged: list[FlaggedWallet] = []
        for wallet in wallet_addresses:
            wallet_results: list[FilterResult] = []
            for filter_name, result_map in all_filter_results.items():
                if wallet in result_map:
                    wallet_results.append(result_map[wallet])
                else:
                    wallet_results.append(FilterResult(
                        name=filter_name, triggered=False, sub_score=0.0
                    ))

            fw = build_flagged_wallet(
                wallet=wallet,
                filter_results=wallet_results,
                weights=self.settings.weights,
                candidate_info=candidate_map.get(wallet, {}),
            )
            if fw.confidence_score >= min_confidence:
                flagged.append(fw)

        flagged.sort(key=lambda w: w.confidence_score, reverse=True)

        scan_end = datetime.now(timezone.utc)
        return ScanResult(
            scan_start=scan_start,
            scan_end=scan_end,
            lookback_days=lookback,
            total_wallets_scanned=len(wallet_addresses),
            flagged_wallets=flagged,
        )

    async def _fetch_candidates(
        self, lookback_days: int, market_slugs: list[str] | None
    ) -> list[dict]:
        sql = _load_sql("candidate_wallets.sql")
        sql = sql.replace("{{lookback_days}}", str(lookback_days))
        sql = sql.replace("{{min_wallet_volume}}", str(self.settings.thresholds.min_bet_size_usd))
        sql = sql.replace("{{min_market_volume}}", str(self.settings.min_market_volume_usd))

        if market_slugs:
            slug_filter = " AND t.market_slug IN (" + ", ".join(f"'{s}'" for s in market_slugs) + ")"
            sql = sql.replace("ORDER BY total_volume_usd", slug_filter + "\nORDER BY total_volume_usd")

        return await self.client.run_sql(sql)

    async def _run_all_filters(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, dict[str, FilterResult]]:
        """Run all filters concurrently. Returns {filter_name: {wallet: FilterResult}}."""
        batch_size = self.settings.scan_batch_size
        all_results: dict[str, dict[str, FilterResult]] = {}

        # Process wallets in batches to avoid SQL IN clause limits
        for i in range(0, len(wallets), batch_size):
            batch = wallets[i : i + batch_size]
            tasks = [f.evaluate(batch, lookback_days) for f in self.filters]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            for filt, result in zip(self.filters, batch_results):
                if isinstance(result, Exception):
                    logger.error("Filter %s failed: %s", filt.name, result)
                    continue
                if filt.name not in all_results:
                    all_results[filt.name] = {}
                all_results[filt.name].update(result)

        return all_results

    async def close(self) -> None:
        await self.client.close()
