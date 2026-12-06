from base64 import b64encode
from io import BytesIO

from PIL import Image, ImageOps

from app.db import client, groups, users
from app.db.types import UserDocument

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UPLOAD_PIXELS = 25_000_000


async def delete_account(user: UserDocument) -> None:
    user_id = user["_id"]
    await client.db.users.update_one({"_id": user_id}, {"$set": {"deleting": True}})
    await groups.remove_account_from_groups(user_id)
    await client.db.wishlists.delete_many({"user_id": user_id})
    await client.db.notifications.delete_many({"user_id": user_id})

    if telegram_id := user.get("telegram_id"):
        await client.db.telegram_logins.delete_many({"telegram_id": int(telegram_id)})

    await users.delete_user(user_id)


def prepare_avatar(data: bytes) -> str:
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
            if image.width * image.height > MAX_UPLOAD_PIXELS:
                raise ValueError("Image exceeds the pixel limit")

            ImageOps.exif_transpose(image, in_place=True)
            image.thumbnail((256, 256), Image.Resampling.LANCZOS)
            mode = "RGBA" if image.has_transparency_data else "RGB"
            with image.convert(mode) as avatar, BytesIO() as output:
                avatar.save(output, format="WEBP", quality=85)
                encoded = b64encode(output.getvalue()).decode("ascii")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(
            "Выбери исправное фото PNG или JPEG до 25 мегапикселей."
        ) from exc

    return f"data:image/webp;base64,{encoded}"
