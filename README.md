# stock-data-pipeline

키움 REST API로 국내 주식 일봉 데이터를 받아서 PostgreSQL에 적재하는 개인 프로젝트.

## 현재 상태

- v1 완료: 수집 → 적재 → 멱등성 확인, 데이터 품질 점검
- 다음: DW(`dim_date`, `fact_daily_price`) 설계, Mart, Airflow 스케줄링
- 이 저장소에는 시세 데이터가 포함되어 있지 않다. 실행하면 로컬 DB에만 쌓인다.

## 사용 기술

| 구분 | 사용 기술 |
| --- | --- |
| 언어 | Python 3.12 |
| HTTP / 데이터 | `requests>=2.31`, `pandas>=2.0`, `python-dotenv>=1.0` |
| DB / 드라이버 | PostgreSQL 16, `psycopg[binary]>=3.1` (v3) |
| 인프라 | Docker Compose |
| 외부 API | 키움증권 REST API (`ka10081` 국내 주식 일봉 차트) |

## 구성

- `src/config.py` : `.env`에서 키움/Postgres 설정 읽기
- `src/extract/kiwoom_client.py` : 토큰 발급, 호출 사이 1초 간격, 재시도, 연속조회 처리
- `src/extract/daily.py` : 일봉 차트(ka10081) 조회하고 받은 문자열을 숫자로 정제
- `src/load/postgres.py` : 임시 테이블에 넣고 upsert, `sql/schema.sql` 실행
- `scripts/smoke_kiwoom.py` : 일봉 수집이 되는지 확인만 해보는 스크립트
- `scripts/load_daily.py` : 수집 → 적재 실행 스크립트
- `sql/schema.sql` : `raw.kiwoom_daily_ohlcv` 테이블 정의
- `sql/quality/` : 적재 데이터 품질 점검 쿼리
- `docker-compose.yml` : 로컬 Postgres(16) 띄우기
- `docs/troubleshooting.md` : 겪은 문제와 해결 과정

## 데이터 흐름

```
키움 REST API (ka10081)
  → kiwoom_client.py : 토큰 발급, 1초 간격, 재시도, 연속조회
  → daily.py : 문자열 → 정수 정제, 빈 응답 검증
  → postgres.py : 임시 테이블 COPY → ON CONFLICT upsert
  → raw.kiwoom_daily_ohlcv
  → sql/quality/*.sql : 데이터 품질 점검
```

## DB 스키마

`sql/schema.sql` 기준 `raw.kiwoom_daily_ohlcv` 테이블.

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `ticker` | `TEXT NOT NULL` | 종목코드 |
| `trade_date` | `DATE NOT NULL` | 거래일 |
| `open` | `BIGINT` | 시가(원) |
| `high` | `BIGINT` | 고가(원) |
| `low` | `BIGINT` | 저가(원) |
| `close` | `BIGINT` | 종가(원). 장중에는 현재가 |
| `volume` | `BIGINT` | 거래량(주) |
| `trade_value` | `BIGINT` | 거래대금(백만원) |
| `ingested_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | 처음 적재된 시각 |
| `updated_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | 값이 마지막으로 바뀐 시각 |

- PK : `(ticker, trade_date)`
- 인덱스 : `idx_kiwoom_daily_ohlcv_trade_date` (`trade_date`)

## 실행 방법

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env.example`을 `.env`로 복사하고 값을 채운다.

macOS/Linux는 아래처럼 복사한다.

```bash
cp .env.example .env
```

- `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY` : 키움 개발자센터에서 발급받은 키. `KIWOOM_ENV`는 mock/real
- `POSTGRES_PASSWORD` : `.env.example`에는 `change_me_local_only`로만 들어있으니 로컬용 비밀번호로 바꿔서 넣을 것
- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` : 로컬 DB 접속 정보
- 5432 포트를 이미 쓰고 있으면(PC에 설치된 Postgres 등) `POSTGRES_PORT`를 5433처럼 바꾼다.

Postgres 띄우기:

```bash
docker compose up -d
```

수집 확인:

```bash
python -m scripts.smoke_kiwoom
```

적재 (프로젝트 루트에서 실행, 종목 여러 개 가능):

```bash
python -m scripts.load_daily 005930
python -m scripts.load_daily 005930 000660 035420 --max-pages 3
```

처음 실행할 때 `schema.sql`은 `load_daily` 안에서 자동으로 실행된다.

## 데이터 품질 점검

`sql/quality/`에서 적재한 22종목(약 3.5만 행)을 점검한다.

| 파일 | 점검 내용 | 결과 (2026-12-24 기준) |
| --- | --- | --- |
| `ticker_coverage.sql` | 종목별 행 수와 기간 | 17종목은 `max_pages=3` 한계(1,800행), 5종목은 상장일 이후 전체 수집 |
| `price_sanity.sql` | 고저가 모순, 0 이하 가격, 음수 거래량·거래대금, 결측 | 위반 0건. 거래량 0은 58건 (네이버 증권과 일치 확인) |
| `missing_trading_days.sql` | 종목 간 거래일 누락 | 0건 |
| `large_daily_moves.sql` | 전일 대비 30% 초과 변동 | 4건 (30.00% 2건, 초과 2건) |

