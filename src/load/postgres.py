"""PostgreSQL 적재. 임시 테이블에 COPY로 넣고 본 테이블에 upsert."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import psycopg

from src.config import PostgresConfig

logger = logging.getLogger(__name__)

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "sql" / "schema.sql"
TARGET_TABLE = "raw.kiwoom_daily_ohlcv"
COLUMNS = ["ticker", "trade_date", "open", "high", "low", "close", "volume", "trade_value"]

# 중복 적재돼도 updated_at 안 바뀌게 IS DISTINCT FROM 씀
UPSERT_SQL = f"""
INSERT INTO {TARGET_TABLE} AS t (ticker, trade_date, open, high, low, close, volume, trade_value)
SELECT ticker, trade_date, open, high, low, close, volume, trade_value
FROM _stage_daily_ohlcv
ON CONFLICT (ticker, trade_date) DO UPDATE SET
    open        = EXCLUDED.open,
    high        = EXCLUDED.high,
    low         = EXCLUDED.low,
    close       = EXCLUDED.close,
    volume      = EXCLUDED.volume,
    trade_value = EXCLUDED.trade_value,
    updated_at  = now()
WHERE (t.open, t.high, t.low, t.close, t.volume, t.trade_value)
      IS DISTINCT FROM
      (EXCLUDED.open, EXCLUDED.high, EXCLUDED.low, EXCLUDED.close, EXCLUDED.volume, EXCLUDED.trade_value)
RETURNING (xmax = 0) AS inserted
"""
# xmax=0이면 INSERT된 행, 아니면 UPDATE된 행. 값이 그대로라 건너뛴 행은 RETURNING에 안 나옴


def connect(cfg: PostgresConfig) -> psycopg.Connection:
    return psycopg.connect(**cfg.connect_kwargs())


def init_schema(conn: psycopg.Connection) -> None:
    """schema.sql 실행. IF NOT EXISTS라 여러 번 돌려도 됨."""
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()


def _to_python(value):
    """numpy/pandas 값 -> 파이썬 기본 타입. NaN은 None."""
    if pd.isna(value):
        return None
    return value.item() if hasattr(value, "item") else value


def _to_rows(df: pd.DataFrame) -> list[tuple]:
    return [
        tuple(_to_python(v) for v in record)
        for record in df[COLUMNS].itertuples(index=False, name=None)
    ]


def upsert_daily_ohlcv(conn: psycopg.Connection, df: pd.DataFrame) -> dict[str, int]:
    """일봉 DataFrame 적재하고 {'inserted', 'updated', 'unchanged'} 건수 반환."""
    if df.empty:
        return {"inserted": 0, "updated": 0, "unchanged": 0}

    rows = _to_rows(df)
    columns_sql = ", ".join(COLUMNS)

    with conn.transaction():  # 중간에 실패하면 다 롤백됨
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE TEMP TABLE _stage_daily_ohlcv (LIKE {TARGET_TABLE} INCLUDING DEFAULTS) ON COMMIT DROP"
            )
            with cur.copy(f"COPY _stage_daily_ohlcv ({columns_sql}) FROM STDIN") as copy:
                for row in rows:
                    copy.write_row(row)
            cur.execute(UPSERT_SQL)
            flags = [r[0] for r in cur.fetchall()]

    inserted = sum(1 for f in flags if f)
    updated = len(flags) - inserted
    return {"inserted": inserted, "updated": updated, "unchanged": len(rows) - len(flags)}
