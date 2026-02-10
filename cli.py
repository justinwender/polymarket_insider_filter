#!/usr/bin/env python3
"""CLI entry point for the Polymarket Insider Trade Scanner."""
from __future__ import annotations

import asyncio
import sys

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text

from config.settings import Settings
from src.models import Confidence, ScanResult, FlaggedWallet
from src.scanner import Scanner

app = typer.Typer(
    name="polymarket-insider",
    help="Detect potential insider trading on Polymarket via Allium.",
)
console = Console()


def _render_scan(result: ScanResult) -> None:
    """Render scan results to the terminal using rich."""
    by_tier = result.by_confidence
    header = Text()
    header.append("POLYMARKET INSIDER TRADE SCANNER\n", style="bold white")
    header.append(
        f"Scan: {result.scan_start:%Y-%m-%d %H:%M} - {result.scan_end:%H:%M} UTC\n"
    )
    header.append(f"Lookback: {result.lookback_days} days | ")
    header.append(f"Wallets scanned: {result.total_wallets_scanned} | ")
    header.append(f"Flagged: {len(result.flagged_wallets)}\n")
    header.append(f"  HIGH: {len(by_tier[Confidence.HIGH])}  ", style="bold red")
    header.append(f"  MEDIUM: {len(by_tier[Confidence.MEDIUM])}  ", style="bold yellow")
    header.append(f"  LOW: {len(by_tier[Confidence.LOW])}  ", style="dim")

    console.print(Panel(header, border_style="blue"))

    if not result.flagged_wallets:
        console.print("[green]No suspicious wallets detected.[/green]")
        return

    for fw in result.flagged_wallets:
        _render_wallet(fw)


def _render_wallet(fw: FlaggedWallet) -> None:
    """Render a single flagged wallet."""
    tier = fw.confidence_tier
    if tier == Confidence.HIGH:
        style = "bold red"
        border = "red"
    elif tier == Confidence.MEDIUM:
        style = "bold yellow"
        border = "yellow"
    else:
        style = "dim"
        border = "white"

    body = Text()
    body.append(f"Confidence: {tier.value} ({fw.confidence_score}/100)\n", style=style)
    body.append(f"Wallet:     {fw.address}\n")
    body.append(f"Market:     {fw.market_question or fw.market_slug}\n")
    body.append(f"Volume:     ${fw.total_volume_usd:,.0f}")
    if fw.pnl_usd:
        sign = "+" if fw.pnl_usd > 0 else ""
        body.append(f" | P&L: {sign}${fw.pnl_usd:,.0f}")
    body.append("\n")

    flags = fw.flag_summary
    if flags:
        body.append("Flags:      ")
        for i, flag in enumerate(flags):
            body.append(f"[{flag}]", style="bold")
            if i < len(flags) - 1:
                body.append(" ")
        body.append("\n")

    console.print(Panel(body, border_style=border))


def _render_wallet_detail(fw: FlaggedWallet) -> None:
    """Render detailed filter breakdown for a single wallet."""
    _render_wallet(fw)

    table = Table(title="Filter Breakdown", show_lines=True)
    table.add_column("Filter", style="cyan")
    table.add_column("Triggered", justify="center")
    table.add_column("Score", justify="right")
    table.add_column("Detail")

    for fr in fw.filter_results:
        triggered_str = "[bold green]YES[/bold green]" if fr.triggered else "[dim]no[/dim]"
        table.add_row(fr.name, triggered_str, f"{fr.sub_score:.2f}", fr.detail)

    console.print(table)


