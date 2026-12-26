-- 가격/거래량/거래대금 이상치 점검
-- 0건인 항목도 결과에 남기려고 UNION ALL로 하나씩 셈

-- 규칙별 위반 건수
SELECT rule, violations
FROM (
    SELECT 'high < low' AS rule, COUNT(*) AS violations
      FROM raw.kiwoom_daily_ohlcv WHERE high < low
    UNION ALL
    SELECT 'high < open', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE high < open
    UNION ALL
    SELECT 'high < close', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE high < close
    UNION ALL
    SELECT 'low > open', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE low > open
    UNION ALL
    SELECT 'low > close', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE low > close
    UNION ALL
    SELECT 'price <= 0', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv
     WHERE open <= 0 OR high <= 0 OR low <= 0 OR close <= 0
    UNION ALL
    SELECT 'volume < 0', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE volume < 0
    UNION ALL
    SELECT 'trade_value < 0', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE trade_value < 0
    UNION ALL
    SELECT 'null value', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv
     WHERE open IS NULL OR high IS NULL OR low IS NULL OR close IS NULL
        OR volume IS NULL OR trade_value IS NULL
    UNION ALL
    -- 거래정지일엔 0 나올 수 있어서 참고용으로만 봄
    SELECT '[참고] volume = 0', COUNT(*)
      FROM raw.kiwoom_daily_ohlcv WHERE volume = 0
) t
ORDER BY rule;

-- 위반 행 상세
SELECT ticker, trade_date, open, high, low, close, volume, trade_value,
       CASE
           WHEN high < low                               THEN 'high < low'
           WHEN high < open OR high < close              THEN 'high < open/close'
           WHEN low  > open OR low  > close              THEN 'low > open/close'
           WHEN open <= 0 OR high <= 0 OR low <= 0 OR close <= 0 THEN 'price <= 0'
           WHEN volume < 0                               THEN 'volume < 0'
           WHEN trade_value < 0                          THEN 'trade_value < 0'
           ELSE 'null value'
       END AS violated_rule
FROM raw.kiwoom_daily_ohlcv
WHERE high < low
   OR high < open OR high < close
   OR low  > open OR low  > close
   OR open <= 0 OR high <= 0 OR low <= 0 OR close <= 0
   OR volume < 0
   OR trade_value < 0
   OR open IS NULL OR high IS NULL OR low IS NULL OR close IS NULL
   OR volume IS NULL OR trade_value IS NULL
ORDER BY ticker, trade_date
LIMIT 100;
