from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.db import groups, pairs

from app.db.pairs import get_given_pair, get_revealed_pairs
from app.db.users import get_profiles

from app.db.wishlists import get_wishlist
from app.deps import current_user, group_member, group_owner
from app.i18n import translate as t

from app.services.draw import run_draw
from app.services.groups import gifting_is_open

from app.services.scheduler import wake_schedule
from app.views import templates

router = APIRouter(
    prefix="/groups/{group_id}",
    dependencies=[Depends(group_member)],
)


@router.get("/recipient")
async def recipient_page(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    group_id = group["_id"]
    pair = await get_given_pair(group_id, user["_id"])

    if pair is None:
        raise HTTPException(404)

    receiver_id = pair["receiver_id"]

    profiles = await get_profiles([receiver_id])
    wishlist = await get_wishlist(group_id, receiver_id)

    return templates.TemplateResponse(
        request=request,
        name="groups/recipient.html",
        context={
            "group": dict(group, id=group_id),
            "user": user,
            "recipient": profiles[0] if profiles else {"name": t("common.participant")},
            "wishlist": wishlist or {"items": [], "avoid": ""},
            "bought": pair["bought"],
            "can_buy": group["status"] == "drawn",
        },
    )


@router.get("/reveal")
async def reveal_page(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    group_id = group["_id"]
    pairs = await get_revealed_pairs(group_id)

    if pairs is None:
        raise HTTPException(404)

    profiles = await get_profiles(group["members"])
    names = {profile["_id"]: profile["name"] for profile in profiles}

    return templates.TemplateResponse(
        request=request,
        name="groups/reveal.html",
        context={
            "group": dict(group, id=group_id),
            "user": user,
            "pairs": [
                {
                    "giver": names.get(pair["giver_id"], t("common.participant")),
                    "receiver": names.get(pair["receiver_id"], t("common.participant")),
                }
                for pair in pairs
            ],
        },
    )


@router.post("/draw")
async def draw(request: Request, group: dict = Depends(group_owner)):
    group_id = group["_id"]

    try:
        await run_draw(group)
    except ValueError as exc:
        request.session[f"group_error:{group_id}"] = str(exc)
    else:
        wake_schedule()

    return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)


@router.post("/gifting/start")
async def start_gifting(request: Request, group: dict = Depends(group_owner)):
    group_id = group["_id"]
    started = await groups.start_gifting(group_id, group["owner_id"])

    if started is None:
        raise HTTPException(409)

    if started:
        wake_schedule()

    return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)


@router.get("/progress")
async def gift_progress(request: Request, group: dict = Depends(group_owner)):
    if group["status"] not in ("drawn", "revealed"):
        raise HTTPException(404)

    progress = await pairs.get_progress(group["_id"])

    if progress is None:
        raise HTTPException(404)

    return templates.TemplateResponse(
        request=request,
        name="partials/progress.html",
        context={
            "group": dict(group, id=group["_id"]),
            "progress": progress,
            "can_delete": await groups.can_delete_group(
                group["_id"], group["owner_id"]
            ),
        },
    )


@router.post("/reveal")
async def reveal(request: Request, group: dict = Depends(group_owner)):
    group_id = group["_id"]

    if group["status"] != "revealed" and not await pairs.reveal_group(group_id):
        request.session[f"group_error:{group_id}"] = t("err.reveal_wait")

        return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)

    return RedirectResponse(request.url_for("reveal_page", group_id=group_id), 303)


@router.post("/bought")
async def mark_bought(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    group_id = group["_id"]

    if not await pairs.mark_bought(group_id, user["_id"]):
        raise HTTPException(409)

    if request.headers.get("HX-Request") != "true":
        return RedirectResponse(
            request.url_for("recipient_page", group_id=group_id), 303
        )

    return templates.TemplateResponse(
        request=request,
        name="partials/bought.html",
        context={"group": {"id": group_id}, "bought": True},
    )


@router.post("/received")
async def mark_received(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    group_id = group["_id"]

    if not gifting_is_open(group):
        raise HTTPException(409)

    if not group.get("gifting_started") and await groups.start_gifting(
        group_id, group["owner_id"], scheduled=True
    ):
        wake_schedule()

    if not await pairs.mark_received(group_id, user["_id"]):
        raise HTTPException(409)

    if request.headers.get("HX-Request") != "true":
        return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)

    return templates.TemplateResponse(
        request=request,
        name="partials/my_gift.html",
        context={"group": {"id": group_id}, "received": True},
    )
