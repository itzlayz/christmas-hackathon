import asyncio
import logging

from datetime import datetime, timedelta, timezone
from html import escape

from aiogram.exceptions import TelegramRetryAfter
from pymongo import UpdateOne

from app.config import Config

from app.db import client, groups, messages, users

from app.i18n import DEFAULT, normalize, tr
from app.notifications import notify

logger = logging.getLogger(__name__)
_delivery_wakeup: asyncio.Event | None = None


def _wake_delivery() -> None:
    if _delivery_wakeup is not None:
        _delivery_wakeup.set()


async def notify_group(
    group: dict,
    key: str,
    *,
    kind="group",
    expires_at=None,
    details_key: str | None = None,
    details_by_user: dict[str, str] | None = None,
    only: set[str] | None = None,
):
    if not Config.BOT_USERNAME or not group["members"]:
        return

    now = datetime.now(timezone.utc)
    group_id = group["_id"]
    details_by_user = details_by_user or {}

    updates = [
        UpdateOne(
            {"_id": f"{group_id}:{user_id}:{kind}:{key}"},
            {
                "$setOnInsert": {
                    "user_id": user_id,
                    "group_id": group_id,
                    "kind": kind,
                    "key": key,
                    "label": group["name"][:160],
                    **(
                        {
                            "details_key": details_key,
                            "details_name": details_by_user[user_id],
                        }
                        if details_key and user_id in details_by_user
                        else {}
                    ),
                    "path": "/groups" if kind == "deletion" else f"/groups/{group_id}",
                    "pending": True,
                    "available_at": now,
                    "deadline": expires_at or now + timedelta(days=7),
                    "expires_at": now + timedelta(days=7),
                }
            },
            upsert=True,
        )
        for user_id in group["members"]
        if only is None or user_id in only
    ]

    if not updates:
        return

    result = await client.db.notifications.bulk_write(updates, ordered=False)

    if result.upserted_count:
        _wake_delivery()


async def notify_withdrawal(group: dict, record: dict) -> None:
    """увед тем кого задел выход человека, и увед организатору"""

    affected = {
        record[k]
        for k in ("giver_id", "receiver_id", "swap_giver_id", "swap_receiver_id")
        if record.get(k)
    }

    affected.add(group["owner_id"])
    affected.discard(record["user_id"])

    await notify_group(
        {**group, "members": [m for m in group["members"] if m != record["user_id"]]},
        "notif.withdrawal",
        kind=f"withdrawal-{record['user_id']}",
        only=affected,
    )


async def notify_group_deletion(group: dict) -> None:
    if not Config.BOT_USERNAME:
        return

    members = set(group["members"])

    santas = {
        pair["receiver_id"]: pair["giver_id"]
        for pair in group.get("pairs", [])
        if not pair.get("cancelled")
        and pair.get("giver_id") in members
        and pair.get("receiver_id") in members
    }

    profiles = await users.get_profiles(list(set(santas.values())))
    names = {user["_id"]: user["name"][:160] for user in profiles}
    await notify_group(
        group,
        "notif.group_deleted",
        kind="deletion",
        details_key="notif.deletion_detail",
        details_by_user={
            receiver: names[giver]
            for receiver, giver in santas.items()
            if giver in names
        },
    )


async def queue_chat(group_id: str, pair_id: str, user_id: str, sender_role: str):
    if not Config.BOT_USERNAME:
        return

    now = datetime.now(timezone.utc)
    role = "santa" if sender_role == "santa" else "recipient"

    label_key = (
        "notif.chat_with_santa" if role == "santa" else "notif.chat_with_recipient"
    )

    await client.db.notifications.update_one(
        {"_id": f"{group_id}:{pair_id}:{user_id}:chat"},
        {
            "$set": {
                "user_id": user_id,
                "group_id": group_id,
                "pair_id": pair_id,
                "sender_role": sender_role,
                "kind": "chat",
                "key": "notif.chat_unread",
                "label_key": label_key,
                "path": f"/groups/{group_id}/chat/{role}",
                "pending": True,
                "deadline": now + timedelta(days=7),
                "expires_at": now + timedelta(days=7),
            },
            "$setOnInsert": {"available_at": now},
            "$inc": {"generation": 1},
        },
        upsert=True,
    )
    _wake_delivery()


