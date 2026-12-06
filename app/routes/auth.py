from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

from app.bot.bot import LOGIN_PREFIX
from app.config import Config
from app.db import users
from app.i18n import translate as t
from app.i18n import normalize

from app.views import templates
from app.services import auth

router = APIRouter()
NO_STORE = {"Cache-Control": "no-store"}


class TelegramLogin(BaseModel):
    init_data: str = Field(min_length=1, max_length=16384)


async def set_user_session(request: Request, user_id: str) -> None:
    invite = request.session.get("invite_token")
    chosen = request.session.get("lang")
    stored = (await users.get_user(user_id) or {}).get("lang")

    lang = chosen or stored or request.state.lang

    request.session.clear()
    request.session["user_id"] = user_id
    request.session["lang"] = lang

    if lang != stored:
        await users.set_lang(user_id, lang)

    if invite:
        request.session["invite_token"] = invite


async def finish_telegram_login(
    request: Request, user_id: str, telegram_id: int
) -> Response:
    await users.connect_telegram_on_login(user_id, str(telegram_id))
    await auth.import_telegram_avatar(user_id, telegram_id)
    await set_user_session(request, user_id)

    return Response(status_code=204, headers=NO_STORE)


@router.get("/", include_in_schema=False)
async def home(request: Request):
    return RedirectResponse("/groups" if request.session.get("user_id") else "/login")


@router.get("/login")
async def auth_page(request: Request):
    return templates.TemplateResponse(request=request, name="auth/login.html")


@router.get("/register")
async def register_page(request: Request):
    return templates.TemplateResponse(request=request, name="auth/register.html")


@router.post("/login")
async def login(
    request: Request,
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
):
    user_id = await auth.login(email=email, password=password)

    if user_id is None:
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            context={"error": t("err.login_bad")},
            status_code=401,
        )

    await set_user_session(request, user_id)

    return RedirectResponse("/groups", status_code=303)


@router.post("/register")
async def register(
    request: Request,
    name: Annotated[str, Form()],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
):
    try:
        user_id = await auth.register(email=email, password=password, name=name)
    except ValueError as exc:
        return templates.TemplateResponse(
            request=request,
            name="auth/register.html",
            context={"error": str(exc)},
            status_code=400,
        )

    await set_user_session(request, user_id)

    return RedirectResponse("/groups", status_code=303)


@router.get("/login/telegram")
async def telegram_login_page(request: Request):
    if not Config.telegram_login_enabled():
        raise HTTPException(404)

    token = request.session.get("telegram_login")

    login = await users.get_telegram_login(token) if token else None
    lang = normalize(request.state.lang)

    if login is None or normalize(login.get("lang")) != lang:
        token = await users.create_telegram_login(lang)
        request.session["telegram_login"] = token

    return templates.TemplateResponse(
        request=request,
        name="auth/telegram.html",
        context={
            "bot_link": f"https://t.me/{Config.BOT_USERNAME}?start={LOGIN_PREFIX}{token}"
        },
        headers=NO_STORE,
    )


@router.post("/login/telegram/status")
async def telegram_login_status(request: Request):
    if not Config.telegram_login_enabled():
        raise HTTPException(404)

    token = request.session.get("telegram_login")

    if not token:
        status = 204 if request.session.get("user_id") else 410
        return Response(status_code=status, headers=NO_STORE)

    login = await users.get_telegram_login(token)

    if login is None:
        return Response(status_code=410, headers=NO_STORE)

    if "telegram_id" not in login:
        return Response(status_code=202, headers=NO_STORE)

    telegram_id = login["telegram_id"]
    user = await users.resolve_telegram_user(str(telegram_id), login["name"])

    if not await users.consume_telegram_login(token, telegram_id):
        return Response(status_code=410, headers=NO_STORE)

    if user is None:
        return Response(status_code=409, headers=NO_STORE)

    return await finish_telegram_login(request, user["_id"], telegram_id)


@router.post("/login/telegram", status_code=204)
async def telegram_login(request: Request, payload: TelegramLogin):
    if not Config.BOT_USERNAME:
        raise HTTPException(404)

    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(415)

    telegram_user = auth.verify_telegram_login(payload.init_data)

    if telegram_user is None:
        raise HTTPException(401, t("err.tg_reopen"))

    name = auth.telegram_display_name(telegram_user.first_name, telegram_user.last_name)
    user = await users.resolve_telegram_user(str(telegram_user.id), name)

    if user is None:
        raise HTTPException(409, t("err.tg_account"))

    return await finish_telegram_login(request, user["_id"], telegram_user.id)


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()

    return RedirectResponse("/login", status_code=303)
