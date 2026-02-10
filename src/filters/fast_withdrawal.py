from __future__ import annotations

from collections import defaultdict

from src.filters.base import BaseFilter
from src.models import FilterResult


class FastWithdrawalFilter(BaseFilter):
    name = "fast_withdrawal"
    description = "Funds withdrawn within N minutes after market resolution"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold_min = self.settings.thresholds.fast_withdrawal_minutes
        sql = self._sql("withdrawals.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))
        sql = sql.replace("{{max_minutes_after_resolution}}", str(threshold_min))

        rows = await self.client.run_sql(sql)

        wallet_withdrawals: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            wallet_withdrawals[row["wallet"]].append(row)

        results: dict[str, FilterResult] = {}
        for wallet, wds in wallet_withdrawals.items():
            fastest = min(wds, key=lambda w: w.get("minutes_after_resolution", 9999))
            minutes = fastest.get("minutes_after_resolution", 9999)
            amount = float(fastest.get("usdc_amount", 0))
            triggered = minutes <= threshold_min
            sub_score = max(0.0, 1.0 - (minutes / threshold_min)) if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Withdrew ${amount:,.0f} {minutes:.0f}min after resolution" if triggered else "",
                data={
                    "minutes_after_resolution": minutes,
                    "usdc_amount": amount,
                    "market": fastest.get("market_slug", ""),
                },
            )
        return results
