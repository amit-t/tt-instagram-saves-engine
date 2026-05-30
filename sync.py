from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import os
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterable

import requests
from notion_client import Client


BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
LOG_PATH = BASE_DIR / "sync.log"
NOTION_TEXT_LIMIT = 1900
DEFAULT_TRANSCRIPTION_MODEL = "mlx-community/whisper-small-mlx"
DEFAULT_TRANSCRIPTION_FALLBACK_MODELS = ["mlx-community/whisper-tiny"]
DEFAULT_TRANSCRIPTION_MAX_MB = 150

IG_BASE_URL = "https://www.instagram.com"
IG_APP_ID = "936619743392459"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("instagram_notion_sync")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    logger.addHandler(stdout_handler)

    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


LOGGER = setup_logging()


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise SystemExit(f"Missing {CONFIG_PATH}. Create it from config.example.json.")

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    required_keys = [
        "ig_session_id",
        "ig_csrftoken",
        "ig_user_id",
        "notion_token",
        "notion_database_id",
    ]
    missing = [key for key in required_keys if not config.get(key)]
    if missing:
        raise SystemExit(f"Missing required config key(s): {', '.join(missing)}")

    collections_filter = config.get("collections_filter", [])
    if collections_filter is None:
        collections_filter = []
    if not isinstance(collections_filter, list):
        raise SystemExit("config.json key collections_filter must be a list of collection names.")
    config["collections_filter"] = [str(name).strip() for name in collections_filter if str(name).strip()]
    config["transcription_backend"] = str(config.get("transcription_backend") or "local").strip().lower()
    if config["transcription_backend"] not in {"local", "none"}:
        raise SystemExit("config.json key transcription_backend must be one of: local, none.")
    config["transcribe_video"] = bool(config.get("transcribe_video", True))
    config["transcription_model"] = str(config.get("transcription_model") or DEFAULT_TRANSCRIPTION_MODEL)
    fallback_models = config.get("transcription_fallback_models", DEFAULT_TRANSCRIPTION_FALLBACK_MODELS)
    if fallback_models is None:
        fallback_models = []
    if not isinstance(fallback_models, list):
        raise SystemExit("config.json key transcription_fallback_models must be a list of model names.")
    config["transcription_fallback_models"] = [
        str(model).strip() for model in fallback_models if str(model).strip()
    ]
    config["transcription_max_mb"] = int(config.get("transcription_max_mb") or DEFAULT_TRANSCRIPTION_MAX_MB)
    config["transcription_timeout_sec"] = int(config.get("transcription_timeout_sec") or 600)
    config["backfill_spoken_content"] = bool(config.get("backfill_spoken_content", True))
    force_env = os.environ.get("TT_FORCE_RETRANSCRIBE", "").strip().lower()
    config["force_retranscribe"] = bool(config.get("force_retranscribe", False)) or force_env in {
        "1",
        "true",
        "yes",
        "on",
    }
    return config


def load_state() -> set[str]:
    if not STATE_PATH.exists():
        return set()

    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {str(media_id) for media_id in data}
    if isinstance(data, dict):
        return {str(media_id) for media_id in data.get("synced_media_ids", [])}
    raise SystemExit("state.json must be a JSON list or an object with synced_media_ids.")


def save_state(synced_media_ids: set[str]) -> None:
    tmp_path = STATE_PATH.with_suffix(".json.tmp")
    payload = sorted(synced_media_ids)
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(STATE_PATH)


def build_instagram_session(config: dict[str, Any]) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "X-IG-App-ID": IG_APP_ID,
            "X-CSRFToken": str(config["ig_csrftoken"]),
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{IG_BASE_URL}/",
            "Accept": "*/*",
        }
    )
    session.cookies.update(
        {
            "sessionid": str(config["ig_session_id"]),
            "csrftoken": str(config["ig_csrftoken"]),
            "ds_user_id": str(config["ig_user_id"]),
        }
    )
    return session


