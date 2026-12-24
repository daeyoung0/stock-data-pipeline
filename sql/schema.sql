CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.kiwoom_daily_ohlcv (
    ticker       TEXT        NOT NULL,   -- 종목코드
    trade_date   DATE        NOT NULL,   -- 거래일
    open         BIGINT,                 -- 시가(원)
    high         BIGINT,                 -- 고가(원)
    low          BIGINT,                 -- 저가(원)
    close        BIGINT,                 -- 종가(원). 장중에는 현재가
    volume       BIGINT,                 -- 거래량(주)
    trade_value  BIGINT,                 -- 거래대금(백만원)
    ingested_at  TIMESTAMPTZ NOT NULL DEFAULT now(),  -- 처음 적재된 시각
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),  -- 값이 마지막으로 바뀐 시각
    PRIMARY KEY (ticker, trade_date)
);

CREATE INDEX IF NOT EXISTS idx_kiwoom_daily_ohlcv_trade_date
    ON raw.kiwoom_daily_ohlcv (trade_date);