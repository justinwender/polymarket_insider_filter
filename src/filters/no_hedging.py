from __future__ import annotations

from collections import defaultdict

from src.filters.base import BaseFilter
from src.models import FilterResult


class NoHedgingFilter(BaseFilter):
    name = "no_hedging"
    description = "Single directional bet per market, no DCA"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        sql = self._sql("hedging.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{lookback_days}}", str(lookback_days))

        rows = await self.client.run_sql(sql)

        # Group by wallet across all their markets
        wallet_data: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            wallet_data[row["wallet"]].append(row)

        results: dict[str, FilterResult] = {}
        for wallet, markets in wallet_data.items():
            all_single_direction = all(
                int(m.get("distinct_outcomes", 0)) == 1 for m in markets
            )
            all_single_entry = all(
                int(m.get("num_entries", 0)) == 1 for m in markets
            )
            num_markets = len(markets)
            triggered = all_single_direction and all_single_entry and num_markets >= 1
            sub_score = 1.0 if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"No hedging: single entry on all {num_markets} markets" if triggered else "",
                data={
                    "all_single_direction": all_single_direction,
                    "all_single_entry": all_single_entry,
                    "num_markets": num_markets,
                },
            )
        return results