def instagram_get(session: requests.Session, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{IG_BASE_URL}{path}"
    response = session.get(url, params=params or {}, timeout=30)
    if response.status_code in {401, 403}:
        raise PermissionError(f"Instagram returned {response.status_code}")
    response.raise_for_status()
    return response.json()


def validate_instagram_session(session: requests.Session) -> None:
    try:
        instagram_get(session, "/api/v1/accounts/edit/web_form_data/")
    except Exception as exc:
        raise SystemExit(f"Invalid Instagram session. Refresh cookies in config.json. Details: {exc}") from exc


def validate_local_transcription(config: dict[str, Any]) -> None:
    if not config["transcribe_video"] or config["transcription_backend"] == "none":
        return

    missing = [name for name in ("ffmpeg", "uv") if not shutil.which(name)]
    if missing:
        raise SystemExit(
            "Local transcription setup is incomplete. Missing command(s): "
            f"{', '.join(missing)}. Run: zsh scripts/setup.zsh"
        )

    uv = shutil.which("uv") or "uv"
    try:
        subprocess.run(
            [
                uv,
                "tool",
                "run",
                "--from",
                "mlx-whisper",
                "python",
                "-c",
                "import mlx_whisper; print('mlx-whisper ready')",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=180,
        )
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(
            "Local transcription setup timed out while preparing mlx-whisper. "
            "Run again, or run: zsh scripts/setup.zsh"
        ) from exc
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        raise SystemExit(
            "Local transcription setup failed while preparing mlx-whisper. "
            "Run: zsh scripts/setup.zsh"
            + (f"\nDetails: {details}" if details else "")
        ) from exc


def resolve_notion_parent(notion: Client, database_id: str) -> tuple[str, str]:
    try:
        database = notion.databases.retrieve(database_id=database_id)
    except Exception as exc:
        raise SystemExit(
            "Cannot access the Notion database. Check that notion_database_id is the "
            "Instagram Saves database ID and that the database is shared with your "
            f"Notion integration. Details: {exc}"
        ) from exc

    if database.get("properties") is not None:
        return database_id, "database"

    data_sources = database.get("data_sources") or []
    if not data_sources:
        raise SystemExit("Notion database has no writable data source.")

    data_source_id = str(data_sources[0]["id"])
    try:
        notion.data_sources.retrieve(data_source_id=data_source_id)
    except Exception as exc:
        raise SystemExit(f"Cannot access Notion data source {data_source_id}. Details: {exc}") from exc
    return data_source_id, "data_source"


def notion_schema_properties(collection_names: list[str]) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "URL": {"url": {}},
        "Type": {
            "select": {
                "options": [
                    {"name": "Post", "color": "blue"},
                    {"name": "Reel", "color": "red"},
                    {"name": "Carousel", "color": "green"},
                    {"name": "IGTV", "color": "purple"},
                ]
            }
        },
        "Author": {"rich_text": {}},
        "Status": {
            "select": {
                "options": [
                    {"name": "New", "color": "blue"},
                    {"name": "Reviewed", "color": "yellow"},
                    {"name": "Dropped", "color": "red"},
                    {"name": "Used", "color": "green"},
                ]
            }
        },
        "Media ID": {"rich_text": {}},
        "Saved": {"date": {}},
        "Caption": {"rich_text": {}},
        "Spoken Content": {"rich_text": {}},
        "Transcript Status": {
            "select": {
                "options": [
                    {"name": "Not applicable", "color": "gray"},
                    {"name": "Not configured", "color": "yellow"},
                    {"name": "Transcribed", "color": "green"},
                    {"name": "No speech", "color": "gray"},
                    {"name": "Too large", "color": "orange"},
                    {"name": "Error", "color": "red"},
                ]
            }
        },
    }

    if collection_names:
        properties["Collection"] = {
            "select": {
                "options": [
                    {"name": name, "color": "default"}
                    for name in dict.fromkeys(collection_names)
                ]
            }
        }

    return properties


def retrieve_notion_schema(notion: Client, parent_id: str, parent_kind: str) -> dict[str, Any]:
    if parent_kind == "data_source":
        return notion.data_sources.retrieve(data_source_id=parent_id)
    return notion.databases.retrieve(database_id=parent_id)


def update_notion_schema(
    notion: Client,
    parent_id: str,
    parent_kind: str,
    properties: dict[str, Any],
) -> None:
    if parent_kind == "data_source":
        notion.data_sources.update(data_source_id=parent_id, properties=properties)
        return
    notion.databases.update(database_id=parent_id, properties=properties)


def ensure_notion_schema(
    notion: Client,
    parent_id: str,
    parent_kind: str,
    collection_names: list[str],
) -> None:
    schema = retrieve_notion_schema(notion, parent_id, parent_kind)
    existing = schema.get("properties", {})
    expected = notion_schema_properties(collection_names)

    wrong_type: list[str] = []
    missing: dict[str, Any] = {}
    for name, schema in expected.items():
        expected_type = next(iter(schema))
        current = existing.get(name)
        if current is None:
            missing[name] = schema
        elif current.get("type") != expected_type:
            wrong_type.append(f"{name} should be {expected_type}, found {current.get('type')}")

    if wrong_type:
        raise SystemExit(
            "Notion database has properties with the wrong type: "
            f"{'; '.join(wrong_type)}. Rename or fix them in Notion, then rerun."
        )

    if missing:
        LOGGER.info("Adding missing Notion properties: %s", ", ".join(missing))
        update_notion_schema(notion, parent_id, parent_kind, missing)
        refreshed = retrieve_notion_schema(notion, parent_id, parent_kind)
        still_missing = [
            name for name in missing
            if name not in refreshed.get("properties", {})
        ]
        if still_missing:
            raise SystemExit(
                "Notion did not expose the added properties after schema update: "
                f"{', '.join(still_missing)}"
            )


def fetch_collection_names(session: requests.Session) -> list[dict[str, str]]:
    data = instagram_get(
        session,
        "/api/v1/collections/list/",
        params={
            "collection_types": json.dumps(
                ["ALL_MEDIA_AUTO_COLLECTION", "PRODUCT_AUTO_COLLECTION", "MEDIA"],
                separators=(",", ":"),
            )
        },
    )
    raw_collections = (
        data.get("items")
        or data.get("collections")
        or data.get("saved_collections")
        or data.get("data", {}).get("collections")
        or []
    )

    collections: list[dict[str, str]] = []
    for item in raw_collections:
        if not isinstance(item, dict):
            continue
        collection = item.get("collection") if isinstance(item.get("collection"), dict) else item
        collection_id = collection.get("collection_id") or collection.get("id") or collection.get("pk")
        name = collection.get("collection_name") or collection.get("name") or collection.get("title")
        if collection_id and name:
            collections.append({"id": str(collection_id), "name": str(name)})
    return collections


def resolve_filtered_collections(
    collections: list[dict[str, str]], collections_filter: list[str]
) -> list[dict[str, str]]:
    if not collections_filter:
        return []

    by_name: dict[str, list[dict[str, str]]] = {}
    for collection in collections:
        by_name.setdefault(collection["name"].casefold(), []).append(collection)

    selected: list[dict[str, str]] = []
    missing: list[str] = []
    ambiguous: list[str] = []

    for name in collections_filter:
        matches = by_name.get(name.casefold(), [])
        if not matches:
            missing.append(name)
        elif len(matches) > 1:
            ambiguous.append(f"{name} ({', '.join(match['id'] for match in matches)})")
        else:
            selected.append(matches[0])

    if missing or ambiguous:
        available = ", ".join(f"{collection['name']} [{collection['id']}]" for collection in collections)
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if ambiguous:
            details.append(f"ambiguous: {', '.join(ambiguous)}")
        raise SystemExit(
            "Could not resolve collections_filter "
            f"({'; '.join(details)}). Available collections: {available or 'none'}"
        )

    return selected


def fetch_paginated_feed(
    session: requests.Session,
    path: str,
    collection_name: str | None = None,
) -> Iterable[dict[str, Any]]:
    next_max_id: str | None = None
    while True:
        params = {"count": 50}
        if next_max_id:
            params["max_id"] = next_max_id

        data = instagram_get(session, path, params=params)
        for item in data.get("items", []):
            media = item.get("media") if isinstance(item.get("media"), dict) else item
            if isinstance(media, dict):
                yield {"media": media, "collection": collection_name}

        next_max_id = data.get("next_max_id")
        if not next_max_id:
            break
        time.sleep(1)


def fetch_saves(
    session: requests.Session,
    selected_collections: list[dict[str, str]],
) -> Iterable[dict[str, Any]]:
    if selected_collections:
        for collection in selected_collections:
            yield from fetch_paginated_feed(
                session,
                f"/api/v1/feed/collection/{collection['id']}/posts/",
                collection_name=collection["name"],
            )
        return

    yield from fetch_paginated_feed(session, "/api/v1/feed/saved/posts/")


def is_video_media(media: dict[str, Any]) -> bool:
    return media.get("media_type") == 2 or media_type(media) in {"Reel", "IGTV"}


def media_type(media: dict[str, Any]) -> str:
    product_type = str(media.get("product_type") or "").lower()
    if media.get("media_type") == 8:
        return "Carousel"
    if product_type == "clips":
        return "Reel"
    if product_type == "igtv":
        return "IGTV"
    return "Post"


def media_author(media: dict[str, Any]) -> str:
    user = media.get("user") if isinstance(media.get("user"), dict) else {}
    return str(user.get("username") or "")


def media_caption(media: dict[str, Any]) -> str:
    caption = media.get("caption")
    if isinstance(caption, dict):
        return str(caption.get("text") or "")
    if isinstance(caption, str):
        return caption
    return ""


def media_url(media: dict[str, Any], content_type: str) -> str:
    code = str(media.get("code") or "")
    if content_type == "Reel":
        return f"https://instagram.com/reel/{code}/"
    return f"https://instagram.com/p/{code}/"


def media_video_url(media: dict[str, Any]) -> str | None:
    versions = media.get("video_versions")
    if not isinstance(versions, list) or not versions:
        return None
    best = max(
        (version for version in versions if isinstance(version, dict) and version.get("url")),
        key=lambda version: int(version.get("width") or 0) * int(version.get("height") or 0),
        default=None,
    )
    return str(best["url"]) if best else None


def notion_text(value: str) -> list[dict[str, Any]]:
    if not value:
        return []
    return [{"type": "text", "text": {"content": value[:NOTION_TEXT_LIMIT]}}]


def notion_text_blocks(value: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for start in range(0, len(value), NOTION_TEXT_LIMIT):
        chunk = value[start : start + NOTION_TEXT_LIMIT]
        blocks.append(
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {"rich_text": notion_text(chunk)},
            }
        )
    return blocks


def transcript_description_blocks(status: str, spoken_content: str) -> list[dict[str, Any]]:
    spoken_content = spoken_content.strip()
    if status != "Transcribed" or not spoken_content:
        return []
    return [
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {"rich_text": notion_text("Spoken Content")},
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": notion_text("Transcript captured from the Instagram reel/video audio.")},
        },
        *notion_text_blocks(spoken_content),
    ]


