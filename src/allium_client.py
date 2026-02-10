from __future__ import annotations

import asyncio
import logging
import time

import httpx

logger = logging.getLogger(__name__)


class AlliumError(Exception):
    pass


class AlliumQueryTimeout(AlliumError):
    pass


class AlliumClient:
    """Async client for Allium Explorer API.

    Workflow:
      1. Create a query run for a saved query (by query_id) or for raw SQL.
      2. Poll until the run reaches 'success' or 'failed'.
      3. Fetch and return the result rows.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.allium.so/api/v1/explorer",
        poll_interval: float = 2.0,
        max_poll_seconds: float = 300.0,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.poll_interval = poll_interval
        self.max_poll_seconds = max_poll_seconds
        self._client: httpx.AsyncClient | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=60, headers=self.headers)
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ── Query execution (saved query ID) ──────────────────────────

    async def run_saved_query(
        self, query_id: str, params: dict | None = None
    ) -> list[dict]:
        client = await self._get_client()
        body: dict = {"query_id": query_id}
        if params:
            body["parameters"] = params

        resp = await client.post(f"{self.base_url}/query-runs", json=body)
        resp.raise_for_status()
        run_id = resp.json()["run_id"]
        logger.info("Created query run %s for saved query %s", run_id, query_id)

        await self._poll_until_done(run_id)
        return await self._fetch_results(run_id)

    # ── Query execution (raw SQL) ─────────────────────────────────

    async def run_sql(self, sql: str, params: dict | None = None) -> list[dict]:
        """Execute raw SQL through Allium Explorer.

        Allium's Explorer API exposes a /queries/run endpoint that accepts
        inline SQL. If that endpoint is unavailable on your plan, save the
        query in the Explorer UI first and use run_saved_query() instead.
        """
        client = await self._get_client()
        body: dict = {"sql": sql}
        if params:
            body["parameters"] = params

        resp = await client.post(f"{self.base_url}/queries/run", json=body)
        if resp.status_code == 404 or resp.status_code == 403:
            raise AlliumError(
                "Raw SQL endpoint not available. Save the query in Allium "
                "Explorer UI and use run_saved_query(query_id) instead. "
                f"HTTP {resp.status_code}: {resp.text}"
            )
        resp.raise_for_status()
        data = resp.json()

        # The /queries/run endpoint may return results inline or a run_id.
        if "data" in data:
            return data["data"]
        run_id = data.get("run_id")
        if not run_id:
            raise AlliumError(f"Unexpected response: {data}")
        await self._poll_until_done(run_id)
        return await self._fetch_results(run_id)

    # ── Polling ───────────────────────────────────────────────────

    async def _poll_until_done(self, run_id: str) -> None:
        client = await self._get_client()
        start = time.monotonic()
        while True:
            elapsed = time.monotonic() - start
            if elapsed > self.max_poll_seconds:
                raise AlliumQueryTimeout(
                    f"Query run {run_id} did not complete within {self.max_poll_seconds}s"
                )
            resp = await client.get(f"{self.base_url}/query-runs/{run_id}/status")
            resp.raise_for_status()
            status = resp.json().get("status", "")
            logger.debug("Run %s status: %s (%.0fs elapsed)", run_id, status, elapsed)

            if status == "success":
                return
            if status == "failed":
                raise AlliumError(f"Query run {run_id} failed: {resp.json()}")
            if status == "canceled":
                raise AlliumError(f"Query run {run_id} was canceled")

            await asyncio.sleep(self.poll_interval)

    # ── Results ───────────────────────────────────────────────────

    async def _fetch_results(self, run_id: str) -> list[dict]:
        client = await self._get_client()
        resp = await client.get(f"{self.base_url}/query-runs/{run_id}/results")
        resp.raise_for_status()
        data = resp.json()
        return data.get("data", data.get("rows", []))
