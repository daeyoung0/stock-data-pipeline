"""키움에서 일봉 수집해서 Postgres에 적재.

프로젝트 루트에서 실행:
    python -m scripts.load_daily 005930
    python -m scripts.load_daily 005930 000660 035420 --max-pages 3
"""
import argparse
import logging
import sys

from src.config import KiwoomConfig, PostgresConfig
from src.extract.daily import fetch_daily_ohlcv
from src.extract.kiwoom_client import KiwoomClient
from src.load.postgres import connect, init_schema, upsert_daily_ohlcv

logger = logging.getLogger("load_daily")


def main() -> int:
    parser = argparse.ArgumentParser(description="키움 일봉 수집 후 Postgres 적재")
    parser.add_argument("tickers", nargs="*", default=["005930"], help="종목코드 (기본: 삼성전자)")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=3,
        help="종목당 최대 조회 페이지 수 (1페이지는 약 600거래일)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    client = KiwoomClient(KiwoomConfig.from_env(), min_interval=1.0)
    failed: list[str] = []

    with connect(PostgresConfig.from_env()) as conn:
        init_schema(conn)
        for ticker in args.tickers:
            try:
                df = fetch_daily_ohlcv(client, ticker, max_pages=args.max_pages)
                stats = upsert_daily_ohlcv(conn, df)
                logger.info(
                    "%s 적재 완료: 수집 %d행 / 신규 %d / 수정 %d / 변경없음 %d",
                    ticker, len(df), stats["inserted"], stats["updated"], stats["unchanged"],
                )
            except Exception:
                # 한 종목 실패해도 나머지는 계속, 마지막에 실패 목록 출력
                logger.exception("%s 처리 실패", ticker)
                failed.append(ticker)

    if failed:
        logger.error("실패한 종목: %s", ", ".join(failed))
        return 1  # 실패 종목 있으면 exit 1 (스케줄러 실패 감지용)
    return 0


if __name__ == "__main__":
    sys.exit(main())
