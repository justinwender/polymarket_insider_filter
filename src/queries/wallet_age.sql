-- F1: Wallet age — first-ever Polygon transaction per wallet.
-- Returns wallets whose first tx is < N days before their first Polymarket trade.
-- Parameters: wallets (comma-separated), max_age_days
WITH first_poly_trade AS (
    SELECT
        maker AS wallet,
        MIN(block_timestamp) AS first_trade_time
    FROM polygon.predictions.trades
    WHERE maker IN ({{wallets}})
    GROUP BY maker
),
first_tx AS (
    SELECT
        from_address AS wallet,
        MIN(block_timestamp) AS first_tx_time
    FROM polygon.raw.transactions
    WHERE from_address IN ({{wallets}})
    GROUP BY from_address
)
SELECT
    ft.wallet,
    ft.first_tx_time,
    fp.first_trade_time,
    DATEDIFF('day', ft.first_tx_time, fp.first_trade_time) AS wallet_age_days
FROM first_tx ft
JOIN first_poly_trade fp ON ft.wallet = fp.wallet;
