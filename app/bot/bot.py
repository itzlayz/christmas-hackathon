import logging
from hmac import digest

from aiogram import Dispatcher, F
from aiogram.enums import ParseMode

from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp
from aiogram.types import CallbackQuery, Message, WebAppInfo

from app.config import Config
from app.i18n import DEFAULT, normalize, tr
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


async def bot_lang(user) -> str:
    """язык ответа бота: сохранённый на сайте -> язык клиента Telegram -> ru"""

    if user is None:
        return DEFAULT

    return (
        normalize(await users.get_lang_by_telegram(user.id))
        or normalize(user.language_code)
        or DEFAULT
    )


def webhook_secret() -> str:
    return digest(
        Config.BOT_TOKEN.encode(), b"secret-santa:telegram-webhook", "sha256"
    ).hex()


def app_keyboard(lang: str = DEFAULT) -> InlineKeyboardMarkup | None:
    url = Config.mini_app_url()

    if url is None:
        return None

    button = InlineKeyboardButton(
        text=tr(lang, "bot.open_app"), web_app=WebAppInfo(url=url)
    )

    return InlineKeyboardMarkup(inline_keyboard=[[button]])


@dispatcher.message(Command("app"))
async def open_app(message: Message):
    lang = await bot_lang(message.from_user)
    keyboard = app_keyboard(lang)

    if keyboard is None:
        return

    await message.answer(tr(lang, "bot.app_title"), reply_markup=keyboard)


@dispatcher.message(Command("login"))
async def explain_login(message: Message):
    lang = await bot_lang(message.from_user)

    await message.answer(
        tr(lang, "bot.login_explain"),
        parse_mode=ParseMode.HTML,
        reply_markup=app_keyboard(lang),
    )


@dispatcher.message(CommandStart())
async def start(message: Message, command: CommandObject):
    lang = await bot_lang(message.from_user)

    if command.args == "login":
        await explain_login(message)
        return

    if command.args and command.args.startswith(LOGIN_PREFIX):
        token = command.args.removeprefix(LOGIN_PREFIX)
        login = await users.get_telegram_login(token)

        if login is None or "telegram_id" in login:
            await message.answer(
                tr(lang, "bot.login_new_link"),
                parse_mode=ParseMode.HTML,
            )
            return

        lang = normalize(login.get("lang")) or lang

        button = InlineKeyboardButton(
            text=tr(lang, "bot.login_confirm_btn"), callback_data=command.args
        )

        await message.answer(
            tr(lang, "bot.login_confirm_text"),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
        )
        return

    if command.args and command.args.startswith(INVITE_PREFIX):
        group = await get_group_by_invite(command.args.removeprefix(INVITE_PREFIX))

        if group is None:
            await message.answer(tr(lang, "bot.invite_invalid"))
            return

        link = f"{Config.WEB_APP_URL.rstrip('/')}/invite/{group['invite_token']}"
        text = tr(lang, "bot.invite_join_btn")

        button = (
            InlineKeyboardButton(text=text, web_app=WebAppInfo(url=link))
            if Config.mini_app_url()
            else InlineKeyboardButton(text=text, url=link)
        )

        await message.answer(
            tr(lang, "bot.invite_text", name=group["name"]),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]),
        )
        return

    if not command.args:
        if app_keyboard(lang) is not None:
            await open_app(message)
            return

        await message.answer(
            tr(lang, "bot.connect_hint"),
            parse_mode=ParseMode.HTML,
        )
        return

    if await users.bind_telegram(command.args, message.chat.id):
        lang = await bot_lang(message.from_user)

        await message.answer(
            tr(lang, "bot.connected"),
            parse_mode=ParseMode.HTML,
            reply_markup=app_keyboard(lang),
        )
    else:
        await message.answer(
            tr(lang, "bot.link_expired"),
            parse_mode=ParseMode.HTML,
        )


@dispatcher.callback_query(
    F.data.startswith(LOGIN_PREFIX), F.message.chat.type == "private"
)
async def confirm_login(query: CallbackQuery):
    user = query.from_user
    lang = await bot_lang(user)
    login = await users.get_telegram_login(query.data.removeprefix(LOGIN_PREFIX))

    if login is not None:
        lang = normalize(login.get("lang")) or lang

    confirmed = await users.confirm_telegram_login(
        query.data.removeprefix(LOGIN_PREFIX),
        user.id,
        telegram_display_name(user.first_name, user.last_name),
    )

    if confirmed:
        await query.answer(tr(lang, "bot.login_confirmed"), show_alert=True)
    else:
        await query.answer(tr(lang, "bot.login_used"), show_alert=True)


@dispatcher.message(Command("stop"))
async def stop(message: Message):
    lang = await bot_lang(message.from_user)
    await users.unbind_telegram(message.chat.id, opt_out=True)
    await message.answer(tr(lang, "bot.stopped"))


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
                text=tr(DEFAULT, "bot.app_title"), web_app=WebAppInfo(url=url)
            ),
            request_timeout=5,
        )
    except TelegramAPIError as exc:
        logger.warning("меню тг ошибка: %s", exc.message)
