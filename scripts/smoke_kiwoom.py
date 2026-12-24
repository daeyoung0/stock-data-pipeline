"""키움 일봉 수집이 되는지 확인하는 스크립트."""
import logging

from src.config import KiwoomConfig
from src.extract.daily import fetch_daily_ohlcv
from src.extract.kiwoom_client import KiwoomClient


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    client = KiwoomClient(KiwoomConfig.from_env())

    df = fetch_daily_ohlcv(client, "005930", max_pages=2)

    print("\n=== 앞부분 ===")
    print(df.head())
    print("\n=== 뒷부분 ===")
    print(df.tail())
    print("\n=== 컬럼 타입 ===")
    print(df.dtypes)
    print(f"\n행 수: {len(df)}")
    if not df.empty:
        print(f"기간: {df['trade_date'].min()} ~ {df['trade_date'].max()}")
        print(f"중복 (ticker, trade_date): {df.duplicated(['ticker', 'trade_date']).sum()}건")


if __name__ == "__main__":
    main()
