import logging

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import LinkPreviewOptions

from app.config import Config
from app.db import users

# TODO: убрать глобальную переменную или сделать класс
_bot: Bot | None = None


def get_bot() -> Bot:
    global _bot

    if _bot is None:
        _bot = Bot(Config.BOT_TOKEN)

    return _bot


async def close_bot():
    global _bot

    if _bot is not None:
        await _bot.session.close()
        _bot = None


async def notify(chat_id: str, text: str) -> bool:
    try:
        await get_bot().send_message(
            chat_id,
            text,
            parse_mode=ParseMode.HTML,
            request_timeout=5,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    except TelegramForbiddenError:
        await users.unbind_telegram(chat_id)
    except TelegramRetryAfter:
        raise
    except Exception:
        logging.exception("telegram notification failed")
        return False

    return True
