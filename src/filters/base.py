from __future__ import annotations

from abc import ABC, abstractmethod

from src.allium_client import AlliumClient
from src.models import FilterResult
from config.settings import Settings


class BaseFilter(ABC):
    """Base class for all insider-detection filters."""

    name: str = "base"
    description: str = ""

    def __init__(self, client: AlliumClient, settings: Settings):
        self.client = client
        self.settings = settings

    @abstractmethod
    async def evaluate(
        self, wallets: list[str], lookback_days: int
    ) -> dict[str, FilterResult]:
        """Run this filter against a batch of wallets.

        Returns a dict mapping wallet address -> FilterResult.
        Wallets not present in the result are considered untriggered (score 0).
        """
        ...

    def _sql(self, filename: str) -> str:
        """Load a SQL template from src/queries/."""
        import importlib.resources as pkg_resources
        from pathlib import Path

        path = Path(__file__).resolve().parent.parent / "queries" / filename
        return path.read_text()

    def _format_wallet_list(self, wallets: list[str]) -> str:
        """Format wallet addresses for SQL IN clause."""
        return ", ".join(f"'{w.lower()}'" for w in wallets)
