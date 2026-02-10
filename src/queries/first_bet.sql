-- F2: First bet size per wallet on Polymarket.
-- Parameters: wallets (comma-separated)
WITH ranked AS (
    SELECT
        maker AS wallet,
        usd_collateral_amount,
        event_name,
        block_timestamp,
        ROW_NUMBER() OVER (PARTITION BY maker ORDER BY block_timestamp ASC) AS rn
    FROM polygon.predictions.trades
    WHERE maker IN ({{wallets}})
)
SELECT
    wallet,
    usd_collateral_amount AS first_bet_usd,
    event_name AS first_bet_market,
    block_timestamp AS first_bet_time
FROM ranked
WHERE rn = 1;
