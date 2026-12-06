from datetime import datetime, timezone
from secrets import token_urlsafe

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.db import client
from app.db.types import GroupDocument

public = {
    "_id": 1,
    "name": 1,
    "code": 1,
    "invite_token": 1,
    "owner_id": 1,
    "members": 1,
    "status": 1,
    "budget": 1,
    "draw_date": 1,
    "gift_date": 1,
    "gifting_started": 1,
    "draw_notice_pending": 1,
    "created_at": 1,
    "exclusions": 1,
}


async def create_group(
    name, owner_id, code, budget, draw_date, gift_date
) -> GroupDocument:
    group: GroupDocument = {
        "_id": client.new_id(),
        "name": name,
        "owner_id": owner_id,
        "code": code,
        "invite_token": token_urlsafe(12),
        "budget": budget,
        "draw_date": draw_date,
        "gift_date": gift_date,
        "status": "open",
        "created_at": datetime.now(timezone.utc),
        "members": [owner_id],
        "exclusions": [],
    }

    await client.db.groups.insert_one(group)

    return group


async def get_withdrawals(group_id: str) -> list[dict]:
    row = await client.db.groups.find_one({"_id": group_id}, {"withdrawals": 1})

    return row.get("withdrawals", []) if row else []


async def get_group(group_id) -> GroupDocument | None:
    return await client.db.groups.find_one({"_id": group_id}, public)


async def group_is_active(group_id, *, member_id) -> bool:
    row = await client.db.groups.find_one(
        {"_id": group_id, "members": member_id, "status": {"$ne": "deleting"}},
        {"_id": 1},
    )

    return row is not None


def _eligible_for_deletion(group_id: str, owner_id: str) -> dict:
    received_by = {
        "$map": {
            "input": {
                "$filter": {
                    "input": {"$ifNull": ["$pairs", []]},
                    "as": "pair",
                    "cond": {"$eq": ["$$pair.received", True]},
                }
            },
            "as": "pair",
            "in": "$$pair.receiver_id",
        }
    }

    return {
        "_id": group_id,
        "owner_id": owner_id,
        "status": {"$in": ["drawn", "revealed", "deleting"]},
        "members.0": {"$exists": True},
        "$expr": {"$setIsSubset": ["$members", received_by]},
    }


async def can_delete_group(group_id: str, owner_id: str) -> bool:
    group = await client.db.groups.find_one(
        _eligible_for_deletion(group_id, owner_id), {"_id": 1}
    )

    return group is not None


async def delete_group(group_id, owner_id) -> dict | None:
    result = await client.db.groups.update_one(
        _eligible_for_deletion(group_id, owner_id), {"$set": {"status": "deleting"}}
    )

    if not result.matched_count:
        return None

    await client.db.messages.delete_many({"group_id": group_id})
    await client.db.wishlists.delete_many({"group_id": group_id})

    return await client.db.groups.find_one_and_delete(
        {"_id": group_id, "owner_id": owner_id, "status": "deleting"},
        projection={"name": 1, "members": 1, "pairs": 1},
    )


async def get_group_by_code(code) -> GroupDocument | None:
    return await client.db.groups.find_one(
        {"code": code, "status": {"$ne": "archived"}}, public
    )


async def get_group_by_invite(token) -> GroupDocument | None:
    if not isinstance(token, str) or not token:
        return None

    return await client.db.groups.find_one(
        {"invite_token": token, "status": {"$ne": "archived"}}, public
    )


