from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta

import requests

from src.config import KiwoomConfig

logger = logging.getLogger(__name__)

TOKEN_PATH = "/oauth2/token"
JSON_HEADER = "application/json;charset=UTF-8"


class KiwoomAPIError(Exception):
    """키움 API가 에러 코드를 주거나 재시도를 다 썼을 때."""


class KiwoomClient:
    def __init__(
        self,
        config: KiwoomConfig,
        min_interval: float = 1.0,
        max_retries: int = 3,
        timeout: float = 10.0,
    ):
        self._cfg = config
        self._min_interval = min_interval  # 호출 사이 최소 간격(초). 호출 제한 대응
        self._max_retries = max_retries
        self._timeout = timeout
        self._session = requests.Session()
        self._token: str | None = None
        self._token_expires_at: datetime | None = None
        self._last_call = 0.0

    def _issue_token(self) -> None:
        resp = self._session.post(
            f"{self._cfg.base_url}{TOKEN_PATH}",
            headers={"Content-Type": JSON_HEADER},
            json={
                "grant_type": "client_credentials",
                "appkey": self._cfg.app_key,
                "secretkey": self._cfg.secret_key,
            },
            timeout=self._timeout,
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("return_code") != 0:
            raise KiwoomAPIError(f"토큰 발급 실패: {body.get('return_code')} {body.get('return_msg')}")

        self._token = body["token"]
        try:
            # expires_dt는 한국시간 기준 YYYYMMDDHHMMSS. 국내에서 돌린다고 가정
            self._token_expires_at = datetime.strptime(body["expires_dt"], "%Y%m%d%H%M%S")
        except (KeyError, ValueError):
            # 형식이 다르면 그냥 1시간 뒤로
            self._token_expires_at = datetime.now() + timedelta(hours=1)
        logger.info("접근토큰 발급 완료 (만료: %s)", self._token_expires_at)

    def _ensure_token(self) -> None:
        # 만료 60초 전 갱신
        if (
            self._token is None
            or self._token_expires_at is None
            or datetime.now() >= self._token_expires_at - timedelta(seconds=60)
        ):
            self._issue_token()

    def _throttle(self) -> None:
        wait = self._min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def post(
        self,
        path: str,
        api_id: str,
        body: dict,
        cont_yn: str = "N",
        next_key: str = "",
    ) -> tuple[dict, str, str]:
        """한 번 호출. (응답 본문, cont_yn, next_key) 반환."""
        self._ensure_token()
        url = f"{self._cfg.base_url}{path}"
        headers = {
            "Content-Type": JSON_HEADER,
            "authorization": f"Bearer {self._token}",
            "api-id": api_id,
            "cont-yn": cont_yn,
            "next-key": next_key,
        }

        last_error: Exception | str | None = None
        for attempt in range(1, self._max_retries + 1):
            self._throttle()
            try:
                resp = self._session.post(url, headers=headers, json=body, timeout=self._timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_error = exc
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code}"
                else:
                    resp.raise_for_status()  # 429, 5xx만 재시도. 나머지 4xx는 바로 에러
                    data = resp.json()
                    if data.get("return_code") != 0:
                        raise KiwoomAPIError(
                            f"[{api_id}] {data.get('return_code')}: {data.get('return_msg')}"
                        )
                    return (
                        data,
                        resp.headers.get("cont-yn", "N"),
                        resp.headers.get("next-key", ""),
                    )

            wait = 2**attempt
            logger.warning(
                "[%s] 호출 실패(%s) - %d초 후 재시도 (%d/%d)",
                api_id, last_error, wait, attempt, self._max_retries,
            )
            time.sleep(wait)

        raise KiwoomAPIError(f"[{api_id}] 재시도 한도 초과: {last_error}")

    def post_all(
        self,
        path: str,
        api_id: str,
        body: dict,
        list_key: str,
        max_pages: int = 20,
    ) -> list[dict]:
        """cont-yn이 Y인 동안 next-key로 계속 호출해서 list_key 행 전부 모음."""
        rows: list[dict] = []
        cont_yn, next_key = "N", ""
        for page in range(1, max_pages + 1):
            data, cont_yn, next_key = self.post(path, api_id, body, cont_yn, next_key)
            rows.extend(data.get(list_key) or [])
            logger.info("[%s] %d페이지 수신 (누적 %d행)", api_id, page, len(rows))
            if cont_yn != "Y":
                break
        else:
            logger.warning("[%s] max_pages=%d에 도달해서 조회 중단", api_id, max_pages)
        return rows
