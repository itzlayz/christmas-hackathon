from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, Config

templates = Jinja2Templates(directory=BASE_DIR / "templates")

templates.env.globals["telegram_mini_app_enabled"] = (
    lambda: Config.mini_app_url() is not None
)
templates.env.globals["telegram_login_enabled"] = Config.telegram_login_enabled
