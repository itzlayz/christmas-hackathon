"""выход участника после жеребьевки

например, алексей дарит лене, а лена - роме. если лена выходит, алексей теперь дарит роме.
если алексей и рома не могут дарить друг другу из-за исключений, находится пара, которая ещё не купила подарок.
например, кирилл дарит татьяне. тогда пары меняются: кирилл дарит роме, а алексей дарит татьяне.

если подходящей пары нет, автоматом решить не получится. участники останутся без пары, а организатор разберётся вручную.
"""

from datetime import datetime, timezone
from secrets import SystemRandom

from app.db import client, users
from app.db.pairs import apply_withdrawal, get_group_with_pairs
from app.i18n import LocalizedError


def _row(giver_id: str, receiver_id: str) -> dict:
    return {
        "id": client.new_id(),
        "giver_id": giver_id,
        "receiver_id": receiver_id,
        "bought": False,
        "received": False,
        "from_withdrawal": True,
    }


def plan_withdrawal(group: dict, leaver: str) -> dict:
    blocked = {frozenset((e["a"], e["b"])) for e in group["exclusions"]}
    active = [p for p in group["pairs"] if not p.get("cancelled")]

    given = next((p for p in active if p["giver_id"] == leaver), None)
    incoming = next((p for p in active if p["receiver_id"] == leaver), None)

    cancelled = {p["id"] for p in (given, incoming) if p}
    created: list[dict] = []

    outcome = "none"
    swapped = None

    giver_id = incoming["giver_id"] if incoming else None
    receiver_id = given["receiver_id"] if given else None

    if giver_id and receiver_id and giver_id != receiver_id:
        if frozenset((giver_id, receiver_id)) not in blocked:
            created.append(_row(giver_id, receiver_id))
            outcome = "bridged"
        else:
            candidates = [
                p
                for p in active
                if p["id"] not in cancelled
                and not p["bought"]
                and p["giver_id"] not in (giver_id, receiver_id)
                and p["receiver_id"] not in (giver_id, receiver_id)
                and frozenset((p["giver_id"], receiver_id)) not in blocked
                and frozenset((giver_id, p["receiver_id"])) not in blocked
            ]

            SystemRandom().shuffle(candidates)
            outcome = "unresolved"

            if candidates:
                swapped = candidates[0]
                cancelled.add(swapped["id"])

                created += [
                    _row(swapped["giver_id"], receiver_id),
                    _row(giver_id, swapped["receiver_id"]),
                ]

                outcome = "swapped"

    return {
        "cancelled": cancelled,
        "created": created,
        "outcome": outcome,
        "giver_id": giver_id,
        "receiver_id": receiver_id,
        "leaver_bought": bool(given and given["bought"]),
        "giver_bought": bool(incoming and incoming["bought"]),
        "swap_giver_id": swapped["giver_id"] if swapped else None,
        "swap_receiver_id": swapped["receiver_id"] if swapped else None,
    }


async def withdraw_member(group_id: str, user_id: str) -> dict:
    group = await get_group_with_pairs(group_id)

    if group is None or user_id not in group["members"]:
        raise LocalizedError("err.withdraw_state")

    if group["status"] != "drawn":
        raise LocalizedError("err.withdraw_state")

    if group["owner_id"] == user_id:
        raise LocalizedError("err.withdraw_owner")

    plan = plan_withdrawal(group, user_id)

    ids = [i for i in (user_id, plan["giver_id"], plan["receiver_id"]) if i]
    names = {u["_id"]: u["name"][:160] for u in await users.get_profiles(ids)}

    pairs = []

    for pair in group["pairs"]:
        if pair["id"] in plan["cancelled"]:
            pair = {**pair, "cancelled": True}

            if user_id in (pair.get("giver_id"), pair.get("receiver_id")):
                pair["withdrawn"] = True
                pair.pop(
                    "giver_id" if pair.get("giver_id") == user_id else "receiver_id"
                )

        pairs.append(pair)

    pairs += plan["created"]

    record = {
        "user_id": user_id,
        "name": names.get(user_id, ""),
        "giver_name": names.get(plan["giver_id"], ""),
        "receiver_name": names.get(plan["receiver_id"], ""),
        "outcome": plan["outcome"],
        "giver_id": plan["giver_id"],
        "receiver_id": plan["receiver_id"],
        "leaver_bought": plan["leaver_bought"],
        "giver_bought": plan["giver_bought"],
        "swap_giver_id": plan["swap_giver_id"],
        "swap_receiver_id": plan["swap_receiver_id"],
        "at": datetime.now(timezone.utc),
    }

    if not await apply_withdrawal(group, user_id, pairs, record):
        raise LocalizedError("err.withdraw_changed")

    # удаляем переписку с пропавшей парой
    query = {"group_id": group_id, "pair_id": {"$in": list(plan["cancelled"])}}

    await client.db.messages.delete_many(query)
    await client.db.notifications.delete_many(query)

    return {"group": group, "record": record}


def withdrawal_notes(group: dict, viewer_id: str, translate) -> list[str]:
    """заметки на странице группы: каждому только то, что касается его самого"""

    notes = []
    owner = group["owner_id"] == viewer_id

    for r in group.get("withdrawals", [])[-5:]:
        name = r["name"] or translate("common.participant")

        if owner:
            notes.append(translate("withdraw.owner_summary"))

        if viewer_id == r["giver_id"]:
            if r["outcome"] == "unresolved":
                notes.append(translate("withdraw.note_unresolved", name=name))
            else:
                text = translate("withdraw.note_giver", name=name)

                if r["giver_bought"]:
                    text += " " + translate("withdraw.note_giver_bought", name=name)

                notes.append(text)
        elif viewer_id == r["swap_giver_id"]:
            notes.append(translate("withdraw.note_swapped"))
        elif viewer_id in (r["receiver_id"], r["swap_receiver_id"]):
            notes.append(translate("withdraw.note_receiver"))

    return notes
