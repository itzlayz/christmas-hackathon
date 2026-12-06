from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, Config
from app.i18n import LANG_NAMES, current_lang, js_strings, translate

templates = Jinja2Templates(directory=BASE_DIR / "templates")

templates.env.globals["telegram_mini_app_enabled"] = (
    lambda: Config.mini_app_url() is not None
)
templates.env.globals["telegram_login_enabled"] = Config.telegram_login_enabled

templates.env.globals["t"] = translate
templates.env.globals["current_lang"] = current_lang.get
templates.env.globals["lang_names"] = LANG_NAMES
templates.env.globals["js_strings"] = js_strings
