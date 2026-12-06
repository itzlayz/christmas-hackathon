from datetime import datetime, timezone

from bson import ObjectId

from app.db import client
from app.db.pairs import pair_is_active
from app.db.types import ChatMessage


async def save_message(group_id, pair_id, role, text) -> bool:
    if role not in ("santa", "recipient"):
        raise ValueError("unknown role")

    message = {
        "_id": str(ObjectId()),
        "group_id": group_id,
        "pair_id": pair_id,
        "role": role,
        "text": text,
        "time": datetime.now(timezone.utc),
    }

    await client.db.messages.insert_one(message)

    if not await pair_is_active(group_id, pair_id):
        await client.db.messages.delete_one({"_id": message["_id"]})
        return False

    return True


async def get_messages(group_id, pair_id, *, include_ids=False) -> list[ChatMessage]:
    return (
        await client.db.messages.find(
            {"group_id": group_id, "pair_id": pair_id},
            {"_id": int(include_ids), "role": 1, "text": 1, "time": 1},
        )
        .sort([("time", 1), ("_id", 1)])
        .to_list()
    )


async def mark_read(group_id, pair_id, message_ids):
    if message_ids:
        await client.db.messages.update_many(
            {
                "group_id": group_id,
                "pair_id": pair_id,
                "_id": {"$in": message_ids},
                "read": {"$ne": True},
            },
            {"$set": {"read": True}},
        )


async def has_unread(group_id, pair_id, role) -> bool:
    row = await client.db.messages.find_one(
        {"group_id": group_id, "pair_id": pair_id, "role": role, "read": {"$ne": True}},
        {"_id": 1},
    )

    return row is not None
