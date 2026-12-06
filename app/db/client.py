from uuid import uuid4

from pymongo import AsyncMongoClient

from app.config import Config

client = None
db = None


def new_id() -> str:
    return uuid4().hex


async def connect():
    global client, db
    client = AsyncMongoClient(Config.MONGO_URL, tz_aware=True)
    db = client.get_default_database("christmas_hackathon")

    await db.users.create_index("email", unique=True)
    await db.users.create_index("telegram_id", unique=True, sparse=True)
    await db.telegram_logins.create_index("expires_at", expireAfterSeconds=0)
    await db.users.create_index(
        "tg_token",
        unique=True,
        partialFilterExpression={"tg_token": {"$type": "string"}},
    )

    await db.groups.create_index("code", unique=True)
    await db.groups.create_index("members")
    await db.groups.create_index(
        "invite_token",
        unique=True,
        partialFilterExpression={"invite_token": {"$type": "string"}},
    )

    await db.groups.create_index([("status", 1), ("draw_date", 1)])
    await db.groups.create_index([("status", 1), ("gift_date", 1)])
    await db.groups.create_index("draw_notice_pending", sparse=True)
    await db.groups.create_index("gift_notice_pending", sparse=True)

    await db.wishlists.create_index([("group_id", 1), ("user_id", 1)], unique=True)
    await db.notifications.create_index([("pending", 1), ("available_at", 1)])
    await db.notifications.create_index("expires_at", expireAfterSeconds=0)
    await db.messages.create_index(
        [("group_id", 1), ("pair_id", 1), ("time", 1), ("_id", 1)]
    )


async def close():
    global client, db

    if client is not None:
        await client.close()

    client = None
    db = None
