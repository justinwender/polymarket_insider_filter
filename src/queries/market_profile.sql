-- F5: Market selection profile — what fraction of a wallet's trades are on
-- high-volume binary markets.
-- Parameters: wallets, lookback_days, min_market_volume
SELECT
    t.maker AS wallet,
    COUNT(*) AS total_trades,
    SUM(CASE WHEN m.outcome_count = 2 AND m.volume_usd >= {{min_market_volume}}
             THEN 1 ELSE 0 END) AS high_stakes_binary_trades,
    ROUND(
        SUM(CASE WHEN m.outcome_count = 2 AND m.volume_usd >= {{min_market_volume}}
                 THEN 1 ELSE 0 END)::FLOAT / NULLIF(COUNT(*), 0), 3
    ) AS binary_ratio
FROM polygon.predictions.trades t
JOIN polygon.predictions.markets m
    ON t.market_slug = m.market_slug
WHERE t.maker IN ({{wallets}})
  AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
GROUP BY t.maker;
