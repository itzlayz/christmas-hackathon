"""состояния логина, в группе или нет, организатолр или нет"""

from fastapi import Request, Depends
from fastapi.exceptions import HTTPException

from app.db.users import get_user, touch
from app.db.groups import get_member


async def current_user(request: Request) -> dict:
    user = await get_user(request.session.get("user_id"))

    if not user:
        raise HTTPException(401)

    if request.method == "POST" or request.headers.get("HX-Request") != "true":
        await touch(user["_id"])

    return user


async def group_member(group_id: str, user: dict = Depends(current_user)) -> dict:
    member = await get_member(group_id, user["_id"])

    if not member:
        raise HTTPException(404)

    return member


async def group_owner(
    group: dict = Depends(group_member), user: dict = Depends(current_user)
) -> dict:
    if group["owner_id"] != user["_id"]:
        raise HTTPException(403)

    return group
