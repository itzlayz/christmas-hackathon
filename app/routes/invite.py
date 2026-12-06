"""ссылка-приглашение /invite/{token} и аватарки участников"""

from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import md5

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app.bot.bot import INVITE_PREFIX
from app.config import Config

from app.db.groups import get_group_by_invite, share_group
from app.db.users import get_avatar, get_user

from app.deps import current_user
from app.i18n import translate as t

from app.services import groups
from app.views import templates

router = APIRouter()
NO_STORE = {"Cache-Control": "no-store"}


def render_invite(request: Request, group, user, *, error=None, status_code=200):
    token = group["invite_token"]

    bot_link = (
        f"https://t.me/{Config.BOT_USERNAME}?start={INVITE_PREFIX}{token}"
        if Config.BOT_USERNAME
        else None
    )

    return templates.TemplateResponse(
        request=request,
        name="invite.html",
        context={
            "user": user,
            "group": group,
            "token": token,
            "bot_link": bot_link,
            "error": error,
        },
        status_code=status_code,
        headers=NO_STORE,
    )


@router.get("/invite/{token}")
async def invite_page(request: Request, token: str):
    group = await get_group_by_invite(token)

    if group is None:
        raise HTTPException(404)

    user = await get_user(request.session.get("user_id"))

    if user and user["_id"] in group["members"]:
        return RedirectResponse(f"/groups/{group['_id']}", status_code=303)

    if user is None:
        request.session["invite_token"] = token

    return render_invite(request, group, user)


@router.post("/invite/{token}/join")
async def invite_join(request: Request, token: str, user: dict = Depends(current_user)):
    group = await get_group_by_invite(token)

    if group is None:
        raise HTTPException(404)

    try:
        await groups.join_group_by(group, user["_id"])
    except ValueError as exc:
        return render_invite(request, group, user, error=str(exc), status_code=400)

    request.session["notice"] = t("notice.joined")

    return RedirectResponse(f"/groups/{group['_id']}", status_code=303)


@router.get("/avatars/{user_id}")
async def avatar(request: Request, user_id: str, viewer: dict = Depends(current_user)):
    if user_id != viewer["_id"] and not await share_group(viewer["_id"], user_id):
        raise HTTPException(404)

    value = await get_avatar(user_id)

    if not value or not value.startswith("data:") or ";base64," not in value:
        raise HTTPException(404)

    header, _, encoded = value.partition(";base64,")
    mime = header.removeprefix("data:")

    if mime not in ("image/webp", "image/png", "image/jpeg"):
        raise HTTPException(404)

    etag = f'"{md5(encoded.encode()).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=60"}

    if request.headers.get("If-None-Match") == etag:
        return Response(status_code=304, headers=headers)

    try:
        data = b64decode(encoded, validate=True)
    except Base64Error:
        raise HTTPException(404)

    return Response(data, media_type=mime, headers=headers)
