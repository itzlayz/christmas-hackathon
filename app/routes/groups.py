from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app.config import Config

from app.db.groups import (
    can_delete_group,
    prepare_invite_token,
    list_groups,
    get_withdrawals,
)
from app.db.groups import get_group_by_code

from app.db.groups import delete_group as delete_group_by_owner

from app.db.pairs import get_given_pair, get_progress, get_received_pair

from app.deps import current_user, group_member, group_owner
from app.i18n import translate as t
from app.views import templates

from app.services import groups
from app.services.groups import member_cards

from app.i18n import LocalizedError

from app.services.notify import notify_group_deletion, notify_withdrawal

from app.services.withdraw import withdraw_member, withdrawal_notes
from app.services.schedule_time import scheduled_time

router = APIRouter()


@router.get("/groups")
async def groups_page(
    request: Request, code: str = "", user: dict = Depends(current_user)
):
    pending_invite = request.session.pop("invite_token", None)

    if pending_invite:
        return RedirectResponse(f"/invite/{pending_invite}", status_code=303)

    groups = await list_groups(user["_id"])

    return templates.TemplateResponse(
        request=request,
        name="groups/list.html",
        context={
            "user": user,
            "groups": [dict(group, id=group["_id"]) for group in groups],
            "code": code,
            "notice": request.session.pop("notice", None),
        },
    )


@router.get("/groups/new")
async def new_group_page(request: Request, user: dict = Depends(current_user)):
    return templates.TemplateResponse(
        request=request,
        name="groups/new.html",
        context={"user": user, "schedule_timezone": Config.SCHEDULE_TIMEZONE.key},
    )


@router.get("/join/{code}")
async def invitation(code: str):
    group = await get_group_by_code(code.strip().upper())

    token = group and (
        group.get("invite_token") or await prepare_invite_token(group["_id"])
    )

    if not token:
        raise HTTPException(404)

    return RedirectResponse(f"/invite/{token}", status_code=307)


