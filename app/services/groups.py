"""инвайты в санту и состояния групп (участники и подарки)"""

from datetime import datetime, timezone
from secrets import token_hex

from app.db.client import new_id
from app.i18n import LocalizedError
from app.db.groups import (
    add_member,
    create_group,
    get_group_by_code,
    remove_account_from_groups,
    save_exclusions,
)
from app.db.users import can_join_groups, get_member_profiles
from app.db.types import Exclusion, GroupDocument
from app.services.schedule_time import scheduled_time


# TODO: мб оптимизировать
def generate_group_code() -> str:
    return token_hex(8).upper()


async def create_new_group(
    name: str, owner_id: str, code: str, budget: int, draw_date: str, gift_date: str
) -> str:
    draw_date = datetime.strptime(draw_date, "%Y-%m-%dT%H:%M").isoformat(
        timespec="minutes"
    )

    gift_date = datetime.strptime(gift_date, "%Y-%m-%dT%H:%M").isoformat(
        timespec="minutes"
    )

    draw_at = scheduled_time(draw_date)
    gift_at = scheduled_time(gift_date)

    now = datetime.now(timezone.utc)

    if draw_at < now:
        raise LocalizedError("err.draw_past")

    if gift_at < now:
        raise LocalizedError("err.gift_past")

    if gift_at < draw_at:
        raise LocalizedError("err.gift_before_draw")

    group = await create_group(name, owner_id, code, budget, draw_date, gift_date)

    if not group:
        raise Exception("Не удалось создать группу.")

    if not await can_join_groups(owner_id):
        await remove_account_from_groups(owner_id)
        raise LocalizedError("err.account_deleting")

    group_code = group.get("code")

    return group_code


async def join_group_by(group: GroupDocument | None, user_id: str) -> GroupDocument:
    if not group:
        raise LocalizedError("err.group_not_found")

    if user_id in group["members"]:
        return group

    if group["status"] != "open":
        raise LocalizedError("err.group_closed")

    if not await add_member(group["_id"], user_id):
        raise LocalizedError("err.join_failed")

    if not await can_join_groups(user_id):
        await remove_account_from_groups(user_id)
        raise LocalizedError("err.account_deleting")

    return group


async def join_group(group_code: str, user_id: str) -> GroupDocument:
    return await join_group_by(
        await get_group_by_code(group_code.strip().upper()), user_id
    )


AVATAR_TONES = 6


async def member_cards(group: GroupDocument, viewer_id: str) -> list[dict]:
    profiles = {p["_id"]: p for p in await get_member_profiles(group["members"])}
    cards = []

    for uid in group["members"]:
        profile = profiles.get(uid)

        if not profile:
            continue

        cards.append(
            {
                "id": uid,
                "name": profile["name"],
                "initial": profile["name"][:1].upper() or "?",
                "tone": int(uid[:4], 16) % AVATAR_TONES,
                "has_avatar": bool(profile.get("has_avatar")),
                "owner": uid == group["owner_id"],
                "you": uid == viewer_id,
            }
        )

    return cards


def exclusion_id(exclusion: Exclusion) -> str:
    return exclusion.get("id", f"{exclusion['a']}:{exclusion['b']}")


async def update_exclusions(group: GroupDocument, exclusions: list[Exclusion]):
    if group["status"] != "open":
        raise LocalizedError("err.exclusions_locked")

    if not await save_exclusions(
        group["_id"], exclusions, previous=group["exclusions"]
    ):
        raise LocalizedError("err.group_changed")


async def add_exclusion(group: GroupDocument, a: str, b: str):
    if a == b or a not in group["members"] or b not in group["members"]:
        raise LocalizedError("err.exclusion_pick_two")

    exclusions = group["exclusions"]

    if any({e["a"], e["b"]} == {a, b} for e in exclusions):
        raise LocalizedError("err.exclusion_exists")

    await update_exclusions(group, [*exclusions, {"id": new_id(), "a": a, "b": b}])


async def delete_exclusion(group: GroupDocument, exclusion_id_to_delete: str):
    exclusions = [
        e for e in group["exclusions"] if exclusion_id(e) != exclusion_id_to_delete
    ]

    await update_exclusions(group, exclusions)


def gifting_is_open(group: GroupDocument, now: datetime | None = None) -> bool:
    if group.get("gifting_started"):
        return True

    try:
        gift_at = scheduled_time(group["gift_date"])
    except ValueError:
        return False

    return (now or datetime.now(timezone.utc)) >= gift_at