```powershell
Get-ChildItem sql\quality\*.sql | Sort-Object Name | ForEach-Object {
  "=== $($_.Name) ==="
  Get-Content $_.FullName -Raw -Encoding UTF8 |
    docker compose exec -T postgres psql -U stock -d stockdb -P pager=off
}
```

## 실행 결과 예시

```
(.venv) PS D:\stock-data-pipeline> python -m scripts.load_daily 005930
2026-12-24 13:56:56,964 INFO src.extract.kiwoom_client: 접근토큰 발급 완료 (만료: 2026-12-25 13:52:54)
2026-12-24 13:56:57,031 INFO src.extract.kiwoom_client: [ka10081] 1페이지 수신 (누적 600행)
2026-12-24 13:56:58,023 INFO src.extract.kiwoom_client: [ka10081] 2페이지 수신 (누적 1200행)
2026-12-24 13:56:59,108 INFO src.extract.kiwoom_client: [ka10081] 3페이지 수신 (누적 1800행)
2026-12-24 13:56:59,109 WARNING src.extract.kiwoom_client: [ka10081] max_pages=3에 도달해서 조회 중단
2026-12-24 13:56:59,151 INFO load_daily: 005930 적재 완료: 수집 1800행 / 신규 1800 / 수정 0 / 변경없음 0

2026-12-24 13:57:28,435 INFO load_daily: 005930 적재 완료: 수집 1800행 / 신규 0 / 수정 1 / 변경없음 1799
```

같은 명령을 다시 실행해도 신규 0건. 수정 1건은 장중이라 당일 봉이 바뀐 것

## 구현하면서 신경 쓴 점

- 연속조회(`cont-yn`/`next-key`)로 과거 데이터를 끝까지 따라가고, 호출 사이 1초 간격(`_throttle`)을 지킨다. 연결 실패나 429/5xx만 `2**attempt`초 기다렸다 재시도하고, 400/401 같은 응답은 바로 예외로 뺀다.
- 키움은 가격을 `+70,000`처럼 부호/콤마 붙은 문자열로 주는데, 가격 컬럼은 부호를 떼고(`abs`) 콤마를 제거해서 정수(`Int64`)로 바꾼다. 이 변환은 `daily.py`에서 한 번만 하고 이후에는 숫자만 쓴다.
- 적재할 때 바로 본 테이블에 INSERT하지 않고, 임시 테이블에 COPY로 넣은 다음 `ON CONFLICT ... DO UPDATE`로 upsert한다. 값이 똑같은 행은 `IS DISTINCT FROM` 조건으로 걸러서 `updated_at`이 매번 바뀌지 않게 했고, 결과는 `RETURNING (xmax = 0)`으로 받아서 신규(`xmax=0`) / 수정 / 변경없음 건수를 나눠 로그로 찍는다. 중복 적재해도 결과가 같은지 확인할 때 쓰려고.
- 종목 하나가 실패해도 나머지는 계속 돌리고, 끝에 실패 종목이 있으면 exit 1로 끝낸다 (나중에 스케줄러가 실패로 인식하게 하려고).
- 실패 종목을 앞에 두어도(`999999 005930`) 뒤 종목이 정상 적재되고, 종료 코드가 1인 것을 확인했다.

## 검증한 것

- 같은 종목을 두 번 적재해도 행 수가 늘지 않음 (1,800행 유지)
- 값을 일부러 바꾸고(`close = 1`) 다시 적재하면 원래 값으로 복구되고, 바뀐 행만 `updated_at`이 갱신됨

## 트러블슈팅

자세한 과정은 [docs/troubleshooting.md](docs/troubleshooting.md)에 정리했다.

- 임시 테이블에 기본값이 복사되지 않아 NOT NULL 제약에 걸림 → `INCLUDING DEFAULTS`
- 없는 종목코드가 DB 단계에서야 실패함 → 수집 직후 검증으로 앞당김
- 호출 간격 0.5초에서 HTTP 429 발생 → 재시도로 복구, 간격을 1초로 늘림
- 전일 대비 30% 초과 변동 검출 → 종가 기준 차이 확인 → 경고(30%)/오류(60%) 2단계로 분리

## 아직 부족한 점 / 다음으로 할 것

- 수정주가(`adjusted=True`, `upd_stkpc_tp=1`)를 받았을 때 과거 데이터가 바뀌면 그 변경 이력을 따로 남기는 처리. 지금은 값이 다르면 덮어쓰기만 한다.
- pytest로 파싱(`_to_int`, 컬럼 정제)과 upsert 건수 집계 단위 테스트 작성하기
- 전 종목 코드 리스트(마스터) 받아서 전체 종목 도는 수집 + Airflow 등 스케줄러에 연결
- 재시도 도중에 토큰이 만료될 수 있어서 재시도 때마다 토큰 체크하는 것, `KiwoomClient`의 `Session` 닫아주기(`close`)
