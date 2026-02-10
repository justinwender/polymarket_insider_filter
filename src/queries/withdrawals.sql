-- F4: Fast withdrawals — USDC transfers out of wallet within N minutes after
-- the market they traded on resolved.
-- Parameters: wallets, lookback_days, max_minutes_after_resolution
WITH wallet_markets AS (
    SELECT DISTINCT
        t.maker AS wallet,
        m.market_slug,
        m.end_date AS resolution_time
    FROM polygon.predictions.trades t
    JOIN polygon.predictions.markets m
        ON t.market_slug = m.market_slug
    WHERE t.maker IN ({{wallets}})
      AND m.end_date IS NOT NULL
      AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
),
usdc_out AS (
    SELECT
        from_address AS wallet,
        block_timestamp AS transfer_time,
        CAST(value AS FLOAT) / 1e6 AS usdc_amount  -- USDC.e has 6 decimals
    FROM polygon.assets.erc20_token_transfers
    WHERE from_address IN ({{wallets}})
      AND token_address = '0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174' -- USDC.e
      AND block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
)
SELECT
    wm.wallet,
    wm.market_slug,
    wm.resolution_time,
    u.transfer_time,
    u.usdc_amount,
    DATEDIFF('minute', wm.resolution_time, u.transfer_time) AS minutes_after_resolution
FROM wallet_markets wm
JOIN usdc_out u
    ON wm.wallet = u.wallet
    AND u.transfer_time >= wm.resolution_time
    AND DATEDIFF('minute', wm.resolution_time, u.transfer_time) <= {{max_minutes_after_resolution}}
ORDER BY wm.wallet, minutes_after_resolution ASC;
