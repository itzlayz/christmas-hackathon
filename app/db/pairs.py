from app.db import client
from app.db.types import GiftPair, GiftProgress, ReceivedPair


def _active_pair(**fields) -> dict:
    return {"$elemMatch": {**fields, "cancelled": {"$ne": True}}}


async def pair_is_active(group_id: str, pair_id: str) -> bool:
    row = await client.db.groups.find_one(
        {
            "_id": group_id,
            "status": {"$ne": "deleting"},
            "pairs": _active_pair(id=pair_id),
        },
        {"_id": 1},
    )

    return row is not None


async def save_pairs(group_id, members, exclusions, pairs) -> bool:
    expected = sorted(members)
    blocked = {frozenset((e["a"], e["b"])) for e in exclusions}

    if (
        sorted(pair["giver_id"] for pair in pairs) != expected
        or sorted(pair["receiver_id"] for pair in pairs) != expected
        or any(
            pair["giver_id"] == pair["receiver_id"]
            or frozenset((pair["giver_id"], pair["receiver_id"])) in blocked
            for pair in pairs
        )
    ):
        return False

    rows = [
        {
            "id": client.new_id(),
            "giver_id": pair["giver_id"],
            "receiver_id": pair["receiver_id"],
            "bought": False,
            "received": False,
        }
        for pair in pairs
    ]

    result = await client.db.groups.update_one(
        {
            "_id": group_id,
            "status": "open",
            "members": members,
            "exclusions": exclusions,
        },
        {
            "$set": {"pairs": rows, "status": "drawn", "draw_notice_pending": True},
            "$currentDate": {"drawn_at": True},
        },
    )

    return bool(result.modified_count)


async def get_given_pair(group_id, user_id) -> GiftPair | None:
    row = await client.db.groups.find_one(
        {"_id": group_id, "pairs": _active_pair(giver_id=user_id)},
        {"_id": 0, "pairs.$": 1},
    )

    return row["pairs"][0] if row else None


async def get_incoming_pair(group_id, user_id) -> GiftPair | None:
    row = await client.db.groups.find_one(
        {"_id": group_id, "pairs": _active_pair(receiver_id=user_id)},
        {"_id": 0, "pairs.$": 1},
    )

    return row["pairs"][0] if row else None


async def get_received_pair(group_id, user_id) -> ReceivedPair | None:
    pair = await get_incoming_pair(group_id, user_id)

    return {"id": pair["id"], "received": pair["received"]} if pair else None


async def mark_bought(group_id, user_id) -> bool:
    result = await client.db.groups.update_one(
        {"_id": group_id, "status": "drawn", "pairs": _active_pair(giver_id=user_id)},
        {"$set": {"pairs.$.bought": True}},
    )

    return bool(result.matched_count)


async def mark_received(group_id, user_id) -> bool:
    result = await client.db.groups.update_one(
        {
            "_id": group_id,
            "status": "drawn",
            "pairs": _active_pair(receiver_id=user_id),
        },
        {"$set": {"pairs.$.received": True}},
    )

    return bool(result.matched_count)


async def get_progress(group_id) -> GiftProgress | None:
    row = await client.db.groups.find_one(
        {"_id": group_id},
        {"pairs.bought": 1, "pairs.received": 1, "pairs.cancelled": 1},
    )

    if row is None:
        return None

    pairs = [pair for pair in row.get("pairs", []) if not pair.get("cancelled")]

    return {
        "total": len(pairs),
        "bought": sum(p["bought"] for p in pairs),
        "received": sum(p["received"] for p in pairs),
    }


async def reveal_group(group_id) -> bool:
    result = await client.db.groups.update_one(
        {
            "_id": group_id,
            "status": "drawn",
            "pairs.0": {"$exists": True},
            "pairs": {"$not": _active_pair(received={"$ne": True})},
        },
        {"$set": {"status": "revealed"}},
    )

    return bool(result.modified_count)


async def get_revealed_pairs(group_id) -> list[GiftPair] | None:
    row = await client.db.groups.find_one(
        {"_id": group_id, "status": "revealed"}, {"pairs": 1}
    )

    return [pair for pair in row["pairs"] if not pair.get("cancelled")] if row else None


async def get_group_with_pairs(group_id) -> dict | None:
    return await client.db.groups.find_one({"_id": group_id})


async def apply_withdrawal(
    group: dict, leaver_id: str, pairs: list, record: dict
) -> bool:
    result = await client.db.groups.update_one(
        {
            "_id": group["_id"],
            "status": "drawn",
            "members": group["members"],
            "pairs": group["pairs"],
            "owner_id": {"$ne": leaver_id},
        },
        {
            "$set": {"pairs": pairs},
            "$pull": {
                "members": leaver_id,
                "exclusions": {"$or": [{"a": leaver_id}, {"b": leaver_id}]},
            },
            "$push": {"withdrawals": record},
        },
    )

    return bool(result.modified_count)
