-- Fetch candidate wallets: wallets with significant volume in the lookback period
-- on binary markets with sufficient total market volume.
-- Parameters: lookback_days, min_wallet_volume, min_market_volume
SELECT
    t.maker                                     AS wallet,
    COUNT(DISTINCT t.event_name)                AS num_markets,
    COUNT(*)                                     AS num_trades,
    SUM(t.usd_collateral_amount)                AS total_volume_usd,
    MIN(t.block_timestamp)                      AS first_trade_time,
    MAX(t.block_timestamp)                      AS last_trade_time
FROM polygon.predictions.trades t
INNER JOIN polygon.predictions.markets m
    ON t.market_slug = m.market_slug
WHERE t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
  AND m.outcome_count = 2                       -- binary markets only
  AND m.volume_usd >= {{min_market_volume}}     -- sufficient market volume
GROUP BY t.maker
HAVING SUM(t.usd_collateral_amount) >= {{min_wallet_volume}}
ORDER BY total_volume_usd DESC
LIMIT 5000;
