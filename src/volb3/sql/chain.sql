-- Cadeia de opções: cada opção com o fechamento do ativo no mesmo dia.
-- Os filtros de liquidez são colunas, não WHERE: nada é descartado em silêncio.
WITH spot AS (
    SELECT date, isin, last AS spot
    FROM quotes
    WHERE market = '010'
)
SELECT
    o.date,
    o.ticker,
    CASE o.market WHEN '070' THEN 'call' ELSE 'put' END AS kind,
    o.european,
    s.spot,
    o.strike,
    o.expiry,
    date_diff('day', o.date, o.expiry) AS calendar_days,
    o.last,
    o.bid,
    o.ask,
    CASE WHEN o.ask >= o.bid THEN (o.bid + o.ask) / 2 END AS mid,
    o.trades,
    o.volume,
    o.trades >= 10 AS is_traded,
    coalesce(o.ask >= o.bid, false) AS has_quote
FROM quotes AS o
JOIN spot AS s USING (date, isin)
WHERE o.market IN ('070', '080')
ORDER BY o.date, o.expiry, o.strike, kind, o.ticker
