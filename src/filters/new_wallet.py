from __future__ import annotations

from src.filters.base import BaseFilter
from src.models import FilterResult


class NewWalletFilter(BaseFilter):
    name = "new_wallet"
    description = "Wallet age < N days at time of first Polymarket trade"

    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        threshold = self.settings.thresholds.wallet_age_days
        sql = self._sql("wallet_age.sql")
        sql = sql.replace("{{wallets}}", self._format_wallet_list(wallets))
        sql = sql.replace("{{max_age_days}}", str(threshold))

        rows = await self.client.run_sql(sql)
        results: dict[str, FilterResult] = {}
        for row in rows:
            wallet = row["wallet"]
            age = row.get("wallet_age_days") or 999
            triggered = age < threshold
            # Score: 1.0 at age=0, linearly decreasing to 0.0 at threshold
            sub_score = max(0.0, 1.0 - (age / threshold)) if triggered else 0.0
            results[wallet] = FilterResult(
                name=self.name,
                triggered=triggered,
                sub_score=sub_score,
                detail=f"Wallet age: {age}d" if triggered else "",
                data={"wallet_age_days": age},
            )
        return results
