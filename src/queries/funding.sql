-- F9: Funding source clustering — trace USDC inflows to flagged wallets,
-- group by common funding source.
-- Parameters: wallets
SELECT
    to_address                                  AS wallet,
    from_address                                AS funder,
    COUNT(*)                                     AS num_transfers,
    SUM(CAST(value AS FLOAT) / 1e6)             AS total_usdc,
    MIN(block_timestamp)                        AS first_funding,
    MAX(block_timestamp)                        AS last_funding
FROM polygon.assets.erc20_token_transfers
WHERE to_address IN ({{wallets}})
  AND token_address = '0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174' -- USDC.e
GROUP BY to_address, from_address
ORDER BY total_usdc DESC;
