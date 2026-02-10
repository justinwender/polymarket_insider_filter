-- F6: Win rate on short-duration bets (placed within 24h of resolution).
-- A winning bet: the wallet's position aligns with the resolved outcome.
-- We infer direction from the token_id traded (YES vs NO token).
-- Parameters: wallets, lookback_days
WITH short_bets AS (
    SELECT
        t.maker                         AS wallet,
        t.event_name,
        t.market_slug,
        t.usd_collateral_amount,
        t.block_timestamp               AS trade_time,
        m.end_date                      AS resolution_time,
        t.outcome,                      -- YES or NO
        m.winning_outcome               -- resolved outcome
    FROM polygon.predictions.trades t
    JOIN polygon.predictions.markets m
        ON t.market_slug = m.market_slug
    WHERE t.maker IN ({{wallets}})
      AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
      AND m.end_date IS NOT NULL
      AND m.winning_outcome IS NOT NULL
      AND t.block_timestamp < m.end_date
      AND DATEDIFF('hour', t.block_timestamp, m.end_date) <= 24
)
SELECT
    wallet,
    COUNT(*)                                                        AS total_short_bets,
    SUM(CASE WHEN outcome = winning_outcome THEN 1 ELSE 0 END)     AS wins,
    ROUND(
        SUM(CASE WHEN outcome = winning_outcome THEN 1 ELSE 0 END)::FLOAT
        / NULLIF(COUNT(*), 0), 3
    )                                                               AS win_rate,
    SUM(usd_collateral_amount)                                      AS total_volume_usd
FROM short_bets
GROUP BY wallet;
