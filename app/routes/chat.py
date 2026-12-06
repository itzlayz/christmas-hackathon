from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.deps import current_user, group_member
from app.services.chat import ChatRole, Conversation, get_conversation

from app.views import templates

router = APIRouter(prefix="/groups/{group_id}/chat")


async def current_conversation(
    role: ChatRole,
    group: dict = Depends(group_member),
    user: dict = Depends(current_user),
) -> Conversation:
    if group["status"] not in ("drawn", "revealed"):
        raise HTTPException(404)

    conversation = await get_conversation(group["_id"], user["_id"], role)

    if conversation is None:
        raise HTTPException(404)

    return conversation


@router.get("/{role}")
async def chat_page(
    request: Request,
    role: ChatRole,
    user: dict = Depends(current_user),
    conversation: Conversation = Depends(current_conversation),
):
    return templates.TemplateResponse(
        request=request,
        name="chat/room.html",
        context={
            "group": {"id": conversation.group_id},
            "user": user,
            "role": role,
            "messages": await conversation.history(read=False),
        },
    )


@router.get("/{role}/messages")
async def chat_messages(
    request: Request, conversation: Conversation = Depends(current_conversation)
):
    return templates.TemplateResponse(
        request=request,
        name="partials/messages.html",
        context={
            "messages": await conversation.history(
                read=request.headers.get("X-Chat-Visible") == "1"
            )
        },
    )


@router.post("/{role}")
async def send_message(
    request: Request,
    role: ChatRole,
    text: Annotated[str, Form(min_length=1, max_length=1000)],
    conversation: Conversation = Depends(current_conversation),
):
    text = text.strip()

    if not text:
        raise HTTPException(422)

    await conversation.send(text)

    if request.headers.get("HX-Request") == "true":
        return await chat_messages(request, conversation)

    return RedirectResponse(
        request.url_for("chat_page", group_id=conversation.group_id, role=role), 303
    )
