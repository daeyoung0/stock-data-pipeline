# 트러블슈팅

README에 다 넣기엔 길어서 따로 뺀 메모

## 임시 테이블에 DEFAULT가 안 붙었던 것

`src/load/postgres.py`에서 `COPY`로 넣을 임시 테이블을 이렇게 만들었었다.

```sql
CREATE TEMP TABLE _stage_daily_ohlcv (LIKE {TARGET_TABLE}) ON COMMIT DROP
```

`LIKE`로 만들면 `NOT NULL`은 따라오는데 `DEFAULT`는 안 따라온다. `COPY`할 때 넣는 값은 일봉 8개 컬럼뿐이라 `ingested_at`, `updated_at`에는 아무것도 안 들어가고, 임시 테이블에 그대로 붙어 있는 `NOT NULL`에 걸려서 적재가 실패했다. 본 테이블에 `DEFAULT now()`가 있어도 임시 테이블은 그걸 모른다.

`INCLUDING DEFAULTS`를 붙여서 고쳤다.

```sql
CREATE TEMP TABLE _stage_daily_ohlcv (LIKE {TARGET_TABLE} INCLUDING DEFAULTS) ON COMMIT DROP
```

## 없는 종목코드를 조회했을 때

없는 종목코드로 일봉을 조회하면 응답이 아예 안 오는 게 아니라 `trade_date`가 빈 행이 내려왔다. 그대로 `pd.to_datetime(..., format="%Y%m%d")`로 넘어가면 날짜 변환에서 에러가 난다.

빈 `trade_date` 행은 걸러내고, 남는 게 없으면 바로 `ValueError`를 내게 바꿨다.

```python
df = df[df["trade_date"].fillna("").astype(str).str.strip() != ""]
if df.empty:
    raise ValueError(f"{ticker}: 유효한 일봉이 없습니다. 종목코드를 확인하세요.")
```

`load_daily.py`는 종목별로 예외를 잡아서 실패 목록에 넣고 다음 종목은 계속 돌기 때문에, 잘못된 코드 하나가 있어도 나머지는 적재되고 마지막에 실패 종목이 찍힌다.

## 적재를 COPY + upsert로 짠 이유

일봉 1,800행을 한 줄씩 `INSERT`하면 1,800번을 왕복해야 해서 느리다. 그래서 임시 테이블에 `COPY`로 한 번에 넣고 본 테이블로 옮긴다. `COPY`는 이미 있는 키랑 부딪히면 바로 에러가 나서 upsert를 못 하니, 임시 테이블에 받은 다음 `ON CONFLICT (ticker, trade_date) DO UPDATE`로 합치는 식으로 짰다. 임시 테이블 만들기부터 upsert까지는 `with conn.transaction()` 안에 넣어서 중간에 실패하면 다 롤백된다.

`DO UPDATE`만 쓰면 값이 그대로인 행도 업데이트가 걸려서 다시 돌릴 때마다 1,800행의 `updated_at`이 전부 `now()`로 바뀐다. 그러면 `updated_at`을 보고 이 값이 언제 실제로 바뀐 건지 구분할 수가 없다. 그래서 `WHERE ... IS DISTINCT FROM`을 붙여서 실제로 값이 바뀐 행만 update하게 했다.

```sql
WHERE (t.open, t.high, t.low, t.close, t.volume, t.trade_value)
      IS DISTINCT FROM
      (EXCLUDED.open, EXCLUDED.high, EXCLUDED.low, EXCLUDED.close, EXCLUDED.volume, EXCLUDED.trade_value)
```

`RETURNING (xmax = 0)`으로 이번에 INSERT된 행인지 UPDATE된 행인지 구분해서 신규 / 수정 / 변경없음 건수를 로그에 찍는다. `xmax = 0`이면 INSERT, 아니면 UPDATE이고, `WHERE`에 걸려서 건너뛴 행은 `RETURNING`에 안 나오니까 전체 행 수에서 빼면 변경없음이 된다.

12/24에 장중(13:56)에 처음 돌렸을 때는 `신규 1800 / 수정 0 / 변경없음 0`이었고, 장 마감 후(16:06)에 다시 돌렸을 때는 `신규 0 / 수정 1 / 변경없음 1799`가 나왔다. 당일 봉 하나만 장중 현재가에서 종가로 바뀌었고 나머지는 그대로였는데, 다시 돌려도 값이 바뀐 1건만 수정으로 잡힌 걸 로그로 확인했다.

## 연속조회랑 재시도

키움 일봉 API는 한 번에 전부 안 내려온다. 응답 헤더의 `cont-yn`이 `Y`면 `next-key`를 붙여서 다음 페이지를 다시 불러야 하고, 페이지당 600행 정도라서 한 번만 호출하면 최근 600거래일만 들어오고 그 이전은 조용히 빠진다. 에러가 안 나고 행만 적게 들어와서 눈치채기 어렵다. 그래서 `post_all`에서 `cont-yn`이 `N`이 될 때까지 (또는 `max_pages`까지) `next-key`를 넘기면서 이어 붙였다. 지금 `load_daily`는 기본 3페이지(1,800행)에서 자르고, 그 이상은 경고만 찍는다.

호출 사이에는 `_throttle`로 1초 간격을 둔다. 그리고 연결이 끊기거나 타임아웃, HTTP 429나 5xx가 나면 `wait = 2**attempt`초씩 기다렸다 다시 보내고, 최대 3번까지만 시도한다(`max_retries=3`). 3번 다 실패하면 `KiwoomAPIError`로 끝난다. 페이지를 여러 장 받는 중에 일시적으로 실패했다고 그냥 죽으면 앞에서 받은 페이지까지 다 날아가서, 429/5xx처럼 다시 보내면 될 가능성이 있는 것만 재시도했다. 400/401 같은 응답은 다시 보내도 똑같을 거라 바로 예외로 뺐다.

## 전일 대비 30% 넘는 변동이 잡힌 것 (종가 기준 차이)

품질점검 SQL(`large_daily_moves.sql`) 기준을 잡다 보니, 실제 주식에서 전일 대비 30%가 넘는 변동이 찍히는 경우가 있었다.
확인해 보니 애프터마켓이 열린 뒤로 포털이나 키움 일봉(`ka10081`) 종가가 15:30 정규장 종가가 아니라 20:00 애프터마켓 마지막 체결가로 잡히는 경우가 있었다.
이 상태로 30% 초과를 전부 오류로 처리하면 정상 종목도 자꾸 걸릴 것 같아서, 경고랑 오류 두 단계로 나눴다.

```sql
WITH params AS (
    SELECT 30 AS warn_pct,   -- 기준 차이 등으로 생길 수 있는 변동
           60 AS error_pct   -- 분할 보정 누락 등 확인 필요한 변동
)
...
CASE
    WHEN ABS(c.raw_pct) > p.error_pct THEN 'error'
    ELSE 'warn'
END AS severity
```

30% 초과 60% 이하는 일단 `warn`으로 두고 날짜랑 종가 기준부터 보게 했고, 60% 초과는 `error`로 올려서 수정주가 보정이나 데이터 이상을 먼저 확인하도록 했다.


