"""환경변수 읽어서 설정 객체로."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

BASE_URLS = {
    "real": "https://api.kiwoom.com",
    "mock": "https://mockapi.kiwoom.com",
}


@dataclass(frozen=True)
class KiwoomConfig:
    app_key: str
    secret_key: str
    base_url: str

    @classmethod
    def from_env(cls) -> "KiwoomConfig":
        env = os.getenv("KIWOOM_ENV", "mock").lower()
        if env not in BASE_URLS:
            raise ValueError(f"KIWOOM_ENV는 mock 또는 real이어야 합니다: {env!r}")

        app_key = os.getenv("KIWOOM_APP_KEY")
        secret_key = os.getenv("KIWOOM_SECRET_KEY")
        if not app_key or not secret_key:
            raise ValueError(".env 파일에 KIWOOM_APP_KEY, KIWOOM_SECRET_KEY를 설정하세요.")

        return cls(app_key=app_key, secret_key=secret_key, base_url=BASE_URLS[env])


@dataclass(frozen=True)
class PostgresConfig:
    host: str
    port: int
    user: str
    password: str
    dbname: str

    @classmethod
    def from_env(cls) -> "PostgresConfig":
        password = os.getenv("POSTGRES_PASSWORD")
        if not password:
            raise ValueError(".env 파일에 POSTGRES_PASSWORD를 설정하세요.")
        return cls(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            user=os.getenv("POSTGRES_USER", "stock"),
            password=password,
            dbname=os.getenv("POSTGRES_DB", "stockdb"),
        )

    def connect_kwargs(self) -> dict:
        # 접속 문자열 대신 따로 넘김 (비밀번호에 공백/특수문자 있어도 안전)
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "dbname": self.dbname,
        }
