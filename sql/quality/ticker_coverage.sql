-- 종목별 적재 건수랑 기간 확인
-- max_pages=3 (1페이지당 600행 -> 1800행) 기준
-- 기준 달력은 03이랑 똑같이 전체 종목에서 나온 날짜 union으로 잡음

WITH calendar AS (
    SELECT DISTINCT trade_date
    FROM raw.kiwoom_daily_ohlcv
),
overall AS (
    SELECT MAX(trade_date) AS latest_date
    FROM raw.kiwoom_daily_ohlcv
),
summary AS (
    SELECT ticker,
           COUNT(*)        AS row_cnt,
           MIN(trade_date) AS first_date,
           MAX(trade_date) AS last_date
    FROM raw.kiwoom_daily_ohlcv
    GROUP BY ticker
),
with_expected AS (
    SELECT s.ticker,
           s.row_cnt,
           s.first_date,
           s.last_date,
           COUNT(c.trade_date) AS expected_days,
           COUNT(c.trade_date) - s.row_cnt AS missing_days
    FROM summary s
    JOIN calendar c
      ON c.trade_date BETWEEN s.first_date AND s.last_date
    GROUP BY s.ticker, s.row_cnt, s.first_date, s.last_date
)
SELECT w.ticker,
       w.row_cnt,
       w.first_date,
       w.last_date,
       w.expected_days,
       w.missing_days,
       CASE
           WHEN w.row_cnt >= 1800           THEN 'max_pages=3 한계 (과거 데이터 더 있음)'
           WHEN w.last_date < o.latest_date THEN '최근 거래 없음 (정지/상폐 확인)'
           WHEN w.missing_days > 0          THEN '중간 누락 있음 (03 쿼리 확인)'
           ELSE '기간 내 누락 없음'
       END AS note
FROM with_expected w
CROSS JOIN overall o
ORDER BY w.row_cnt DESC, w.ticker;