def notion_property_text(prop: dict[str, Any] | None) -> str:
    if not prop:
        return ""
    rich_text = prop.get("rich_text") or prop.get("title") or []
    return "".join(part.get("plain_text", "") for part in rich_text)


def notion_property_select(prop: dict[str, Any] | None) -> str:
    if not prop or not prop.get("select"):
        return ""
    return str(prop["select"].get("name") or "")


def query_notion_pages_by_media_id(
    notion: Client,
    parent_id: str,
    parent_kind: str,
    media_id: str,
) -> list[dict[str, Any]]:
    payload = {
        "page_size": 1,
        "filter": {
            "property": "Media ID",
            "rich_text": {"equals": media_id},
        },
    }
    if parent_kind == "data_source":
        data = notion.data_sources.query(data_source_id=parent_id, **payload)
    else:
        data = notion.databases.query(database_id=parent_id, **payload)
    return list(data.get("results", []))


def block_plain_text(block: dict[str, Any]) -> str:
    block_type = block.get("type")
    if not block_type:
        return ""
    rich_text = block.get(block_type, {}).get("rich_text", [])
    return "".join(part.get("plain_text", "") for part in rich_text)


def page_spoken_content_description_block_ids(notion: Client, page_id: str) -> list[str]:
    blocks: list[dict[str, Any]] = []
    start_cursor: str | None = None
    while True:
        payload: dict[str, Any] = {"block_id": page_id, "page_size": 100}
        if start_cursor:
            payload["start_cursor"] = start_cursor
        data = notion.blocks.children.list(**payload)
        blocks.extend(data.get("results", []))
        if not data.get("has_more"):
            break
        start_cursor = data.get("next_cursor")

    start_index: int | None = None
    for index, block in enumerate(blocks):
        if block.get("type") == "heading_2" and block_plain_text(block).strip().casefold() == "spoken content":
            start_index = index
            break

    if start_index is None:
        return []

    end_index = len(blocks)
    for index in range(start_index + 1, len(blocks)):
        if str(blocks[index].get("type") or "").startswith("heading_"):
            end_index = index
            break

    return [str(block["id"]) for block in blocks[start_index:end_index] if block.get("id")]


