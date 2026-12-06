from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.deps import current_user, group_member
from app.i18n import translate as t
from app.services import wishlists
from app.views import templates

router = APIRouter()


def render_wishlist(
    request: Request,
    group: dict,
    user: dict,
    wishlist: dict,
    *,
    notice: str | None = None,
    error: str | None = None,
    status_code: int = 200,
):
    return templates.TemplateResponse(
        request=request,
        name="wishlist/edit.html",
        context={
            "group": dict(group, id=group["_id"]),
            "user": user,
            "wishlist": wishlist,
            "notice": notice,
            "error": error,
            "limits": wishlists.WISHLIST_LIMITS,
        },
        status_code=status_code,
    )


@router.get("/groups/{group_id}/wishlist")
async def wishlist_page(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    wishlist = await wishlists.get_wishlist(group["_id"], user["_id"])

    return render_wishlist(
        request, group, user, wishlist, notice=request.session.pop("notice", None)
    )


@router.post("/groups/{group_id}/wishlist")
async def save_wishlist(
    request: Request,
    titles: Annotated[list[str], Form(alias="title")] = [],
    urls: Annotated[list[str], Form(alias="url")] = [],
    avoid: Annotated[str, Form()] = "",
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    try:
        wishlist = await wishlists.save_wishlist(
            group["_id"], user["_id"], titles, urls, avoid
        )
    except ValueError as exc:
        return render_wishlist(
            request,
            group,
            user,
            wishlists.wishlist_draft(titles, urls, avoid),
            error=str(exc),
            status_code=422,
        )

    if wishlist is None:
        raise HTTPException(404)

    return render_wishlist(
        request, group, user, wishlist, notice=t("notice.wishlist_saved")
    )
