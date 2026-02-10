from pydantic_settings import BaseSettings
from pydantic import Field


class FilterThresholds(BaseSettings):
    wallet_age_days: int = 30
    large_first_bet_usd: float = 25_000
    late_bet_hours: int = 12
    fast_withdrawal_minutes: int = 60
    win_rate_threshold: float = 0.70
    win_rate_min_bets: int = 3
    min_bet_size_usd: float = 100
    concentrated_max_markets: int = 3
    concentrated_min_volume_usd: float = 10_000
    liquidity_ratio_threshold: float = 0.10
    price_impact_threshold: float = 0.05


class FilterWeights(BaseSettings):
    new_wallet: float = 0.10
    large_first_bet: float = 0.15
    late_timing: float = 0.20
    fast_withdrawal: float = 0.15
    binary_only: float = 0.05
    win_rate: float = 0.20
    no_hedging: float = 0.05
    concentrated: float = 0.03
    funding_cluster: float = 0.02
    liquidity_ratio: float = 0.03
    price_impact: float = 0.02


class Settings(BaseSettings):
    allium_api_key: str = Field(default="", alias="ALLIUM_API_KEY")
    allium_base_url: str = "https://api.allium.so/api/v1/explorer"
    allium_poll_interval_seconds: float = 2.0
    allium_max_poll_seconds: float = 300.0

    polymarket_gamma_url: str = "https://gamma-api.polymarket.com"

    lookback_days: int = 30
    min_market_volume_usd: float = 50_000
    scan_batch_size: int = 100

    thresholds: FilterThresholds = FilterThresholds()
    weights: FilterWeights = FilterWeights()

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
