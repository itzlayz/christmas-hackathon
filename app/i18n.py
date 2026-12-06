import json

from contextvars import ContextVar
from pathlib import Path

LANGS = ("ru", "kk", "en")
DEFAULT = "ru"

LANG_NAMES = {"ru": "RU", "kk": "ҚАЗ", "en": "EN"}

current_lang: ContextVar[str] = ContextVar("current_lang", default=DEFAULT)

_LOCALES = Path(__file__).parent / "locales"

_data: dict[str, dict[str, str]] = {
    lang: json.loads((_LOCALES / f"{lang}.json").read_text("utf-8")) for lang in LANGS
}


def normalize(code: str | None) -> str | None:
    """'kk-KZ' -> 'kk'; неподдерживаемый язык -> None"""

    if not code:
        return None

    code = code.strip().lower().replace("_", "-").split("-", 1)[0]

    return code if code in LANGS else None


def from_accept_language(header: str | None) -> str | None:
    if not header:
        return None

    candidates: list[tuple[float, int, str]] = []

    for position, part in enumerate(header.split(",")):
        tag, _, params = part.partition(";")
        quality = 1.0

        if params.strip().startswith("q="):
            try:
                quality = float(params.strip()[2:])
            except ValueError:
                quality = 0.0

        lang = normalize(tag)

        if lang and quality > 0:
            candidates.append((-quality, position, lang))

    return min(candidates)[2] if candidates else None


def tr(lang: str | None, key: str, **params) -> str:
    """перевод на язык"""

    text = _data.get(lang or DEFAULT, {}).get(key)

    if text is None:
        text = _data[DEFAULT].get(key, key)

    return text.format(**params) if params else text


def translate(key: str, **params) -> str:
    """перевод на язык текущего запроса"""

    return tr(current_lang.get(), key, **params)


def js_strings(lang: str | None = None) -> dict[str, str]:
    """ключи js.*"""

    lang = lang or current_lang.get()
    merged = {**_data[DEFAULT], **_data.get(lang, {})}

    return {key: value for key, value in merged.items() if key.startswith("js.")}


class LocalizedError(ValueError):
    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params

    def __str__(self) -> str:
        return translate(self.key, **self.params)


class LanguageMiddleware:
    """session['lang'] -> Accept-Language -> ru"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        session = scope.get("session") or {}
        accept = dict(scope["headers"]).get(b"accept-language", b"").decode("latin-1")

        lang = normalize(session.get("lang")) or from_accept_language(accept) or DEFAULT

        scope.setdefault("state", {})["lang"] = lang
        token = current_lang.set(lang)

        try:
            await self.app(scope, receive, send)
        finally:
            current_lang.reset(token)