def page_has_spoken_content_description(notion: Client, page_id: str) -> bool:
    return bool(page_spoken_content_description_block_ids(notion, page_id))


def upsert_page_transcript_description(
    notion: Client,
    page_id: str,
    status: str,
    spoken_content: str,
) -> bool:
    blocks = transcript_description_blocks(status, spoken_content)
    existing_block_ids = page_spoken_content_description_block_ids(notion, page_id)
    for block_id in existing_block_ids:
        notion.blocks.delete(block_id=block_id)
    if not blocks:
        return bool(existing_block_ids)
    notion.blocks.children.append(block_id=page_id, children=blocks)
    return True


def page_needs_spoken_content(page: dict[str, Any]) -> bool:
    props = page.get("properties", {})
    status = notion_property_select(props.get("Transcript Status"))
    spoken = notion_property_text(props.get("Spoken Content"))
    if status in {"No speech", "Not applicable", "Not configured"}:
        return False
    return status in {"Error", "Too large"} or not spoken.strip()


def download_video(
    session: requests.Session,
    media: dict[str, Any],
    max_mb: int,
) -> Path | None:
    url = media_video_url(media)
    if not url:
        return None

    max_bytes = max_mb * 1024 * 1024
    response = session.get(url, stream=True, timeout=60)
    response.raise_for_status()
    content_length = int(response.headers.get("content-length") or 0)
    if content_length and content_length > max_bytes:
        return None

    tmp = tempfile.NamedTemporaryFile(prefix="ig-reel-", suffix=".mp4", delete=False)
    path = Path(tmp.name)
    total = 0
    try:
        with tmp:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    path.unlink(missing_ok=True)
                    return None
                tmp.write(chunk)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def extract_audio(video_path: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for local transcription but was not found in PATH.")

    audio_path = video_path.with_suffix(".wav")
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(audio_path),
    ]
    subprocess.run(command, check=True)
    return audio_path


