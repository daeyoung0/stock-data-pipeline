# stock-data-pipeline

키움 REST API로 국내 주식 일봉 데이터를 받아서 PostgreSQL에 적재하는 개인 프로젝트.

## 사용 기술

| 구분 | 사용 기술 |
| --- | --- |
| 언어 | Python |
| HTTP / 데이터 | `requests>=2.31`, `pandas>=2.0`, `python-dotenv>=1.0` |
| DB / 드라이버 | PostgreSQL 16, `psycopg[binary]>=3.1` (v3) |
| 인프라 | Docker Compose |
| 외부 API | 키움증권 REST API (`ka10081` 국내 주식 일봉 차트) |

## 구성

- `src/config.py` : `.env`에서 키움/Postgres 설정 읽기
- `src/extract/kiwoom_client.py` : 토큰 발급, 호출 제한(초당 1회), 재시도, 연속조회 처리
- `src/extract/daily.py` : 일봉 차트(ka10081) 조회하고 받은 문자열을 숫자로 정제
- `src/load/postgres.py` : 임시 테이블에 넣고 upsert, `sql/schema.sql` 실행
- `scripts/smoke_kiwoom.py` : 일봉 수집이 되는지 확인만 해보는 스크립트
- `scripts/load_daily.py` : 수집 → 적재 실행 스크립트
- `sql/schema.sql` : `raw.kiwoom_daily_ohlcv` 테이블 정의
- `docker-compose.yml` : 로컬 Postgres(16) 띄우기

## 데이터 흐름

```
키움 REST API (ka10081)
  → kiwoom_client.py : 토큰 발급, 1초 간격, 재시도, 연속조회
  → daily.py : 문자열 → 정수 정제, 빈 응답 검증
  → postgres.py : 임시 테이블 COPY → ON CONFLICT upsert
  → raw.kiwoom_daily_ohlcv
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

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`.env.example`을 `.env`로 복사하고 값을 채운다.

```bash
cp .env.example .env
```

- `KIWOOM_APP_KEY`, `KIWOOM_SECRET_KEY` : 키움 개발자센터에서 발급받은 키. `KIWOOM_ENV`는 mock/real
- `POSTGRES_PASSWORD` : `.env.example`에는 `change_me_local_only`로만 들어있으니 로컬용 비밀번호로 바꿔서 넣을 것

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

데이터 품질 점검 실행:

```powershell
Get-ChildItem sql\quality\*.sql | Sort-Object Name | ForEach-Object {
  "=== $($_.Name) ==="
  Get-Content $_.FullName -Raw -Encoding UTF8 |
    docker compose exec -T postgres psql -U stock -d stockdb -P pager=off
}
```

Windows PowerShell에서 한글이 깨지면 `-Encoding UTF8` 옵션이 빠졌는지 확인하세요.

## 실행 결과 예시

(.venv) PS D:\stock-data-pipeline> python -m scripts.load_daily 005930
2026-12-24 13:56:56,964 INFO src.extract.kiwoom_client: 접근토큰 발급 완료 (만료: 2026-12-25 13:52:54)
2026-12-24 13:56:57,031 INFO src.extract.kiwoom_client: [ka10081] 1페이지 수신 (누적 600행)
2026-12-24 13:56:58,023 INFO src.extract.kiwoom_client: [ka10081] 2페이지 수신 (누적 1200행)
2026-12-24 13:56:59,108 INFO src.extract.kiwoom_client: [ka10081] 3페이지 수신 (누적 1800행)
2026-12-24 13:56:59,109 WARNING src.extract.kiwoom_client: [ka10081] max_pages=3에 도달해서 조회 중단
2026-12-24 13:56:59,151 INFO load_daily: 005930 적재 완료: 수집 1800행 / 신규 1800 / 수정 0 / 변경없음 0

## 구현하면서 신경 쓴 점

- 연속조회(`cont-yn`/`next-key`)로 과거 데이터를 끝까지 따라가고, 호출 사이 1초 간격(`_throttle`)을 지킨다. 연결 실패나 429/5xx만 `2**attempt`초 기다렸다 재시도하고, 400/401 같은 응답은 바로 예외로 뺀다.
- 키움은 가격을 `+70,000`처럼 부호/콤마 붙은 문자열로 주는데, 가격 컬럼은 부호를 떼고(`abs`) 콤마를 제거해서 정수(`Int64`)로 바꾼다. 이 변환은 `daily.py`에서 한 번만 하고 이후에는 숫자만 쓴다.
- 적재할 때 바로 본 테이블에 INSERT하지 않고, 임시 테이블에 COPY로 넣은 다음 `ON CONFLICT ... DO UPDATE`로 upsert한다. 값이 똑같은 행은 `IS DISTINCT FROM` 조건으로 걸러서 `updated_at`이 매번 바뀌지 않게 했고, 결과는 `RETURNING (xmax = 0)`으로 받아서 신규(`xmax=0`) / 수정 / 변경없음 건수를 나눠 로그로 찍는다. 중복 적재해도 결과가 같은지 확인할 때 쓰려고.
- 종목 하나가 실패해도 나머지는 계속 돌리고, 끝에 실패 종목이 있으면 exit 1로 끝낸다 (나중에 스케줄러가 실패로 인식하게 하려고).

## 트러블슈팅 (실제 수정 커밋)

- 임시 테이블 기본값(DEFAULT) 누락 수정 (`7e5b120`, `src/load/postgres.py`)
  - 임시 테이블을 `LIKE {TARGET_TABLE}`만으로 만들면 `NOT NULL`은 복사되지만 `DEFAULT now()`는 복사되지 않는다. COPY로는 8개 컬럼만 넣기 때문에 `ingested_at`, `updated_at`에 값이 안 들어가 NOT NULL 제약에 걸린다.
  - `INCLUDING DEFAULTS`를 붙여서 원본 테이블의 기본값이 그대로 복사되게 수정.
    ```sql
    CREATE TEMP TABLE _stage_daily_ohlcv (LIKE {TARGET_TABLE} INCLUDING DEFAULTS) ON COMMIT DROP
    ```
- 존재하지 않는 종목코드의 빈 응답 조기 차단 (`52131d0`, `src/extract/daily.py`)
  - 응답에 `trade_date`가 공백·결측인 행만 들어오는 경우(존재하지 않는 종목코드 등) 날짜 변환 단계로 넘어가기 전에 끊는다. `trade_date`가 빈 행을 걸러낸 뒤 `df.empty`면 바로 `ValueError`.
    ```python
    df = df[df["trade_date"].fillna("").astype(str).str.strip() != ""]
    if df.empty:
        raise ValueError(f"{ticker}: 유효한 일봉이 없습니다. 종목코드를 확인하세요.")
    ```

## 아직 부족한 점 / 다음으로 할 것

- `trde_prica`(거래대금) 단위를 공식 명세랑 실제 응답 값으로 다시 확인하기. 지금은 백만원 단위로 보고 있는데 확실하지 않음.
- 수정주가(`adjusted=True`, `upd_stkpc_tp=1`)를 받았을 때 과거 데이터가 바뀌면 그 변경 이력을 따로 남기는 처리. 지금은 값이 다르면 덮어쓰기만 한다.
- pytest로 파싱(`_to_int`, 컬럼 정제)과 upsert 건수 집계 단위 테스트 작성하기
- 전 종목 코드 리스트(마스터) 받아서 전체 종목 도는 수집 + Airflow 등 스케줄러에 연결
- 재시도 도중에 토큰이 만료될 수 있어서 재시도 때마다 토큰 체크하는 것, `KiwoomClient`의 `Session` 닫아주기(`close`)
