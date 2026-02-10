-- F3: Bets placed within N hours of market resolution.
-- Parameters: wallets, lookback_days, max_hours_before_resolution
SELECT
    t.maker                                                      AS wallet,
    t.event_name,
    t.usd_collateral_amount,
    t.block_timestamp                                            AS trade_time,
    m.end_date                                                   AS resolution_time,
    DATEDIFF('hour', t.block_timestamp, m.end_date)              AS hours_before_resolution
FROM polygon.predictions.trades t
JOIN polygon.predictions.markets m
    ON t.market_slug = m.market_slug
WHERE t.maker IN ({{wallets}})
  AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
  AND m.end_date IS NOT NULL
  AND t.block_timestamp < m.end_date
  AND DATEDIFF('hour', t.block_timestamp, m.end_date) <= {{max_hours_before_resolution}}
ORDER BY t.maker, hours_before_resolution ASC;