def local_transcription_models(config: dict[str, Any]) -> list[str]:
    models = [str(config["transcription_model"])]
    models.extend(str(model) for model in config.get("transcription_fallback_models", []))
    return list(dict.fromkeys(model.strip() for model in models if model.strip()))


def transcribe_audio_locally(audio_path: Path, config: dict[str, Any]) -> str:
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv is required to run mlx-whisper locally but was not found in PATH.")

    code = """
import json
import sys

import mlx_whisper

result = mlx_whisper.transcribe(
    sys.argv[1],
    path_or_hf_repo=sys.argv[2],
    verbose=False,
)
print(json.dumps({"text": result.get("text", "")}, ensure_ascii=False))
"""
    failures: list[str] = []
    empty_results: list[str] = []
    for model in local_transcription_models(config):
        command = [
            uv,
            "tool",
            "run",
            "--from",
            "mlx-whisper",
            "python",
            "-c",
            code,
            str(audio_path),
            model,
        ]
        try:
            result = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=int(config["transcription_timeout_sec"]),
            )
            payload = json.loads(result.stdout.strip().splitlines()[-1])
            transcript = str(payload.get("text") or "").strip()
            if transcript:
                return transcript
            empty_results.append(model)
        except subprocess.TimeoutExpired as exc:
            failures.append(f"{model}: timed out after {exc.timeout} seconds")
        except subprocess.CalledProcessError as exc:
            details = (exc.stderr or exc.stdout or "").strip()
            if len(details) > 1000:
                details = details[-1000:]
            failures.append(f"{model}: exited {exc.returncode}" + (f" ({details})" if details else ""))
        except (IndexError, json.JSONDecodeError) as exc:
            failures.append(f"{model}: could not parse mlx-whisper output ({exc})")

    if empty_results:
        return ""
    raise RuntimeError("Local transcription failed. " + " | ".join(failures))


