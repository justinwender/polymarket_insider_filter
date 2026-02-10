-- F10: Position size vs market liquidity — flag bets that are disproportionately
-- large relative to the market's daily volume.
-- Parameters: wallets, lookback_days
SELECT
    t.maker                                                     AS wallet,
    t.market_slug,
    t.event_name,
    t.usd_collateral_amount                                     AS trade_size_usd,
    oi.open_interest_usd                                        AS market_oi_usd,
    m.volume_usd                                                AS market_total_volume_usd,
    t.usd_collateral_amount / NULLIF(m.volume_usd, 0)          AS size_to_volume_ratio
FROM polygon.predictions.trades t
JOIN polygon.predictions.markets m
    ON t.market_slug = m.market_slug
LEFT JOIN polygon.predictions.open_interest_daily oi
    ON t.market_slug = oi.market_slug
    AND DATE(t.block_timestamp) = oi.date
WHERE t.maker IN ({{wallets}})
  AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
ORDER BY size_to_volume_ratio DESC;
