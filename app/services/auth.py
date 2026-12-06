"""авторизация, профиль, тг токенн для привязки акка, удалениеа акка из группы"""

import logging
from asyncio import to_thread, wait_for
from base64 import b64encode
from datetime import datetime, timedelta, timezone

import bcrypt
from aiogram.exceptions import TelegramAPIError
from aiogram.utils.web_app import WebAppUser, safe_parse_webapp_init_data
from aiohttp import ClientError
from pymongo.errors import DuplicateKeyError

from app.config import Config
from app.db.users import create_user, get_user_by_email, set_avatar
from app.notifications import get_bot

logger = logging.getLogger(__name__)

max_bytes = 72
MAX_AVATAR_BYTES = 256 * 1024


def telegram_display_name(first_name: str, last_name: str | None) -> str:
    return f"{first_name} {last_name or ''}".strip()


def verify_telegram_login(init_data: str) -> WebAppUser | None:
    try:
        data = safe_parse_webapp_init_data(Config.BOT_TOKEN, init_data)
    except ValueError:
        return None

    age = datetime.now(timezone.utc) - data.auth_date

    if not timedelta(seconds=-30) <= age <= timedelta(minutes=5):
        return None

    return data.user


async def import_telegram_avatar(user_id: str, telegram_id: int) -> None:
    bot = get_bot()

    try:
        photos = await bot.get_user_profile_photos(
            telegram_id, limit=1, request_timeout=5
        )

        if not photos.photos:
            return

        sizes = (
            photo
            for photo in photos.photos[0]
            if photo.file_size is None or 0 < photo.file_size <= MAX_AVATAR_BYTES
        )

        photo = max(sizes, key=lambda size: size.width * size.height, default=None)

        if photo is None:
            return

        with await wait_for(bot.download(photo, timeout=5), timeout=10) as image:
            data = image.read(MAX_AVATAR_BYTES + 1)
    except (TelegramAPIError, ClientError, OSError) as exc:
        logger.warning("Не удалось получить аватар Telegram: %s", type(exc).__name__)
        return

    if len(data) > MAX_AVATAR_BYTES:
        return

    if data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    else:
        return

    await set_avatar(user_id, f"data:{mime};base64,{b64encode(data).decode('ascii')}")


async def register(email: str, password: str, name: str) -> str:
    email = email.strip().lower()
    name = name.strip()

    # TODO: улучшить емаил валидацию
    local, _, domain = email.partition("@")

    if (
        not local
        or not domain
        or "@" in domain
        or any(char.isspace() for char in email)
    ):
        raise ValueError("Введите корректную почту.")

    if not name:
        raise ValueError("Введите имя.")

    password_bytes = password.encode("utf-8")

    if len(password) < 8:
        raise ValueError("Пароль должен содержать не менее 8 символов.")

    if len(password_bytes) > max_bytes:
        raise ValueError("Пароль слишком длинный.")

    password_hash = await to_thread(bcrypt.hashpw, password_bytes, bcrypt.gensalt())

    try:
        user = await create_user(email, password_hash.decode("ascii"), name)
    except DuplicateKeyError as exc:
        raise ValueError("Аккаунт с этой почтой уже зарегистрирован.") from exc

    return user["_id"]


async def login(email: str, password: str) -> str | None:
    password_bytes = password.encode("utf-8")

    if not password_bytes or len(password_bytes) > max_bytes:
        return None

    user = await get_user_by_email(email.strip().lower())

    if not user:
        return None

    stored_hash = user.get("password_hash")

    if not isinstance(stored_hash, str):
        return None

    try:
        matches = await to_thread(
            bcrypt.checkpw, password_bytes, stored_hash.encode("utf-8")
        )
    except ValueError:
        return None

    return user["_id"] if matches else None
