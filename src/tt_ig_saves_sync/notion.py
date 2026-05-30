from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Iterable

import requests

from .config import Settings
from .instagram import InstagramMedia

LOGGER = logging.getLogger(__name__)

NOTION_BASE_URL = "https://api.notion.com/v1"
MAX_RICH_TEXT = 2000


@dataclass(frozen=True)
class SaveRecord:
    page_id: str
    name: str
    collection: str
    caption: str
    spoken_content: str
    transcript_status: str
    saved: str
    media_id: str
    status: str
    author: str
    content_type: str
    url: str


class NotionClient:
    def __init__(self, settings: Settings, timeout: int = 30) -> None:
        self.settings = settings
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "authorization": f"Bearer {settings.notion_token}",
                "content-type": "application/json",
                "notion-version": settings.notion_version,
            }
        )

    def request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self.session.request(
            method,
            f"{NOTION_BASE_URL}{path}",
            timeout=self.timeout,
            **kwargs,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"Notion API error {response.status_code}: {response.text}")
        return response.json()

    def query_database(self, database_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/databases/{database_id}/query", json=payload)

    def create_page(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/pages", json=payload)

    def update_page(self, page_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("PATCH", f"/pages/{page_id}", json=payload)

    def media_exists(self, database_id: str, media_id: str) -> str | None:
        payload = {
            "page_size": 1,
            "filter": {
                "property": "Media ID",
                "rich_text": {"equals": media_id},
            },
        }
        data = self.query_database(database_id, payload)
        results = data.get("results", [])
        if not results:
            return None
        return str(results[0]["id"])

    def create_instagram_save(self, database_id: str, media: InstagramMedia) -> str:
        payload = {
            "parent": {"database_id": database_id},
            "properties": instagram_save_properties(media),
            "children": instagram_save_blocks(media),
        }
        page = self.create_page(payload)
        return str(page["id"])

    def update_save_collection(self, page_id: str, collection: str | None) -> None:
        if not collection:
            return
        self.update_page(
            page_id,
            {"properties": {"Collection": {"select": {"name": collection}}}},
        )

    def fetch_unprocessed_saves(self, database_id: str, limit: int) -> list[SaveRecord]:
        records: list[SaveRecord] = []
        start_cursor: str | None = None

        while len(records) < limit:
            payload: dict[str, Any] = {
                "page_size": min(100, limit - len(records)),
                "filter": {"property": "Status", "select": {"equals": "New"}},
                "sorts": [{"property": "Saved", "direction": "descending"}],
            }
            if start_cursor:
                payload["start_cursor"] = start_cursor

            data = self.query_database(database_id, payload)
            for page in data.get("results", []):
                records.append(save_record_from_page(page))
                if len(records) >= limit:
                    break

            if not data.get("has_more") or len(records) >= limit:
                break
            start_cursor = data.get("next_cursor")

        return records

    def create_content_idea(self, database_id: str, idea: dict[str, Any]) -> str:
        payload = {
            "parent": {"database_id": database_id},
            "properties": content_idea_properties(idea),
            "children": content_idea_blocks(idea),
        }
        page = self.create_page(payload)
        return str(page["id"])

    def mark_save_reviewed(self, page_id: str) -> None:
        self.mark_save_status(page_id, "Reviewed")

    def mark_save_dropped(self, page_id: str) -> None:
        self.mark_save_status(page_id, "Dropped")

    def mark_save_status(self, page_id: str, status: str) -> None:
        self.update_page(page_id, {"properties": {"Status": {"select": {"name": status}}}})


def instagram_save_properties(media: InstagramMedia) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "Name": {"title": rich_text(media.title, limit=MAX_RICH_TEXT)},
        "Caption": {"rich_text": rich_text(media.caption, limit=MAX_RICH_TEXT)},
        "Saved": {"date": {"start": media.saved_at}},
        "Media ID": {"rich_text": rich_text(media.media_id)},
        "Status": {"select": {"name": "New"}},
        "Author": {"rich_text": rich_text(media.author)},
        "Type": {"select": {"name": media.content_type}},
    }
    if media.collection:
        properties["Collection"] = {"select": {"name": media.collection}}
    if media.url:
        properties["URL"] = {"url": media.url}
    return properties


def instagram_save_blocks(media: InstagramMedia) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    if media.url:
        blocks.append(paragraph(f"Source: {media.url}"))
    if media.caption:
        blocks.append(heading("Caption"))
        blocks.extend(paragraphs(media.caption))
    return blocks


def content_idea_properties(idea: dict[str, Any]) -> dict[str, Any]:
    hooks = idea.get("hook_options") or idea.get("hooks") or []
    if isinstance(hooks, list):
        hook_text = "\n".join(str(hook) for hook in hooks)
    else:
        hook_text = str(hooks)

    properties: dict[str, Any] = {
        "Name": {"title": rich_text(str(idea.get("name") or "Untitled content idea"))},
        "Hook Options": {"rich_text": rich_text(hook_text, limit=MAX_RICH_TEXT)},
        "Angle": {"rich_text": rich_text(str(idea.get("angle") or ""), limit=MAX_RICH_TEXT)},
        "Status": {"select": {"name": str(idea.get("status") or "Not started")}},
    }

    for key, prop in (("pillar", "Pillar"), ("priority", "Priority"), ("format", "Format")):
        value = idea.get(key)
        if value:
            properties[prop] = {"select": {"name": str(value)}}

    week_of = idea.get("week_of")
    if week_of:
        properties["Week Of"] = {"date": {"start": str(week_of)}}

    platforms = idea.get("platforms") or idea.get("platform") or []
    if isinstance(platforms, str):
        platforms = [platforms]
    if platforms:
        properties["Platform"] = {"multi_select": [{"name": str(platform)} for platform in platforms]}

    return properties


def content_idea_blocks(idea: dict[str, Any]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    source_url = idea.get("source_url")
    source_page_id = idea.get("source_page_id")
    if source_url:
        blocks.append(paragraph(f"Source save: {source_url}"))
    elif source_page_id:
        blocks.append(paragraph(f"Source save page: {source_page_id}"))

    source_extract = idea.get("source_extract") or {}
    if source_extract:
        blocks.append(heading("Source Extract"))
        for label, key in (
            ("Friction", "friction"),
            ("Seed line", "seed_line"),
            ("Voice", "voice"),
            ("Notable quote", "notable_quote"),
            ("Raw source", "raw_source"),
        ):
            value = source_extract.get(key)
            if value:
                blocks.append(paragraph(f"{label}: {value}"))

    outline = idea.get("outline") or {}
    if outline:
        blocks.append(heading("Outline"))
        hook = outline.get("hook")
        if hook:
            blocks.append(paragraph(f"Hook: {hook}"))
        key_points = outline.get("key_points") or outline.get("points") or []
        if key_points:
            blocks.append(paragraph("Key Points:"))
            blocks.extend(bullets(str(point) for point in key_points))
        cta = outline.get("cta")
        if cta:
            blocks.append(paragraph(f"CTA: {cta}"))

    breakdowns = idea.get("platform_breakdowns") or {}
    if breakdowns:
        blocks.append(heading("Platform Breakdowns"))
        for platform in ("Instagram", "TikTok", "YouTube"):
            value = breakdowns.get(platform) or breakdowns.get(platform.lower())
            if value:
                blocks.append(paragraph(f"{platform}: {value}"))

    notes = idea.get("notes")
    if notes:
        blocks.append(heading("Notes"))
        blocks.extend(paragraphs(str(notes)))

    return blocks


def save_record_from_page(page: dict[str, Any]) -> SaveRecord:
    props = page.get("properties", {})
    return SaveRecord(
        page_id=str(page["id"]),
        name=plain_title(props.get("Name")),
        collection=plain_select(props.get("Collection")),
        caption=plain_rich_text(props.get("Caption")),
        spoken_content=plain_rich_text(props.get("Spoken Content")),
        transcript_status=plain_select(props.get("Transcript Status")),
        saved=plain_date(props.get("Saved")),
        media_id=plain_rich_text(props.get("Media ID")),
        status=plain_select(props.get("Status")),
        author=plain_rich_text(props.get("Author")),
        content_type=plain_select(props.get("Type")),
        url=plain_url(props.get("URL")),
    )


def rich_text(value: str, limit: int = MAX_RICH_TEXT) -> list[dict[str, Any]]:
    value = value or ""
    if not value:
        return []
    return [{"type": "text", "text": {"content": value[:limit]}}]


def paragraph(value: str) -> dict[str, Any]:
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich_text(value)}}


def paragraphs(value: str) -> list[dict[str, Any]]:
    chunks = [value[i : i + MAX_RICH_TEXT] for i in range(0, len(value), MAX_RICH_TEXT)]
    return [paragraph(chunk) for chunk in chunks]


def heading(value: str) -> dict[str, Any]:
    return {"object": "block", "type": "heading_2", "heading_2": {"rich_text": rich_text(value)}}


def bullets(values: Iterable[str]) -> list[dict[str, Any]]:
    return [
        {
            "object": "block",
            "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": rich_text(value)},
        }
        for value in values
    ]


def plain_title(prop: dict[str, Any] | None) -> str:
    if not prop:
        return ""
    return "".join(part.get("plain_text", "") for part in prop.get("title", []))


def plain_rich_text(prop: dict[str, Any] | None) -> str:
    if not prop:
        return ""
    return "".join(part.get("plain_text", "") for part in prop.get("rich_text", []))


def plain_select(prop: dict[str, Any] | None) -> str:
    if not prop or not prop.get("select"):
        return ""
    return str(prop["select"].get("name") or "")


def plain_date(prop: dict[str, Any] | None) -> str:
    if not prop or not prop.get("date"):
        return ""
    return str(prop["date"].get("start") or "")


def plain_url(prop: dict[str, Any] | None) -> str:
    if not prop:
        return ""
    return str(prop.get("url") or "")
