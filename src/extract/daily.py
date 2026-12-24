"""일봉(ka10081) 수집 + 숫자 정제.

키움은 "71800", "+70,000"처럼 전부 문자열로 줘서 받은 직후 여기서 한 번만 숫자로 바꾼다.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from src.extract.kiwoom_client import KiwoomClient

CHART_PATH = "/api/dostk/chart"
DAILY_API_ID = "ka10081"  # 주식일봉차트조회요청
LIST_KEY = "stk_dt_pole_chart_qry"  # 응답에서 봉 배열이 담긴 키

# 키움 필드명 -> 우리 컬럼명
COLUMN_MAP = {
    "dt": "trade_date",
    "open_pric": "open",
    "high_pric": "high",
    "low_pric": "low",
    "cur_prc": "close",
    "trde_qty": "volume",
    "trde_prica": "trade_value",
}
PRICE_COLS = ["open", "high", "low", "close"]
NUMERIC_COLS = PRICE_COLS + ["volume", "trade_value"]
OUTPUT_COLS = ["ticker", "trade_date"] + NUMERIC_COLS


def _to_int(value, absolute: bool = False) -> int | None:
    """'+70,000' 같은 문자열을 int로. 빈 값이면 None."""
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    number = int(float(text))
    return abs(number) if absolute else number


def fetch_daily_ohlcv(
    client: KiwoomClient,
    ticker: str,
    base_date: date | None = None,
    adjusted: bool = True,
    max_pages: int = 20,
) -> pd.DataFrame:
    """base_date(없으면 오늘)부터 과거 방향 일봉 수집해서 정제된 DataFrame으로 반환."""
    base_dt = (base_date or date.today()).strftime("%Y%m%d")
    body = {
        "stk_cd": ticker,
        "base_dt": base_dt,
        "upd_stkpc_tp": "1" if adjusted else "0",
    }
    rows = client.post_all(CHART_PATH, DAILY_API_ID, body, LIST_KEY, max_pages=max_pages)
    if not rows:
        return pd.DataFrame(columns=OUTPUT_COLS)

    df = pd.DataFrame(rows)
    missing = set(COLUMN_MAP) - set(df.columns)
    if missing:
        raise ValueError(
            f"응답에 예상한 필드가 없습니다: {sorted(missing)} / 실제 필드: {sorted(df.columns)}"
        )

    df = df[list(COLUMN_MAP)].rename(columns=COLUMN_MAP)
    df = df[df["trade_date"].fillna("").astype(str).str.strip() != ""]
    if df.empty:
        raise ValueError(f"{ticker}: 유효한 일봉이 없습니다. 종목코드를 확인하세요.")
    df["trade_date"] = pd.to_datetime(df["trade_date"], format="%Y%m%d").dt.date
    # ka10081 가격에 +/- 붙어와서 가격 컬럼만 abs 처리
    for col in NUMERIC_COLS:
        df[col] = df[col].map(lambda v, c=col: _to_int(v, absolute=c in PRICE_COLS)).astype("Int64")

    df["ticker"] = ticker
    df = (
        df.drop_duplicates(subset=["ticker", "trade_date"])
        .sort_values("trade_date")
        .reset_index(drop=True)
    )
    return df[OUTPUT_COLS]
