from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.db import users
from app.i18n import LANGS

router = APIRouter()


def safe_path(value: str | None) -> str | None:
    if not value or not value.startswith("/") or value.startswith("//"):
        return None

    if "\\" in value or any(ord(char) < 32 for char in value):
        return None

    return value


def referer_path(request: Request) -> str | None:
    referer = request.headers.get("referer")

    if not referer:
        return None

    parts = urlsplit(referer)

    if parts.netloc != request.url.netloc:
        return None

    return safe_path(parts.path + (f"?{parts.query}" if parts.query else ""))


@router.get("/lang/{code}", include_in_schema=False)
async def switch_language(request: Request, code: str, next: str | None = None):
    if code not in LANGS:
        raise HTTPException(404)

    request.session["lang"] = code

    if user_id := request.session.get("user_id"):
        await users.set_lang(user_id, code)

    target = safe_path(next) or referer_path(request) or "/"

    return RedirectResponse(target, status_code=303)
