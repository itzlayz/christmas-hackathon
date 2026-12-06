from dataclasses import dataclass
from typing import Literal

from app.db import messages, pairs
from app.services.notify import queue_chat

ChatRole = Literal["santa", "recipient"]


# элегантнеший человек
@dataclass(frozen=True)
class Conversation:
    group_id: str
    pair_id: str
    sender_role: ChatRole
    other_user_id: str

    async def history(self, *, read=True) -> list[dict]:
        rows = await messages.get_messages(
            self.group_id, self.pair_id, include_ids=read
        )

        if read:
            await messages.mark_read(
                self.group_id,
                self.pair_id,
                [row["_id"] for row in rows if row["role"] != self.sender_role],
            )

        return [
            {"text": row["text"], "mine": row["role"] == self.sender_role}
            for row in rows
        ]

    async def send(self, text: str):
        """отправляем сообщение и уведовляем"""

        if await messages.save_message(
            self.group_id, self.pair_id, self.sender_role, text
        ):
            await queue_chat(
                self.group_id, self.pair_id, self.other_user_id, self.sender_role
            )


async def get_conversation(
    group_id: str, user_id: str, role: ChatRole
) -> Conversation | None:
    if role == "santa":
        pair = await pairs.get_incoming_pair(group_id, user_id)
        sender_role = "recipient"
    else:
        pair = await pairs.get_given_pair(group_id, user_id)
        sender_role = "santa"

    if pair is None:
        return None

    other_id = pair["giver_id"] if role == "santa" else pair["receiver_id"]

    return Conversation(group_id, pair["id"], sender_role, other_id)
