from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from types import EllipsisType

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.db import client
from app.db.types import UserDocument, UserProfile


async def create_user(email, password_hash, name, tg_token=None) -> UserDocument:
    user: UserDocument = {
        "_id": client.new_id(),
        "email": email.strip().lower(),
        "password_hash": password_hash,
        "name": name,
        "avatar": None,
        "chat_id": None,
    }

    if tg_token:
        user["tg_token"] = tg_token

        user["tg_token_expires"] = datetime.now(timezone.utc).replace(
            microsecond=0
        ) + timedelta(minutes=15)

    await client.db.users.insert_one(user)

    return user


async def get_user(user_id) -> UserDocument | None:
    if user_id is None:
        return None

    return await client.db.users.find_one({"_id": user_id})


async def get_user_by_email(email) -> UserDocument | None:
    return await client.db.users.find_one({"email": email.strip().lower()})


async def resolve_telegram_user(telegram_id: str, name: str) -> UserDocument | None:
    users = client.db.users
    identity = {"telegram_id": telegram_id}
    existing = await users.find_one(identity)

    if existing:
        return existing

    link = {"chat_id": telegram_id, "telegram_id": {"$exists": False}}
    linked = await users.find(link).limit(2).to_list()

    if len(linked) > 1:
        return None

    try:
        if linked:
            claimed = await users.find_one_and_update(
                {"_id": linked[0]["_id"], **link},
                {"$set": identity},
                return_document=ReturnDocument.AFTER,
            )

            return claimed or await users.find_one(identity)

        return await users.find_one_and_update(
            identity,
            {
                "$setOnInsert": {
                    "_id": client.new_id(),
                    "email": f"telegram:{telegram_id}",
                    "password_hash": None,
                    "name": name,
                    "avatar": None,
                    "chat_id": None,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        return await users.find_one(identity)


def _active_telegram_login(token: str) -> dict:
    return {
        "_id": sha256(token.encode()).hexdigest(),
        "expires_at": {"$gt": datetime.now(timezone.utc)},
    }


async def create_telegram_login(lang: str | None = None) -> str:
    token = token_urlsafe(24)
    await client.db.telegram_logins.insert_one(
        {
            "_id": sha256(token.encode()).hexdigest(),
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
            **({"lang": lang} if lang else {}),
        }
    )

    return token


async def get_telegram_login(token: str) -> dict | None:
    return await client.db.telegram_logins.find_one(_active_telegram_login(token))


async def confirm_telegram_login(token: str, telegram_id: int, name: str) -> bool:
    result = await client.db.telegram_logins.update_one(
        {**_active_telegram_login(token), "telegram_id": {"$exists": False}},
        {"$set": {"telegram_id": telegram_id, "name": name}},
    )

    return bool(result.modified_count)


async def consume_telegram_login(token: str, telegram_id: int) -> bool:
    result = await client.db.telegram_logins.delete_one(
        {**_active_telegram_login(token), "telegram_id": telegram_id}
    )

    return bool(result.deleted_count)


async def set_avatar(user_id: str, avatar: str) -> None:
    await client.db.users.update_one({"_id": user_id}, {"$set": {"avatar": avatar}})


async def get_user_by_token(token) -> UserDocument | None:
    if not token:
        return None

    return await client.db.users.find_one({"tg_token": token})


async def set_token(user_id, token) -> bool:
    if not token:
        raise ValueError("empty tg token")

    result = await client.db.users.update_one(
        {"_id": user_id},
        {
            "$set": {
                "tg_token": token,
                "tg_token_expires": datetime.now(timezone.utc).replace(microsecond=0)
                + timedelta(minutes=15),
            }
        },
    )

    return bool(result.matched_count)


async def bind_telegram(token, chat_id) -> UserDocument | None:
    if not token:
        return None

    return await client.db.users.find_one_and_update(
        {"tg_token": token, "tg_token_expires": {"$gt": datetime.now(timezone.utc)}},
        {
            "$set": {"chat_id": str(chat_id)},
            "$unset": {
                "tg_token": "",
                "tg_token_expires": "",
                "telegram_notifications_disabled": "",
            },
        },
        return_document=ReturnDocument.AFTER,
    )


async def connect_telegram_on_login(user_id: str, telegram_id: str) -> None:
    await client.db.users.update_one(
        {
            "_id": user_id,
            "telegram_id": telegram_id,
            "chat_id": None,
            "telegram_notifications_disabled": {"$ne": True},
        },
        {
            "$set": {"chat_id": telegram_id},
            "$unset": {"tg_token": "", "tg_token_expires": ""},
        },
    )


async def update_user(
    user_id: str, name: str, avatar: str | None | EllipsisType = ...
) -> UserDocument | None:
    changes: dict[str, str | None] = {"name": name}

    if avatar is not ...:
        changes["avatar"] = avatar

    return await client.db.users.find_one_and_update(
        {"_id": user_id},
        {"$set": changes},
        return_document=ReturnDocument.AFTER,
    )


async def delete_user(user_id) -> bool:
    result = await client.db.users.delete_one({"_id": user_id})

    return bool(result.deleted_count)


async def can_join_groups(user_id: str) -> bool:
    user = await client.db.users.find_one(
        {"_id": user_id, "deleting": {"$ne": True}}, {"_id": 1}
    )

    return user is not None


async def get_profiles(user_ids) -> list[UserProfile]:
    return await client.db.users.find({"_id": {"$in": user_ids}}, {"name": 1}).to_list()


async def get_member_profiles(user_ids) -> list[dict]:
    """имя и статус"""

    return await client.db.users.find(
        {"_id": {"$in": user_ids}},
        {
            "name": 1,
            "last_seen": 1,
            "has_avatar": {"$cond": [{"$ifNull": ["$avatar", False]}, True, False]},
        },
    ).to_list()


async def get_avatar(user_id) -> str | None:
    row = await client.db.users.find_one({"_id": user_id}, {"avatar": 1})

    return row.get("avatar") if row else None


async def unbind_telegram(chat_id, *, opt_out: bool = False):
    chat_id = str(chat_id)
    selector: dict = {"chat_id": chat_id}
    changes: dict[str, bool | None] = {"chat_id": None}

    if opt_out:
        selector = {"$or": [selector, {"telegram_id": chat_id, "chat_id": None}]}
        changes["telegram_notifications_disabled"] = True

    await client.db.users.update_many(
        selector,
        {"$set": changes, "$unset": {"tg_token": "", "tg_token_expires": ""}},
    )


async def get_telegram_chats(user_ids: list[str]) -> set[str]:
    rows = await client.db.users.find(
        {"_id": {"$in": user_ids}, "chat_id": {"$type": "string"}},
        {"_id": 0, "chat_id": 1},
    ).to_list()

    return {row["chat_id"] for row in rows}


async def touch(user_id):
    await client.db.users.update_one(
        {"_id": user_id}, {"$max": {"last_seen": datetime.now(timezone.utc)}}
    )


async def set_lang(user_id: str, lang: str) -> None:
    await client.db.users.update_one({"_id": user_id}, {"$set": {"lang": lang}})


async def get_lang_by_telegram(telegram_id) -> str | None:
    telegram_id = str(telegram_id)

    row = await client.db.users.find_one(
        {"$or": [{"chat_id": telegram_id}, {"telegram_id": telegram_id}]},
        {"lang": 1},
    )

    return row.get("lang") if row else None
