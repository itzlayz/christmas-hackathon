from ipaddress import ip_address
from os import getenv
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

from pathlib import Path

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent


def load(key: str, default: str | None = None) -> str:
    value = getenv(key, default)

    if value is None or not value.strip():
        raise RuntimeError(f"{key} not found")

    return value


class Config:
    MONGO_URL = load("MONGO_URL")
    BOT_TOKEN = load("BOT_TOKEN")
    BOT_USERNAME = getenv("BOT_USERNAME", "").strip().lstrip("@")
    WEB_APP_URL = load("WEB_APP_URL")
    SECRET_KEY = load("SECRET_KEY")
    SCHEDULE_TIMEZONE = ZoneInfo(getenv("SCHEDULE_TIMEZONE", "Asia/Qyzylorda"))

    @classmethod
    def telegram_login_enabled(cls) -> bool:
        return bool(cls.BOT_USERNAME and cls.mini_app_url())

    @classmethod
    def mini_app_url(cls) -> str | None:
        url = cls.WEB_APP_URL.strip().rstrip("/")

        try:
            parsed = urlsplit(url)
        except ValueError:
            return None

        if parsed.scheme != "https" or not parsed.hostname:
            return None

        if parsed.username is not None or parsed.query or parsed.fragment:
            return None

        host = parsed.hostname.rstrip(".")

        if host == "localhost" or host.endswith(".localhost"):
            return None

        try:
            address = ip_address(host)
        except ValueError:
            return url

        return url if address.is_global else None
