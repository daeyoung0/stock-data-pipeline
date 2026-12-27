-- 전일 대비 30% 초과 변동 점검
-- 분할/병합/거래재개 때문인지, 수정주가 보정 누락인지 확인용

WITH params AS (
    SELECT 30 AS warn_pct,
           60 AS error_pct
),
moves AS (
    SELECT ticker,
           trade_date,
           close,
           LAG(close)      OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_close,
           LAG(trade_date) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_date
    FROM raw.kiwoom_daily_ohlcv
),
changes AS (
    SELECT ticker,
           trade_date,
           prev_date,
           (trade_date - prev_date) AS gap_days,
           prev_close,
           close,
           (close - prev_close) * 100.0 / prev_close AS raw_pct
    FROM moves
    WHERE prev_close > 0
)
SELECT c.ticker,
       c.trade_date,
       c.prev_date,
       c.gap_days,
       c.prev_close,
       c.close,
       ROUND(c.raw_pct, 2) AS pct_change,
       CASE
           WHEN ABS(c.raw_pct) > p.error_pct THEN 'error'
           ELSE 'warn'
       END AS severity
FROM changes c
CROSS JOIN params p
WHERE ABS(c.raw_pct) > p.warn_pct
ORDER BY ABS(c.raw_pct) DESC
LIMIT 50;
