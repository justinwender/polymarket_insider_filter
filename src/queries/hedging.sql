-- F7: Hedging / DCA detection — per wallet per market, check if the wallet
-- bet on both outcomes or used multiple entries (DCA pattern).
-- Parameters: wallets, lookback_days
SELECT
    t.maker                                     AS wallet,
    t.market_slug,
    t.event_name,
    COUNT(DISTINCT t.outcome)                   AS distinct_outcomes,
    COUNT(*)                                     AS num_entries,
    SUM(t.usd_collateral_amount)                AS total_volume_usd,
    MIN(t.block_timestamp)                      AS first_entry,
    MAX(t.block_timestamp)                      AS last_entry,
    DATEDIFF('hour', MIN(t.block_timestamp),
                     MAX(t.block_timestamp))    AS entry_span_hours
FROM polygon.predictions.trades t
WHERE t.maker IN ({{wallets}})
  AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
GROUP BY t.maker, t.market_slug, t.event_name;
