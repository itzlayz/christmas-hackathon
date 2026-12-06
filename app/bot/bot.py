import logging
from hmac import digest

from aiogram import Dispatcher, F
from aiogram.enums import ParseMode

from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp
from aiogram.types import CallbackQuery, Message, WebAppInfo

from app.config import Config
from app.db import users
from app.db.groups import get_group_by_invite
from app.notifications import get_bot
from app.services.auth import telegram_display_name

logger = logging.getLogger(__name__)

dispatcher = Dispatcher()
dispatcher.message.filter(F.chat.type == "private")

WEBHOOK_PATH = "/telegram/webhook"

LOGIN_PREFIX = "login_"
INVITE_PREFIX = "invite_"


def webhook_secret() -> str:
    return digest(
        Config.BOT_TOKEN.encode(), b"secret-santa:telegram-webhook", "sha256"
    ).hex()


def app_keyboard() -> InlineKeyboardMarkup | None:
    url = Config.mini_app_url()

    if url is None:
        return None

    button = InlineKeyboardButton(
        text="Открыть Тайного Санту", web_app=WebAppInfo(url=url)
    )

    return InlineKeyboardMarkup(inline_keyboard=[[button]])


@dispatcher.message(Command("app"))
async def open_app(message: Message):
    keyboard = app_keyboard()

    if keyboard is None:
        return

    await message.answer("Тайный Санта", reply_markup=keyboard)


@dispatcher.message(Command("login"))
async def explain_login(message: Message):
    await message.answer(
        "<b>Чтобы войти на сайте, нажми «Войти через Telegram» на странице входа.</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=app_keyboard(),
    )


@dispatcher.message(CommandStart())
async def start(message: Message, command: CommandObject):
    if command.args == "login":
        await explain_login(message)
        return

    if command.args and command.args.startswith(LOGIN_PREFIX):
        token = command.args.removeprefix(LOGIN_PREFIX)
        login = await users.get_telegram_login(token)

        if login is None or "telegram_id" in login:
            await message.answer(
                "<b>Открой новую ссылку со страницы входа.</b>",
                parse_mode=ParseMode.HTML,
            )
            return

        button = InlineKeyboardButton(
            text="Подтвердить вход", callback_data=command.args
        )

        await message.answer(
            "<b>Подтверди вход в Тайного Санту, если ты сам открыл страницу входа.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
        )
        return

    if command.args and command.args.startswith(INVITE_PREFIX):
        group = await get_group_by_invite(command.args.removeprefix(INVITE_PREFIX))

        if group is None:
            await message.answer("Ссылка-приглашение недействительна.")
            return

        link = f"{Config.WEB_APP_URL.rstrip('/')}/invite/{group['invite_token']}"
        text = "Вступить в группу"

        button = (
            InlineKeyboardButton(text=text, web_app=WebAppInfo(url=link))
            if Config.mini_app_url()
            else InlineKeyboardButton(text=text, url=link)
        )

        await message.answer(
            f"Тебя пригласили в группу «{group['name']}».",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
        )
        return

    if not command.args:
        if app_keyboard() is not None:
            await open_app(message)
            return

        await message.answer(
            "👋 <b>Для подключения уведомлений открой профиль в Тайном Санте "
            "и нажми <i>Подключить Telegram</i>.</b>",
            parse_mode=ParseMode.HTML,
        )
        return

    if await users.bind_telegram(command.args, message.chat.id):
        await message.answer(
            "✅ <b>Telegram подключён. Чтобы <i>отключить</i> уведомления, отправь <code>/stop</code>.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=app_keyboard(),
        )
    else:
        await message.answer(
            "❌ <b>Ссылка истекла или уже использована. Создай новую в профиле.</b>",
            parse_mode=ParseMode.HTML,
        )


@dispatcher.callback_query(
    F.data.startswith(LOGIN_PREFIX), F.message.chat.type == "private"
)
async def confirm_login(query: CallbackQuery):
    user = query.from_user

    confirmed = await users.confirm_telegram_login(
        query.data.removeprefix(LOGIN_PREFIX),
        user.id,
        telegram_display_name(user.first_name, user.last_name),
    )

    if confirmed:
        await query.answer("Вход подтверждён. Вернись в браузер.", show_alert=True)
    else:
        await query.answer("Ссылка уже использована или истекла.", show_alert=True)


@dispatcher.message(Command("stop"))
async def stop(message: Message):
    await users.unbind_telegram(message.chat.id, opt_out=True)
    await message.answer("Уведомления отключены.")


async def start_bot():
    bot = get_bot()
    url = Config.mini_app_url()

    if url is None:
        await dispatcher.start_polling(
            bot, handle_signals=False, close_bot_session=False
        )
        return

    await bot.set_webhook(
        f"{url}{WEBHOOK_PATH}",
        secret_token=webhook_secret(),
        allowed_updates=dispatcher.resolve_used_update_types(),
        request_timeout=5,
    )

    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="Тайный Санта", web_app=WebAppInfo(url=url)
            ),
            request_timeout=5,
        )
    except TelegramAPIError as exc:
        logger.warning("меню тг ошибка: %s", exc.message)
