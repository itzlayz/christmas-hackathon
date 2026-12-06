from app.db import wishlists

WISHLIST_LIMITS = {"title": 160, "url": 2048, "avoid": 1000}


def wishlist_draft(titles: list[str], urls: list[str], avoid: str) -> dict:
    return {
        "items": [
            {"title": title, "url": urls[index] if index < len(urls) else ""}
            for index, title in enumerate(titles)
        ],
        "avoid": avoid,
    }


def _check_length(value: str, field: str, label: str) -> None:
    limit = WISHLIST_LIMITS[field]

    if len(value.encode("utf-16-le", errors="surrogatepass")) // 2 > limit:
        raise ValueError(f"{label}: максимум {limit} символов.")


async def get_wishlist(group_id: str, user_id: str) -> dict:
    wishlist = await wishlists.get_wishlist(group_id, user_id)

    return wishlist or {"items": [], "avoid": ""}


async def save_wishlist(
    group_id: str,
    user_id: str,
    titles: list[str],
    urls: list[str],
    avoid: str,
) -> dict | None:
    _check_length(avoid, "avoid", "Поле «Что не дарить»")
    items = []

    for row in wishlist_draft(titles, urls, avoid)["items"]:
        _check_length(row["title"], "title", "Название желания")
        title = row["title"].strip()

        if not title:
            continue

        item = {"title": title}
        _check_length(row["url"], "url", "Ссылка")
        url = row["url"].strip()

        if url:
            item["url"] = url

        items.append(item)

    return await wishlists.save_wishlist(group_id, user_id, items, avoid.strip())
