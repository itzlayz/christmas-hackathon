import asyncio
import logging

from datetime import datetime, timedelta, timezone

from app.config import Config
from app.db import client, groups

from app.services.draw import run_draw
from app.services.groups import gifting_is_open

from app.services.notify import notify_group
from app.services.schedule_time import format_schedule_time, scheduled_time

logger = logging.getLogger(__name__)
SCHEDULE_INTERVAL = 1

_schedule_wakeup: asyncio.Event | None = None
STATUS_MESSAGES = {
    "draw_notice_pending": (
        "draw",
        {True: "Жеребьёвка прошла. Узнай получателя в своей группе."},
    ),
    "gift_notice_pending": (
        "gifting",
        {
            "scheduled": "Вручение подарков началось!",
            "manual": "Организатор открыл вручение подарков.",
        },
    ),
}


def wake_schedule() -> None:
    if _schedule_wakeup is not None:
        _schedule_wakeup.set()


async def queue_gift_reminders(now: datetime) -> None:
    for reminder, start, end, text in (
        (
            "gift-hour",
            now,
            now + timedelta(hours=1),
            "До вручения подарков остался час.",
        ),
        (
            "gift-day",
            now + timedelta(hours=1),
            now + timedelta(days=1),
            "Вручение подарков уже завтра.",
        ),
    ):
        query = {
            "status": "drawn",
            "gifting_started": {"$ne": True},
            "gift_date": {
                "$gt": format_schedule_time(start),
                "$lte": format_schedule_time(end),
            },
            "reminders": {"$ne": reminder},
        }

        async for group in client.db.groups.find(query, groups.public):
            try:
                gift_at = scheduled_time(group["gift_date"])
            except ValueError:
                continue

            if start < gift_at <= end:
                deadline = (
                    gift_at if reminder == "gift-hour" else gift_at - timedelta(hours=1)
                )

                await notify_group(group, text, kind="reminder", expires_at=deadline)
                await groups.mark_reminded(group["_id"], "drawn", reminder)


async def queue_notif(group: dict, field: str, variant: bool | str) -> None:
    if not Config.BOT_USERNAME:
        return

    kind, messages = STATUS_MESSAGES[field]

    await notify_group(group, messages[variant], kind=kind)
    await client.db.groups.update_one(
        {"_id": group["_id"], field: variant}, {"$unset": {field: ""}}
    )


async def queue_trans_notif() -> None:
    query = {
        "$or": [
            {field: {"$in": list(messages)}}
            for field, (_, messages) in STATUS_MESSAGES.items()
        ],
        "status": {"$in": ["drawn", "revealed"]},
    }

    notification_fields = {
        **groups.public,
        **dict.fromkeys(STATUS_MESSAGES, 1),
    }

    async for group in client.db.groups.find(query, notification_fields):
        for field, (_, messages) in STATUS_MESSAGES.items():
            variant = group.get(field)

            if variant in messages:
                await queue_notif(group, field, variant)


async def start_gifting(group: dict, now: datetime) -> None:
    if gifting_is_open(group, now) and await groups.start_gifting(
        group["_id"], group["owner_id"], scheduled=True
    ):
        if group.get("draw_notice_pending"):
            await queue_notif(group, "draw_notice_pending", True)

        await queue_notif(group, "gift_notice_pending", "scheduled")


async def process_schedule(now: datetime) -> None:
    cutoff = format_schedule_time(now)

    due_draws, due_gifts = await asyncio.gather(
        groups.due_groups(
            "open",
            "draw_date",
            cutoff,
            **{"members.2": {"$exists": True}, "draw_blocked": {"$ne": True}},
        ),
        groups.due_groups("drawn", "gift_date", cutoff, gifting_started={"$ne": True}),
    )

    for group in due_gifts:
        await start_gifting(group, now)

    for group in due_draws:
        try:
            if scheduled_time(group["draw_date"]) > now:
                continue

            await run_draw(group)
        except ValueError:
            await groups.block_scheduled_draw(group)
            continue

        await queue_notif(group, "draw_notice_pending", True)
        await start_gifting(group, now)

    if Config.BOT_USERNAME:
        await queue_trans_notif()
        await queue_gift_reminders(now)


async def run_schedule() -> None:
    global _schedule_wakeup

    wakeup = asyncio.Event()
    _schedule_wakeup = wakeup

    try:
        while True:
            wakeup.clear()

            try:
                await process_schedule(datetime.now(timezone.utc))
            except Exception:
                logger.exception("exchange scheduling failed")

            try:
                delay = (
                    SCHEDULE_INTERVAL
                    - datetime.now(timezone.utc).timestamp() % SCHEDULE_INTERVAL
                )

                await asyncio.wait_for(wakeup.wait(), timeout=delay)
            except TimeoutError:
                pass
    finally:
        _schedule_wakeup = None
