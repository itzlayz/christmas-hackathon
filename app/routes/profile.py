from asyncio import to_thread
from datetime import datetime, timezone

from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from app.config import Config
from app.db.users import set_token, update_user

from app.deps import current_user
from app.i18n import translate as t
from app.services.profile import MAX_UPLOAD_BYTES, delete_account, prepare_avatar
from app.views import templates

router = APIRouter()


@router.get("/profile")
async def profile_page(request: Request, user: dict = Depends(current_user)):
    return render_profile(request, user, notice=request.session.pop("notice", None))


def render_profile(
    request: Request,
    user: dict,
    *,
    notice: str | None = None,
    name: str | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    expires = user.get("tg_token_expires")
    token = user.get("tg_token")

    tg_link = None

    if (
        Config.BOT_USERNAME
        and token
        and expires
        and expires > datetime.now(timezone.utc)
    ):
        tg_link = f"https://t.me/{Config.BOT_USERNAME}?start={token}"

    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={
            "user": user,
            "form_name": user["name"] if name is None else name,
            "notice": notice,
            "error": error,
            "telegram_enabled": bool(Config.BOT_USERNAME),
            "tg_link": tg_link,
        },
        status_code=status_code,
    )


@router.post("/profile")
async def update_profile(
    request: Request,
    name: Annotated[str, Form()] = "",
    avatar: Annotated[UploadFile | None, File()] = None,
    user: dict = Depends(current_user),
):
    name = name.strip()

    if not name:
        return render_profile(
            request, user, name=name, error=t("err.name_required"), status_code=422
        )

    if avatar and avatar.filename:
        data = await avatar.read(MAX_UPLOAD_BYTES + 1)

        if len(data) > MAX_UPLOAD_BYTES:
            return render_profile(
                request,
                user,
                name=name,
                error=t("err.avatar_too_big"),
                status_code=413,
            )

        try:
            picture = await to_thread(prepare_avatar, data)
        except ValueError as exc:
            return render_profile(
                request, user, name=name, error=str(exc), status_code=422
            )

        updated = await update_user(user["_id"], name, picture)
    else:
        updated = await update_user(user["_id"], name)

    if updated is None:
        raise HTTPException(404)

    request.session["notice"] = t("notice.profile_updated")

    return RedirectResponse(request.url_for("profile_page"), status_code=303)


@router.post("/profile/delete")
async def delete_profile(request: Request, user: dict = Depends(current_user)):
    await delete_account(user)
    request.session.clear()

    return RedirectResponse("/login", status_code=303)


@router.post("/profile/telegram")
async def connect_telegram(request: Request, user: dict = Depends(current_user)):
    if not Config.BOT_USERNAME:
        raise HTTPException(404)

    if not await set_token(user["_id"], token_urlsafe(24)):
        raise HTTPException(404)

    return RedirectResponse(request.url_for("profile_page"), 303)


@router.post("/presence", status_code=204)
async def presence(user: dict = Depends(current_user)):
    return Response(status_code=204)