def transcribe_media(
    session: requests.Session,
    media: dict[str, Any],
    config: dict[str, Any],
) -> tuple[str, str]:
    if not is_video_media(media) or not media.get("has_audio", True):
        return "Not applicable", ""
    if not config["transcribe_video"] or config["transcription_backend"] == "none":
        return "Not configured", ""

    video_path = download_video(session, media, max_mb=int(config["transcription_max_mb"]))
    if not video_path:
        return "Too large", ""

    audio_path: Path | None = None
    try:
        audio_path = extract_audio(video_path)
        transcript = transcribe_audio_locally(audio_path, config)
        transcript = str(transcript).strip()
        if not transcript:
            return "No speech", ""
        return "Transcribed", transcript
    finally:
        if audio_path:
            audio_path.unlink(missing_ok=True)
        video_path.unlink(missing_ok=True)


def safe_transcribe_media(
    session: requests.Session,
    media: dict[str, Any],
    config: dict[str, Any],
) -> tuple[str, str]:
    try:
        return transcribe_media(session, media, config)
    except Exception as exc:
        LOGGER.exception("Failed to transcribe media %s: %s", media.get("pk"), exc)
        return "Error", ""


def transcript_properties(status: str, spoken_content: str) -> dict[str, Any]:
    return {
        "Transcript Status": {"select": {"name": status}},
        "Spoken Content": {"rich_text": notion_text(spoken_content[:1900])},
    }


def update_page_transcript(
    notion: Client,
    page_id: str,
    status: str,
    spoken_content: str,
) -> None:
    notion.pages.update(page_id=page_id, properties=transcript_properties(status, spoken_content))


def create_notion_page(
    notion: Client,
    parent_id: str,
    parent_kind: str,
    media: dict[str, Any],
    collection_name: str | None,
    transcript_status: str,
    spoken_content: str,
) -> str:
    pk = str(media["pk"])
    code = str(media.get("code") or "")
    author = media_author(media)
    content_type = media_type(media)
    caption = media_caption(media)[:1900]
    name = f"@{author or 'unknown'}/{code or pk}"

    properties: dict[str, Any] = {
        "Name": {"title": notion_text(name)},
        "URL": {"url": media_url(media, content_type)},
        "Type": {"select": {"name": content_type}},
        "Author": {"rich_text": notion_text(author)},
        "Status": {"select": {"name": "New"}},
        "Media ID": {"rich_text": notion_text(pk)},
        "Saved": {"date": {"start": datetime.now(timezone.utc).isoformat()}},
        "Caption": {"rich_text": notion_text(caption)},
        **transcript_properties(transcript_status, spoken_content),
    }
    if collection_name:
        properties["Collection"] = {"select": {"name": collection_name}}

    parent_key = "data_source_id" if parent_kind == "data_source" else "database_id"
    payload: dict[str, Any] = {
        "parent": {parent_key: parent_id},
        "properties": properties,
    }
    children = transcript_description_blocks(transcript_status, spoken_content)
    if children:
        payload["children"] = children
    page = notion.pages.create(**payload)
    return str(page["id"])


