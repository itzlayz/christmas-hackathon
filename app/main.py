from contextlib import asynccontextmanager
from http import HTTPStatus
from importlib import import_module

from pathlib import Path
from pkgutil import iter_modules

from fastapi import APIRouter, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from app import routes
from app.bot import bot

from app.config import Config
from app.db import client
from app.i18n import LanguageMiddleware

from app.notifications import close_bot
from app.services.notify import run_delivery
from app.services.scheduler import run_schedule
from app.views import templates

import logging
import asyncio

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)


def log_bot_error(task: asyncio.Task):
    if not task.cancelled() and task.exception():
        logger.error("tg bot не запущен", exc_info=task.exception())


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = []

    try:
        await client.connect()
        tasks.append(asyncio.create_task(run_schedule()))

        if Config.BOT_TOKEN and Config.BOT_USERNAME:
            tasks.append(asyncio.create_task(bot.start_bot()))
            tasks[-1].add_done_callback(log_bot_error)
            tasks.append(asyncio.create_task(run_delivery()))

        yield
    finally:
        for task in tasks:
            task.cancel()

        await asyncio.gather(*tasks, return_exceptions=True)

        await close_bot()
        await client.close()


def include_routers(app: FastAPI):
    for module_info in iter_modules(routes.__path__):
        module = import_module(f"{routes.__name__}.{module_info.name}")
        router = getattr(module, "router", None)

        if isinstance(router, APIRouter):
            app.include_router(router)


app = FastAPI(lifespan=lifespan)
app.add_middleware(LanguageMiddleware)
app.add_middleware(SessionMiddleware, secret_key=Config.SECRET_KEY)


@app.exception_handler(404)
async def page_not_found(request: Request, exc: HTTPException):
    return templates.TemplateResponse(
        request=request, name="404.html", status_code=404, headers=exc.headers
    )


@app.exception_handler(401)
async def unauthorized(request: Request, exc: HTTPException):
    if exc.detail != HTTPStatus.UNAUTHORIZED.phrase:
        return await http_exception_handler(request, exc)

    if request.headers.get("HX-Request") == "true":
        return Response(status_code=401, headers={"HX-Redirect": "/login"})

    return RedirectResponse("/login", status_code=303)


# TODO: хендлить 500
app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).parent / "static"),
    name="static",
)

include_routers(app)
