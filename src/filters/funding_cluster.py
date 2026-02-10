from __future__ import annotations

from collections import defaultdict

from src.filters.base import BaseFilter
from src.models import FilterResult


class FundingClusterFilter(BaseFilter):
    name = "funding_cluster"
    description = "Multiple flagged wallets funded from the same source"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        sql = self._sql("funding.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))

        rows = await self.client.run_sql(sql)

        # Group by funder: if a funder appears for 2+ wallets, flag them all
        funder_to_wallets: dict[str, list[str]] = defaultdict(list)
        wallet_funders: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            funder_to_wallets[row["funder"]].append(row["wallet"])
            wallet_funders[row["wallet"]].append(row)

        # Find funders linked to multiple candidate wallets
        shared_funders = {
            funder: wals
            for funder, wals in funder_to_wallets.items()
            if len(set(wals)) >= 2
        }
        flagged_wallets = set()
        for wals in shared_funders.values():
            flagged_wallets.update(wals)

        results: dict[str, FilterResult] = {}
        for wallet in wallets:
            wl = wallet.lower()
            triggered = wl in flagged_wallets
            cluster_size = 0
            if triggered:
                for funder, wals in shared_funders.items():
                    if wl in wals:
                        cluster_size = max(cluster_size, len(set(wals)))
            sub_score = min(1.0, cluster_size / 5.0) if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Funding cluster: {cluster_size} wallets share a funder" if triggered else "",
                data={"cluster_size": cluster_size},
            )
        return results