def maybe_backfill_spoken_content(
    notion: Client,
    instagram: requests.Session,
    parent_id: str,
    parent_kind: str,
    media: dict[str, Any],
    config: dict[str, Any],
) -> bool:
    if not config["backfill_spoken_content"]:
        return False

    pages = query_notion_pages_by_media_id(notion, parent_id, parent_kind, str(media["pk"]))
    if not pages:
        return False
    if not config["force_retranscribe"] and not page_needs_spoken_content(pages[0]):
        props = pages[0].get("properties", {})
        status = notion_property_select(props.get("Transcript Status"))
        spoken_content = notion_property_text(props.get("Spoken Content"))
        changed = False
        if (
            status == "Transcribed"
            and spoken_content.strip()
            and not page_has_spoken_content_description(notion, pages[0]["id"])
        ):
            changed = upsert_page_transcript_description(notion, pages[0]["id"], status, spoken_content)
        if changed:
            LOGGER.info("Added spoken content description for media %s", media["pk"])
        return changed

    if not is_video_media(media):
        update_page_transcript(notion, pages[0]["id"], "Not applicable", "")
        return False
    if config["transcription_backend"] == "none" or not config["transcribe_video"]:
        update_page_transcript(notion, pages[0]["id"], "Not configured", "")
        return False

    status, spoken_content = safe_transcribe_media(instagram, media, config)
    update_page_transcript(notion, pages[0]["id"], status, spoken_content)
    upsert_page_transcript_description(notion, pages[0]["id"], status, spoken_content)
    LOGGER.info("Updated spoken content for media %s (%s)", media["pk"], status)
    return status == "Transcribed"


def main() -> int:
    config = load_config()
    synced_media_ids = load_state()
    instagram = build_instagram_session(config)
    notion = Client(auth=str(config["notion_token"]))

    validate_instagram_session(instagram)
    validate_local_transcription(config)
    notion_parent_id, notion_parent_kind = resolve_notion_parent(notion, str(config["notion_database_id"]))
    collections = fetch_collection_names(instagram)
    selected_collections = resolve_filtered_collections(collections, config["collections_filter"])
    ensure_notion_schema(
        notion,
        notion_parent_id,
        notion_parent_kind,
        [collection["name"] for collection in selected_collections],
    )

    new_count = 0
    skipped_count = 0
    total_count = 0
    error_count = 0

    for save in fetch_saves(instagram, selected_collections):
        total_count += 1
        media = save["media"]
        collection_name = save.get("collection")
        pk = str(media.get("pk") or "")

        if not pk:
            error_count += 1
            LOGGER.error("Skipping item with no pk: %s", media)
            continue

        if pk in synced_media_ids:
            skipped_count += 1
            maybe_backfill_spoken_content(
                notion,
                instagram,
                notion_parent_id,
                notion_parent_kind,
                media,
                config,
            )
            continue

        try:
            transcript_status, spoken_content = safe_transcribe_media(instagram, media, config)
            create_notion_page(
                notion,
                notion_parent_id,
                notion_parent_kind,
                media,
                collection_name,
                transcript_status,
                spoken_content,
            )
        except Exception as exc:
            error_count += 1
            LOGGER.exception("Failed to sync media %s: %s", pk, exc)
            continue

        synced_media_ids.add(pk)
        save_state(synced_media_ids)
        new_count += 1
        LOGGER.info("Synced media %s", pk)

    LOGGER.info(
        "Sync complete: %s new | %s skipped | %s total | %s errors",
        new_count,
        skipped_count,
        total_count,
        error_count,
    )
    return 0 if error_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
