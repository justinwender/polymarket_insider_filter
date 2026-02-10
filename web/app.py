"""FastAPI web dashboard for Polymarket Insider Trade Scanner."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from config.settings import Settings
from src.models import Confidence, ScanResult
from src.scanner import Scanner

app = FastAPI(title="Polymarket Insider Scanner", version="1.0.0")

WEB_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
templates = Jinja2Templates(directory=WEB_DIR / "templates")

# Cache the latest scan result in memory
_latest_scan: ScanResult | None = None


async def _run_scan(
    lookback_days: int = 30,
    market_slugs: list[str] | None = None,
    min_confidence: float = 25.0,
) -> ScanResult:
    settings = Settings()
    scanner = Scanner(settings)
    try:
        return await scanner.scan(
            lookback_days=lookback_days,
            market_slugs=market_slugs,
            min_confidence=min_confidence,
        )
    finally:
        await scanner.close()


@app.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    min_confidence: float = Query(25.0, ge=0, le=100),
):
    global _latest_scan
    _latest_scan = await _run_scan(lookback_days=days, min_confidence=min_confidence)
    by_tier = _latest_scan.by_confidence
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "scan": _latest_scan,
            "high": by_tier[Confidence.HIGH],
            "medium": by_tier[Confidence.MEDIUM],
            "low": by_tier[Confidence.LOW],
        },
    )


@app.get("/api/scan", response_class=JSONResponse)
async def api_scan(
    days: int = Query(30, ge=1, le=365),
    min_confidence: float = Query(25.0, ge=0, le=100),
    market: str | None = Query(None),
):
    market_slugs = [m.strip() for m in market.split(",")] if market else None
    result = await _run_scan(
        lookback_days=days,
        market_slugs=market_slugs,
        min_confidence=min_confidence,
    )
    return {
        "scan_start": result.scan_start.isoformat(),
        "scan_end": result.scan_end.isoformat(),
        "lookback_days": result.lookback_days,
        "total_wallets_scanned": result.total_wallets_scanned,
        "flagged_count": len(result.flagged_wallets),
        "wallets": [
            {
                "address": fw.address,
                "market": fw.market_question or fw.market_slug,
                "confidence_score": fw.confidence_score,
                "confidence_tier": fw.confidence_tier.value,
                "volume_usd": fw.total_volume_usd,
                "flags": fw.flag_summary,
                "filters": [
                    {
                        "name": fr.name,
                        "triggered": fr.triggered,
                        "score": fr.sub_score,
                        "detail": fr.detail,
                    }
                    for fr in fw.filter_results
                ],
            }
            for fw in result.flagged_wallets
        ],
    }


@app.get("/api/wallet/{address}", response_class=JSONResponse)
async def api_wallet(address: str, days: int = Query(30)):
    result = await _run_scan(lookback_days=days, min_confidence=0)
    for fw in result.flagged_wallets:
        if fw.address.lower() == address.lower():
            return {
                "address": fw.address,
                "market": fw.market_question or fw.market_slug,
                "confidence_score": fw.confidence_score,
                "confidence_tier": fw.confidence_tier.value,
                "volume_usd": fw.total_volume_usd,
                "flags": fw.flag_summary,
                "filters": [
                    {
                        "name": fr.name,
                        "triggered": fr.triggered,
                        "score": fr.sub_score,
                        "detail": fr.detail,
                    }
                    for fr in fw.filter_results
                ],
            }
    return JSONResponse({"error": "Wallet not found in candidate set"}, status_code=404)
