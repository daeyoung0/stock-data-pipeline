-- 거래일 누락 점검
-- 기준 달력은 전체 종목에서 한 번이라도 나온 거래일(01이랑 통일)

-- 종목별 누락 일수 요약
WITH ref AS (
    SELECT DISTINCT trade_date
    FROM raw.kiwoom_daily_ohlcv
),
bounds AS (
    SELECT ticker,
           MIN(trade_date) AS first_date,
           MAX(trade_date) AS last_date
    FROM raw.kiwoom_daily_ohlcv
    GROUP BY ticker
),
missing AS (
    SELECT b.ticker, r.trade_date AS missing_date
    FROM bounds b
    JOIN ref r
      ON r.trade_date BETWEEN b.first_date AND b.last_date
    WHERE NOT EXISTS (
        SELECT 1
        FROM raw.kiwoom_daily_ohlcv x
        WHERE x.ticker = b.ticker
          AND x.trade_date = r.trade_date
    )
)
SELECT b.ticker,
       COUNT(m.missing_date) AS missing_days,
       MIN(m.missing_date)   AS first_missing,
       MAX(m.missing_date)   AS last_missing
FROM bounds b
LEFT JOIN missing m ON m.ticker = b.ticker
GROUP BY b.ticker
ORDER BY missing_days DESC, b.ticker;

-- 누락 날짜 상세
WITH ref AS (
    SELECT DISTINCT trade_date
    FROM raw.kiwoom_daily_ohlcv
),
bounds AS (
    SELECT ticker,
           MIN(trade_date) AS first_date,
           MAX(trade_date) AS last_date
    FROM raw.kiwoom_daily_ohlcv
    GROUP BY ticker
)
SELECT b.ticker, r.trade_date AS missing_date
FROM bounds b
JOIN ref r
  ON r.trade_date BETWEEN b.first_date AND b.last_date
WHERE NOT EXISTS (
    SELECT 1
    FROM raw.kiwoom_daily_ohlcv x
    WHERE x.ticker = b.ticker
      AND x.trade_date = r.trade_date
)
ORDER BY b.ticker, r.trade_date
LIMIT 200;
