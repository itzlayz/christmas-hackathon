from datetime import datetime
from typing import Literal, NotRequired, TypedDict


class UserProfile(TypedDict):
    _id: str
    name: str


class UserDocument(UserProfile):
    email: str
    password_hash: str | None

    avatar: str | None
    chat_id: str | None
    lang: NotRequired[str]
    telegram_id: NotRequired[str]
    telegram_notifications_disabled: NotRequired[bool]

    tg_token: NotRequired[str]
    tg_token_expires: NotRequired[datetime]


class Exclusion(TypedDict):
    """тип исключения в жеребьевке, a не дарит b и наоборот"""

    a: str
    b: str

    id: NotRequired[str]


class GroupDocument(TypedDict):
    _id: str
    name: str
    owner_id: str | None
    code: str
    invite_token: NotRequired[str]
    budget: int
    draw_date: str
    gift_date: str
    created_at: NotRequired[datetime]
    gifting_started: NotRequired[bool]
    status: Literal["open", "drawn", "revealed", "deleting", "archived"]
    members: list[str]
    exclusions: list[Exclusion]


class ReceivedPair(TypedDict):
    id: str
    received: bool


class GiftPair(ReceivedPair):
    giver_id: str
    receiver_id: str
    bought: bool
    cancelled: NotRequired[bool]
    withdrawn: NotRequired[bool]
    from_withdrawal: NotRequired[bool]


class GiftProgress(TypedDict):
    total: int
    bought: int
    received: int


class WishlistItem(TypedDict):
    title: str
    url: NotRequired[str]


class WishlistDocument(TypedDict):
    _id: str
    group_id: str
    user_id: str
    items: list[WishlistItem]
    avoid: str


class ChatMessage(TypedDict):
    _id: NotRequired[str]
    role: Literal["santa", "recipient"]
    text: str
    time: datetime
