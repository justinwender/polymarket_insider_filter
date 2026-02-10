-- F8: Market concentration — wallets that trade very few markets with large size.
-- Parameters: wallets, lookback_days
SELECT
    t.maker                                     AS wallet,
    COUNT(DISTINCT t.market_slug)               AS num_markets,
    SUM(t.usd_collateral_amount)                AS total_volume_usd,
    MAX(t.usd_collateral_amount)                AS largest_single_trade_usd,
    ARRAY_AGG(DISTINCT t.event_name)            AS market_names
FROM polygon.predictions.trades t
WHERE t.maker IN ({{wallets}})
  AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
GROUP BY t.maker;
