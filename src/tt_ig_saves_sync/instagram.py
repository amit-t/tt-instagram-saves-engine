from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Any, Iterable
from urllib.parse import urljoin

import requests

from .config import Settings

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstagramCollection:
    id: str
    name: str


@dataclass(frozen=True)
class InstagramMedia:
    media_id: str
    collection: str | None
    author: str
    caption: str
    shortcode: str | None
    url: str | None
    content_type: str
    saved_at: str
    raw: dict[str, Any]

    @property
    def title(self) -> str:
        author = self.author or "Instagram"
        caption = " ".join(self.caption.split())
        if caption:
            return f"{author}: {caption[:90]}"
        return f"{author}: {self.media_id}"


class InstagramClient:
    def __init__(self, settings: Settings, timeout: int = 30) -> None:
        self.settings = settings
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "accept": "*/*",
                "cookie": settings.ig_cookie_header,
                "referer": f"{settings.ig_base_url}/",
                "user-agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                "x-asbd-id": "129477",
                "x-ig-app-id": settings.ig_app_id,
                "x-requested-with": "XMLHttpRequest",
            }
        )
        if settings.ig_csrftoken:
            self.session.headers["x-csrftoken"] = settings.ig_csrftoken

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return urljoin(f"{self.settings.ig_base_url}/", path.lstrip("/"))

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = self._url(path)
        response = self.session.get(url, params=params or {}, timeout=self.timeout)
        content_type = response.headers.get("content-type", "")
        if response.status_code in {401, 403}:
            raise RuntimeError(
                f"Instagram rejected the browser session ({response.status_code}). "
                "Refresh IG_COOKIE_HEADER from a logged-in browser session."
            )
        response.raise_for_status()
        if "json" not in content_type and not response.text.lstrip().startswith("{"):
            raise RuntimeError(
                "Instagram returned non-JSON content. The session may be logged out "
                "or the private endpoint path may have changed."
            )
        data = response.json()
        if data.get("status") == "fail":
            message = data.get("message") or data.get("error_type") or "unknown Instagram API failure"
            raise RuntimeError(f"Instagram API failure: {message}")
        return data

    def list_collections(self) -> list[InstagramCollection]:
        data = self._get_json(self.settings.ig_collections_path)
        raw_items = (
            data.get("items")
            or data.get("collections")
            or data.get("data", {}).get("collections")
            or data.get("saved_collections")
            or []
        )

        collections: list[InstagramCollection] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            collection_id = (
                item.get("collection_id")
                or item.get("id")
                or item.get("pk")
                or item.get("collection", {}).get("id")
            )
            name = (
                item.get("collection_name")
                or item.get("name")
                or item.get("title")
                or item.get("collection", {}).get("name")
            )
            if collection_id and name:
                collections.append(InstagramCollection(id=str(collection_id), name=str(name)))
        return collections

    def selected_collections(self) -> list[InstagramCollection]:
        requested = self.settings.ig_collections
        all_collections = self.list_collections()
        if not requested:
            return all_collections

        by_id = {collection.id: collection for collection in all_collections}
        by_name: dict[str, list[InstagramCollection]] = {}
        for collection in all_collections:
            by_name.setdefault(collection.name.casefold(), []).append(collection)

        selected: list[InstagramCollection] = []
        missing: list[str] = []
        ambiguous: list[str] = []
        for name_or_id in requested:
            if name_or_id in by_id:
                selected.append(by_id[name_or_id])
                continue
            matches = by_name.get(name_or_id.casefold(), [])
            if not matches:
                missing.append(name_or_id)
            elif len(matches) > 1:
                ids = ", ".join(collection.id for collection in matches)
                ambiguous.append(f"{name_or_id} ({ids})")
            else:
                selected.append(matches[0])

        if missing or ambiguous:
            known = ", ".join(f"{collection.name} [{collection.id}]" for collection in all_collections)
            problems = []
            if missing:
                problems.append(f"missing: {', '.join(missing)}")
            if ambiguous:
                problems.append(f"ambiguous: {', '.join(ambiguous)}")
            raise RuntimeError(
                f"Could not resolve Instagram collection(s): {'; '.join(problems)}. "
                f"Collections returned by Instagram: {known or 'none returned'}"
            )
        return selected

    def iter_saved_media(self) -> Iterable[InstagramMedia]:
        if self.settings.ig_collections:
            for collection in self.selected_collections():
                yield from self.iter_collection_media(collection)
            return

        yield from self.iter_feed(self.settings.ig_saved_feed_path, collection_name=None)

    def iter_collection_media(self, collection: InstagramCollection) -> Iterable[InstagramMedia]:
        path = self.settings.ig_collection_feed_path_template.format(collection_id=collection.id)
        yield from self.iter_feed(path, collection_name=collection.name)

    def iter_feed(self, path: str, collection_name: str | None) -> Iterable[InstagramMedia]:
        max_id: str | None = None
        while True:
            params = {"max_id": max_id} if max_id else None
            data = self._get_json(path, params=params)
            items = data.get("items") or data.get("media_items") or data.get("data", {}).get("items") or []
            LOGGER.info("Fetched %s item(s) from Instagram collection=%s", len(items), collection_name or "all")
            for item in items:
                media = normalize_media(item, collection_name=collection_name)
                if media:
                    yield media

            next_max_id = data.get("next_max_id") or data.get("next_cursor")
            more_available = bool(data.get("more_available") or data.get("has_more") or next_max_id)
            if not more_available or not next_max_id:
                break
            max_id = str(next_max_id)


