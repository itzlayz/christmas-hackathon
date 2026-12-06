from hmac import compare_digest

from aiogram.types import Update

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError

from app.bot.bot import WEBHOOK_PATH, dispatcher, webhook_secret

from app.config import Config
from app.notifications import get_bot

router = APIRouter()


@router.post(WEBHOOK_PATH, include_in_schema=False, status_code=204)
async def telegram_webhook(request: Request):
    if not Config.telegram_login_enabled():
        raise HTTPException(404)

    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")

    if not compare_digest(secret.encode(), webhook_secret().encode()):
        raise HTTPException(403)

    bot = get_bot()

    try:
        update = Update.model_validate_json(await request.body(), context={"bot": bot})
    except ValidationError as exc:
        raise HTTPException(400) from exc

    await dispatcher.feed_update(bot, update)

    return Response(status_code=204)