async def prepare_invite_token(group_id) -> str | None:
    """у групп, созданных до появления токенов, он создаётся при первом открытии"""

    for _ in range(3):
        token = token_urlsafe(12)

        try:
            row = await client.db.groups.find_one_and_update(
                {"_id": group_id, "invite_token": {"$exists": False}},
                {"$set": {"invite_token": token}},
                projection={"invite_token": 1},
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            continue

        if row is None:
            row = await client.db.groups.find_one(
                {"_id": group_id}, {"invite_token": 1}
            )

        return row.get("invite_token") if row else None

    return None


async def share_group(user_id, other_id) -> bool:
    row = await client.db.groups.find_one(
        {"members": {"$all": [user_id, other_id]}}, {"_id": 1}
    )

    return row is not None


async def get_member(group_id, user_id) -> GroupDocument | None:
    return await client.db.groups.find_one(
        {"_id": group_id, "members": user_id}, public
    )


async def list_groups(user_id) -> list[GroupDocument]:
    return await client.db.groups.find({"members": user_id}, public).to_list()


async def add_member(group_id, user_id) -> bool:
    result = await client.db.groups.update_one(
        {"_id": group_id, "status": "open", "members": {"$ne": user_id}},
        {"$addToSet": {"members": user_id}, "$unset": {"draw_blocked": ""}},
    )

    return bool(result.modified_count)


async def remove_member(group_id, user_id) -> bool:
    result = await client.db.groups.update_one(
        {
            "_id": group_id,
            "status": "open",
            "members": user_id,
            "owner_id": {"$ne": user_id},
        },
        {
            "$pull": {
                "members": user_id,
                "exclusions": {"$or": [{"a": user_id}, {"b": user_id}]},
            },
            "$unset": {"draw_blocked": ""},
        },
    )

    return bool(result.modified_count)


async def remove_account_from_groups(user_id: str) -> None:
    groups = client.db.groups

    affected_pair = {
        "cancelled": True,
        "$or": [{"giver_id": user_id}, {"receiver_id": user_id}],
    }

    affected_elements = [
        {"$or": [{"affected.giver_id": user_id}, {"affected.receiver_id": user_id}]}
    ]

    memberships = {"$or": [{"members": user_id}, {"owner_id": user_id}]}

    while group := await groups.find_one(memberships):
        group_id = group["_id"]
        remaining = [member for member in group["members"] if member != user_id]
        owner = group["owner_id"]

        snapshot = {
            "_id": group_id,
            "owner_id": owner,
            "members": group["members"],
            "status": group["status"],
        }

        if owner == user_id and (not remaining or group["status"] == "deleting"):
            if await delete_group(group_id, owner):
                await client.db.notifications.delete_many({"group_id": group_id})
                continue

        changes = {
            "$pull": {
                "members": user_id,
                "exclusions": {"$or": [{"a": user_id}, {"b": user_id}]},
            },
            "$unset": {"draw_blocked": ""},
        }

        if owner == user_id:
            if remaining:
                changes["$set"] = {"owner_id": remaining[0]}
            else:
                changes["$set"] = {"owner_id": None, "status": "archived"}

        if "pairs" in group:
            changes.setdefault("$set", {})["pairs.$[affected].cancelled"] = True
            await groups.update_one(
                snapshot,
                changes,
                array_filters=affected_elements,
            )
        else:
            await groups.update_one(snapshot, changes)

    async for group in groups.find(
        {"pairs": {"$elemMatch": affected_pair}}, {"pairs": 1}
    ):
        pair_ids = [
            pair["id"]
            for pair in group["pairs"]
            if pair.get("cancelled")
            and user_id in (pair.get("giver_id"), pair.get("receiver_id"))
        ]

        query = {"group_id": group["_id"], "pair_id": {"$in": pair_ids}}
        await client.db.messages.delete_many(query)
        await client.db.notifications.delete_many(query)
        await groups.update_one(
            {"_id": group["_id"]},
            {
                "$unset": {
                    "pairs.$[giver].giver_id": "",
                    "pairs.$[receiver].receiver_id": "",
                }
            },
            array_filters=[
                {"giver.giver_id": user_id, "giver.cancelled": True},
                {"receiver.receiver_id": user_id, "receiver.cancelled": True},
            ],
        )


async def save_exclusions(group_id, exclusions, *, previous=None) -> bool:
    members = list({e[key] for e in exclusions for key in ("a", "b")})
    query = {"_id": group_id, "status": "open"}

    if members:
        query["members"] = {"$all": members}

    if previous is not None:
        query["exclusions"] = previous

    result = await client.db.groups.update_one(
        query, {"$set": {"exclusions": exclusions}, "$unset": {"draw_blocked": ""}}
    )

    return bool(result.matched_count)


async def due_groups(status, field, date, **conditions) -> list[GroupDocument]:
    if field not in ("draw_date", "gift_date"):
        raise ValueError("Unknown group date")

    query = {"status": status, field: {"$gt": "", "$lte": date}, **conditions}

    return await client.db.groups.find(query, public).sort(field).to_list()


async def block_scheduled_draw(group: GroupDocument) -> None:
    await client.db.groups.update_one(
        {
            "_id": group["_id"],
            "status": "open",
            "members": group["members"],
            "exclusions": group["exclusions"],
            "draw_date": group["draw_date"],
        },
        {"$set": {"draw_blocked": True}},
    )


async def mark_reminded(group_id, status, reminder) -> bool:
    result = await client.db.groups.update_one(
        {"_id": group_id, "status": status, "reminders": {"$ne": reminder}},
        {"$addToSet": {"reminders": reminder}},
    )

    return bool(result.modified_count)


async def start_gifting(group_id, owner_id, *, scheduled: bool = False) -> bool | None:
    previous = await client.db.groups.find_one_and_update(
        {"_id": group_id, "owner_id": owner_id, "status": "drawn"},
        [
            {
                "$set": {
                    "gifting_started": True,
                    "gifting_started_at": {
                        "$cond": [
                            {"$eq": ["$gifting_started", True]},
                            {"$ifNull": ["$gifting_started_at", "$$REMOVE"]},
                            "$$NOW",
                        ]
                    },
                    "gift_notice_pending": {
                        "$cond": [
                            {"$eq": ["$gifting_started", True]},
                            {"$ifNull": ["$gift_notice_pending", "$$REMOVE"]},
                            "scheduled" if scheduled else "manual",
                        ]
                    },
                }
            }
        ],
        projection={"gifting_started": 1},
    )

    if previous is None:
        return None

    return not previous.get("gifting_started", False)