@router.get("/groups/{group_id}/members")
async def members_partial(
    request: Request,
    phase: str = "",
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    current_phase = group_phase(group)

    if phase and phase != current_phase:
        return Response(
            status_code=204, headers={"HX-Refresh": "true", "Cache-Control": "no-store"}
        )

    return templates.TemplateResponse(
        request=request,
        name="partials/members.html",
        context={
            "members": await member_cards(group, user["_id"]),
            "group_id": group["_id"],
            "phase": current_phase,
            "partial": True,
        },
        headers={"Cache-Control": "no-store"},
    )


def group_phase(group: dict) -> str:
    if group["status"] == "drawn" and not groups.gifting_is_open(group):
        return "waiting"

    return group["status"]


@router.get("/groups/{group_id}")
async def group_page(
    request: Request,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    group_id = group["_id"]
    members = await member_cards(group, user["_id"])

    names = {m["id"]: m["name"] for m in members}
    invite_token = group.get("invite_token") or await prepare_invite_token(group_id)

    owner = group["owner_id"] == user["_id"]
    group["withdrawals"] = await get_withdrawals(group_id)
    withdraw_notes = withdrawal_notes(group, user["_id"], t)
    group_view = dict(group, id=group_id)
    group_view.pop("withdrawals", None)
    phase = group_phase(group)
    schedule_at = ""

    if phase in ("open", "waiting"):
        date = group["draw_date" if phase == "open" else "gift_date"]

        try:
            schedule_at = scheduled_time(date).isoformat()
        except ValueError:
            pass

    progress = (
        await get_progress(group_id)
        if owner and group["status"] in ("drawn", "revealed", "deleting")
        else None
    )

    given = received = None

    if group["status"] in ("drawn", "revealed"):
        given = await get_given_pair(group_id, user["_id"])
        received = await get_received_pair(group_id, user["_id"])

    # TODO: вынести в сервис
    exclusions = (
        [
            {
                "id": groups.exclusion_id(e),
                "a": names.get(e["a"], t("common.participant")),
                "b": names.get(e["b"], t("common.participant")),
            }
            for e in group["exclusions"]
        ]
        if owner
        else []
    )

    return templates.TemplateResponse(
        request=request,
        name="groups/detail.html",
        context={
            "group": group_view,
            "user": {"name": user["name"]},
            "members": members,
            "invite_link": f"{Config.WEB_APP_URL.rstrip('/')}/invite/{invite_token}",
            "is_owner": owner,
            "can_delete": owner and await can_delete_group(group_id, user["_id"]),
            "exclusions": exclusions,
            "error": request.session.pop(f"group_error:{group_id}", None),
            "progress": progress,
            "gifting_open": phase != "waiting",
            "phase": phase,
            "schedule_at": schedule_at,
            "has_recipient": given is not None,
            "has_santa": received is not None,
            "received": bool(received and received["received"]),
            "withdraw_notes": withdraw_notes,
        },
    )


@router.post("/groups")
async def create_group(
    request: Request,
    name: Annotated[str, Form()],
    budget: Annotated[int, Form(ge=0)],
    draw_date: Annotated[str, Form()],
    gift_date: Annotated[str, Form()],
    user: dict = Depends(current_user),
):
    try:
        code = await groups.create_new_group(
            name=name,
            owner_id=user["_id"],
            code=groups.generate_group_code(),
            budget=budget,
            draw_date=draw_date,
            gift_date=gift_date,
        )
    except ValueError as error:
        return templates.TemplateResponse(
            request=request,
            name="groups/new.html",
            context={"user": user, "error": str(error)},
            status_code=400,
        )

    request.session["notice"] = t("notice.group_created")

    return RedirectResponse(
        request.url_for("groups_page").include_query_params(code=code),
        status_code=303,
    )


@router.post("/groups/join")
async def join_group(
    request: Request,
    code: Annotated[str, Form()],
    user: dict = Depends(current_user),
):
    try:
        group = await groups.join_group(group_code=code, user_id=user["_id"])
    except ValueError as error:
        return templates.TemplateResponse(
            request=request,
            name="groups/list.html",
            context={
                "user": user,
                "groups": [
                    dict(g, id=g["_id"]) for g in await list_groups(user["_id"])
                ],
                "code": code,
                "error": str(error),
            },
            status_code=400,
        )

    request.session["notice"] = t("notice.joined")

    return RedirectResponse(
        request.url_for("group_page", group_id=group["_id"]), status_code=303
    )


@router.post("/groups/{group_id}/delete")
async def delete_group(
    request: Request, background: BackgroundTasks, group: dict = Depends(group_owner)
):
    deleted = await delete_group_by_owner(group["_id"], group["owner_id"])

    if deleted is None:
        request.session[f"group_error:{group['_id']}"] = t("err.delete_wait")

        return RedirectResponse(
            request.url_for("group_page", group_id=group["_id"]), 303
        )

    background.add_task(notify_group_deletion, deleted)
    request.session["notice"] = t("notice.group_deleted")

    return RedirectResponse(request.url_for("groups_page"), status_code=303)


@router.post("/groups/{group_id}/exclusions")
async def add_exclusion(
    request: Request,
    a: Annotated[str, Form()],
    b: Annotated[str, Form()],
    group: dict = Depends(group_owner),
):
    group_id = group["_id"]

    try:
        await groups.add_exclusion(group, a, b)
    except ValueError as exc:
        request.session[f"group_error:{group_id}"] = str(exc)

    return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)


@router.post("/groups/{group_id}/exclusions/{exclusion_id}/delete")
async def delete_exclusion(
    request: Request, exclusion_id: str, group: dict = Depends(group_owner)
):
    group_id = group["_id"]

    try:
        await groups.delete_exclusion(group, exclusion_id)
    except ValueError as exc:
        request.session[f"group_error:{group_id}"] = str(exc)

    return RedirectResponse(request.url_for("group_page", group_id=group_id), 303)


@router.post("/groups/{group_id}/withdraw")
async def withdraw(
    request: Request,
    background: BackgroundTasks,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
):
    try:
        result = await withdraw_member(group["_id"], user["_id"])
    except LocalizedError as error:
        request.session[f"group_error:{group['_id']}"] = t(error.key, **error.params)

        return RedirectResponse(
            request.url_for("group_page", group_id=group["_id"]), status_code=303
        )

    background.add_task(notify_withdrawal, result["group"], result["record"])
    request.session["notice"] = t("notice.withdrew")

    return RedirectResponse(request.url_for("groups_page"), status_code=303)