async def deliver_claimed(event_id: str, due: dict, now: datetime) -> None:
    queue = client.db.notifications
    lease = now + timedelta(minutes=2)

    event = await queue.find_one_and_update(
        {"_id": event_id, **due}, {"$set": {"available_at": lease}}
    )

    if event is None:
        return

    claim = {
        "_id": event_id,
        "available_at": lease,
        "generation": event.get("generation"),
    }

    delay = await deliver_event(event, now)

    update = (
        {"available_at": delay}
        if delay is not None
        else {"pending": False, "available_at": now}
    )

    result = await queue.update_one(claim, {"$set": update})

    if result.matched_count == 0:
        await queue.update_one(
            {"_id": event_id, "available_at": lease},
            {"$set": {"available_at": delay or now}},
        )

    if delay is not None and _delivery_wakeup is not None:
        seconds = max(0, (delay - datetime.now(timezone.utc)).total_seconds())
        asyncio.get_running_loop().call_later(seconds, _delivery_wakeup.set)


async def deliver_pending(now: datetime) -> bool:
    queue = client.db.notifications
    due = {"pending": True, "available_at": {"$lte": now}}
    batch_size = 8

    rows = await (
        queue.find(due, {"_id": 1, "user_id": 1})
        .sort([("available_at", 1), ("_id", 1)])
        .limit(batch_size)
        .to_list()
    )

    by_user: dict[str, list[str]] = {}

    for row in rows:
        by_user.setdefault(row["user_id"], []).append(row["_id"])

    async def deliver_for_user(event_ids: list[str]):
        for event_id in event_ids:
            await deliver_claimed(event_id, due, now)

    await asyncio.gather(
        *(deliver_for_user(event_ids) for event_ids in by_user.values())
    )

    return len(rows) == batch_size


async def run_delivery():
    global _delivery_wakeup

    wakeup = asyncio.Event()
    _delivery_wakeup = wakeup

    try:
        while True:
            wakeup.clear()

            try:
                if await deliver_pending(datetime.now(timezone.utc)):
                    continue
            except Exception:
                logger.exception("notification delivery failed")

            try:
                await asyncio.wait_for(wakeup.wait(), timeout=1)
            except TimeoutError:
                pass
    finally:
        _delivery_wakeup = None


def notification_html(event: dict, url: str, lang: str = DEFAULT) -> str:
    # TODO: мб юзать готовую функцию aiogram

    title = tr(lang, event["key"]) if "key" in event else event["text"]

    if "label_key" in event:
        label = tr(lang, event["label_key"])
    else:
        label = event.get("label")

    if (
        "key" not in event
        and label is None
        and title.startswith("<b>")
        and title.endswith("</b>")
    ):
        title = title.removeprefix("<b>").removesuffix("</b>")
        prefix, marker, suffix = title.partition("<code>")

        if marker and suffix.endswith("</code>"):
            title = prefix.rstrip().removeprefix("<b>").removesuffix("</b>")
            label = suffix.removesuffix("</code>")

    body = f"<b>{escape(title)}</b>"

    if label:
        separator = " " if event["kind"] == "chat" else "\n"
        body += f"{separator}<code>{escape(label)}</code>"

    if "details_key" in event:
        details = tr(lang, event["details_key"], name=event["details_name"])
    else:
        details = event.get("details")

    if details:
        body += f"\n{escape(details)}"

    return f"{body}\n{escape(url)}"


async def deliver_event(event: dict, now: datetime) -> datetime | None:
    if event["deadline"] <= now:
        return None

    kind = event["kind"]
    group = None

    if kind == "deletion":
        user = await users.get_user(event["user_id"])
    else:
        user, group = await asyncio.gather(
            users.get_user(event["user_id"]),
            groups.get_member(event["group_id"], event["user_id"]),
        )

    if not user or not user.get("chat_id"):
        return None

    if kind != "deletion":
        if group is None or group["status"] == "deleting":
            return None

        if kind == "reminder" and (
            group["status"] != "drawn" or group.get("gifting_started")
        ):
            return None

    if kind == "chat" and not await messages.has_unread(
        event["group_id"], event["pair_id"], event["sender_role"]
    ):
        return None

    if event["deadline"] <= datetime.now(timezone.utc):
        return None

    url = Config.WEB_APP_URL.rstrip("/") + event["path"]

    try:
        lang = normalize(user.get("lang")) or DEFAULT
        sent = await notify(user["chat_id"], notification_html(event, url, lang))
    except TelegramRetryAfter as exc:
        return datetime.now(timezone.utc) + timedelta(seconds=exc.retry_after)

    return None if sent else datetime.now(timezone.utc) + timedelta(seconds=5)