@app.command()
def scan(
    lookback_days: int = typer.Option(30, "--days", "-d", help="Lookback period in days"),
    market: list[str] = typer.Option([], "--market", "-m", help="Filter to specific market slugs"),
    min_confidence: float = typer.Option(25.0, "--min-confidence", "-c", help="Minimum confidence score (0-100)"),
    top_n: int = typer.Option(50, "--top", "-n", help="Show top N results"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed filter breakdown"),
) -> None:
    """Run a full scan for suspicious wallets."""
    settings = Settings()
    if not settings.allium_api_key:
        console.print("[red]Error: ALLIUM_API_KEY not set. Add it to .env or environment.[/red]")
        raise typer.Exit(1)

    async def _run() -> ScanResult:
        scanner = Scanner(settings)
        try:
            return await scanner.scan(
                lookback_days=lookback_days,
                market_slugs=market or None,
                min_confidence=min_confidence,
            )
        finally:
            await scanner.close()

    with console.status("[bold blue]Scanning Polymarket for suspicious activity..."):
        result = asyncio.run(_run())

    result.flagged_wallets = result.flagged_wallets[:top_n]

    if verbose:
        for fw in result.flagged_wallets:
            _render_wallet_detail(fw)
    else:
        _render_scan(result)


@app.command()
def wallet(
    address: str = typer.Argument(..., help="Wallet address to analyze"),
    lookback_days: int = typer.Option(30, "--days", "-d", help="Lookback period in days"),
) -> None:
    """Analyze a specific wallet for insider trading signals."""
    settings = Settings()
    if not settings.allium_api_key:
        console.print("[red]Error: ALLIUM_API_KEY not set. Add it to .env or environment.[/red]")
        raise typer.Exit(1)

    async def _run() -> FlaggedWallet | None:
        scanner = Scanner(settings)
        try:
            result = await scanner.scan(
                lookback_days=lookback_days,
                min_confidence=0,
            )
            for fw in result.flagged_wallets:
                if fw.address.lower() == address.lower():
                    return fw
            return None
        finally:
            await scanner.close()

    with console.status(f"[bold blue]Analyzing wallet {address[:10]}..."):
        fw = asyncio.run(_run())

    if fw is None:
        console.print(f"[yellow]Wallet {address} not found in candidate set or has no flags.[/yellow]")
        return

    _render_wallet_detail(fw)


@app.command()
def export(
    lookback_days: int = typer.Option(30, "--days", "-d"),
    min_confidence: float = typer.Option(25.0, "--min-confidence", "-c"),
    output: str = typer.Option("results.json", "--output", "-o", help="Output file path"),
    fmt: str = typer.Option("json", "--format", "-f", help="Output format: json or csv"),
) -> None:
    """Export scan results to JSON or CSV."""
    import json
    import csv
    from dataclasses import asdict

    settings = Settings()
    if not settings.allium_api_key:
        console.print("[red]Error: ALLIUM_API_KEY not set.[/red]")
        raise typer.Exit(1)

    async def _run() -> ScanResult:
        scanner = Scanner(settings)
        try:
            return await scanner.scan(
                lookback_days=lookback_days,
                min_confidence=min_confidence,
            )
        finally:
            await scanner.close()

    with console.status("[bold blue]Scanning..."):
        result = asyncio.run(_run())

    if fmt == "json":
        data = []
        for fw in result.flagged_wallets:
            entry = {
                "wallet": fw.address,
                "market": fw.market_question or fw.market_slug,
                "confidence_score": fw.confidence_score,
                "confidence_tier": fw.confidence_tier.value,
                "total_volume_usd": fw.total_volume_usd,
                "flags": fw.flag_summary,
                "filter_details": [
                    {"name": fr.name, "triggered": fr.triggered, "score": fr.sub_score, "detail": fr.detail}
                    for fr in fw.filter_results
                ],
            }
            data.append(entry)
        with open(output, "w") as f:
            json.dump(data, f, indent=2, default=str)

    elif fmt == "csv":
        with open(output, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["wallet", "market", "confidence_score", "confidence_tier", "volume_usd", "flags"])
            for fw in result.flagged_wallets:
                writer.writerow([
                    fw.address,
                    fw.market_question or fw.market_slug,
                    fw.confidence_score,
                    fw.confidence_tier.value,
                    fw.total_volume_usd,
                    "; ".join(fw.flag_summary),
                ])
    else:
        console.print(f"[red]Unknown format: {fmt}[/red]")
        raise typer.Exit(1)

    console.print(f"[green]Results exported to {output}[/green]")


if __name__ == "__main__":
    app()