def normalize_media(item: dict[str, Any], collection_name: str | None) -> InstagramMedia | None:
    media = item.get("media") if isinstance(item.get("media"), dict) else item
    if not isinstance(media, dict):
        return None

    media_id = media.get("id") or media.get("pk") or media.get("media_id") or item.get("media_id")
    if not media_id:
        return None

    shortcode = media.get("code") or media.get("shortcode")
    author = extract_author(media)
    caption = extract_caption(media)
    content_type = extract_content_type(media)
    url = extract_url(media, shortcode=shortcode, content_type=content_type)
    saved_at = extract_saved_at(item, media)

    return InstagramMedia(
        media_id=str(media_id),
        collection=collection_name,
        author=author,
        caption=caption,
        shortcode=str(shortcode) if shortcode else None,
        url=url,
        content_type=content_type,
        saved_at=saved_at,
        raw=media,
    )


def extract_author(media: dict[str, Any]) -> str:
    user = media.get("user") if isinstance(media.get("user"), dict) else {}
    return str(user.get("username") or media.get("owner", {}).get("username") or "")


def extract_caption(media: dict[str, Any]) -> str:
    caption = media.get("caption")
    if isinstance(caption, dict):
        return str(caption.get("text") or "")
    if isinstance(caption, str):
        return caption

    edge_caption = media.get("edge_media_to_caption", {})
    edges = edge_caption.get("edges") if isinstance(edge_caption, dict) else None
    if edges:
        first = edges[0].get("node", {})
        return str(first.get("text") or "")
    return ""


def extract_content_type(media: dict[str, Any]) -> str:
    media_type = media.get("media_type")
    product_type = str(media.get("product_type") or "").lower()

    if media_type == 8 or media.get("carousel_media"):
        return "Carousel"
    if product_type == "igtv":
        return "IGTV"
    if product_type == "clips" or media.get("clips_metadata"):
        return "Reel"
    if media_type == 2:
        return "Reel"
    return "Post"


def extract_url(media: dict[str, Any], shortcode: str | None, content_type: str) -> str | None:
    permalink = media.get("permalink")
    if isinstance(permalink, str) and permalink.startswith("http"):
        return permalink
    if not shortcode:
        return None
    if content_type == "Reel":
        return f"https://www.instagram.com/reel/{shortcode}/"
    if content_type == "IGTV":
        return f"https://www.instagram.com/tv/{shortcode}/"
    return f"https://www.instagram.com/p/{shortcode}/"


def extract_saved_at(item: dict[str, Any], media: dict[str, Any]) -> str:
    for source in (item, media):
        for key in ("saved_at", "saved_time", "saved_at_timestamp", "taken_at"):
            value = source.get(key)
            parsed = timestamp_to_iso(value)
            if parsed:
                return parsed
    return datetime.now(timezone.utc).isoformat()


def timestamp_to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    if isinstance(value, str):
        if value.isdigit():
            return datetime.fromtimestamp(int(value), tz=timezone.utc).isoformat()
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
        except ValueError:
            return None
    return None
