from pymongo import ReturnDocument

from app.db import client

from app.db.groups import group_is_active
from app.db.types import WishlistDocument


async def get_wishlist(group_id, user_id) -> WishlistDocument | None:
    return await client.db.wishlists.find_one(
        {"group_id": group_id, "user_id": user_id}
    )


async def save_wishlist(group_id, user_id, items, avoid) -> WishlistDocument | None:
    query = {"group_id": group_id, "user_id": user_id}

    wishlist = await client.db.wishlists.find_one_and_update(
        query,
        {
            "$set": {"items": items, "avoid": avoid},
            "$setOnInsert": {"_id": client.new_id()},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    if not await group_is_active(group_id, member_id=user_id):
        await client.db.wishlists.delete_one(query)
        return None

    return wishlist
