from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shlex
from typing import Mapping


DEFAULT_IG_APP_ID = "936619743392459"


def load_env_file(path: Path) -> dict[str, str]:
    """Load a small .env file without requiring python-dotenv."""
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        try:
            parsed = shlex.split(value, comments=False, posix=True)
            values[key] = parsed[0] if len(parsed) == 1 else value
        except ValueError:
            values[key] = value.strip("'\"")
    return values


def merged_env(env_path: Path | None) -> dict[str, str]:
    values = dict(os.environ)
    if env_path:
        values.update(load_env_file(env_path))
    return values


def split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def env_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def cookie_value(cookie_header: str, name: str) -> str | None:
    for piece in cookie_header.split(";"):
        if "=" not in piece:
            continue
        key, value = piece.strip().split("=", 1)
        if key == name:
            return value
    return None


def build_cookie_header(env: Mapping[str, str]) -> str:
    if env.get("IG_COOKIE_HEADER"):
        return env["IG_COOKIE_HEADER"].strip()

    cookie_names = [
        "sessionid",
        "csrftoken",
        "ds_user_id",
        "mid",
        "ig_did",
        "rur",
    ]
    pieces: list[str] = []
    for name in cookie_names:
        env_name = f"IG_{name.upper()}"
        if env.get(env_name):
            pieces.append(f"{name}={env[env_name]}")
    return "; ".join(pieces)


@dataclass(frozen=True)
class Settings:
    env_path: Path | None
    notion_token: str
    notion_saves_database_id: str
    notion_content_database_id: str | None
    notion_version: str
    state_path: Path
    ig_cookie_header: str
    ig_csrftoken: str | None
    ig_base_url: str
    ig_app_id: str
    ig_collections: list[str]
    ig_collections_path: str
    ig_collection_feed_path_template: str
    ig_saved_feed_path: str
    sync_limit: int
    update_existing_collections: bool

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "Settings":
        env = merged_env(env_path)
        cookie_header = build_cookie_header(env)
        csrftoken = env.get("IG_CSRFTOKEN") or cookie_value(cookie_header, "csrftoken")

        state_path = Path(env.get("STATE_PATH", ".state/instagram_saves_state.json")).expanduser()
        if not state_path.is_absolute():
            base = env_path.parent if env_path else Path.cwd()
            state_path = base / state_path

        sync_limit = int(env.get("SYNC_LIMIT", "0") or "0")

        return cls(
            env_path=env_path,
            notion_token=env.get("NOTION_TOKEN", "").strip(),
            notion_saves_database_id=env.get("NOTION_INSTAGRAM_SAVES_DATABASE_ID", "").strip(),
            notion_content_database_id=env.get("NOTION_CONTENT_IDEAS_DATABASE_ID", "").strip() or None,
            notion_version=env.get("NOTION_VERSION", "2022-06-28").strip(),
            state_path=state_path,
            ig_cookie_header=cookie_header,
            ig_csrftoken=csrftoken,
            ig_base_url=env.get("IG_BASE_URL", "https://www.instagram.com").rstrip("/"),
            ig_app_id=env.get("IG_APP_ID", DEFAULT_IG_APP_ID).strip(),
            ig_collections=split_csv(env.get("IG_COLLECTIONS")),
            ig_collections_path=env.get("IG_COLLECTIONS_PATH", "/api/v1/collections/list/"),
            ig_collection_feed_path_template=env.get(
                "IG_COLLECTION_FEED_PATH_TEMPLATE",
                "/api/v1/feed/collection/{collection_id}/posts/",
            ),
            ig_saved_feed_path=env.get("IG_SAVED_FEED_PATH", "/api/v1/feed/saved/posts/"),
            sync_limit=sync_limit,
            update_existing_collections=env_bool(env.get("UPDATE_EXISTING_COLLECTIONS"), default=True),
        )

    def validate_for_sync(self) -> None:
        missing = []
        if not self.ig_cookie_header:
            missing.append("IG_COOKIE_HEADER")
        if not self.notion_token:
            missing.append("NOTION_TOKEN")
        if not self.notion_saves_database_id:
            missing.append("NOTION_INSTAGRAM_SAVES_DATABASE_ID")
        if missing:
            raise ValueError(f"Missing required settings: {', '.join(missing)}")

    def validate_for_ideas(self) -> None:
        missing = []
        if not self.notion_token:
            missing.append("NOTION_TOKEN")
        if not self.notion_saves_database_id:
            missing.append("NOTION_INSTAGRAM_SAVES_DATABASE_ID")
        if not self.notion_content_database_id:
            missing.append("NOTION_CONTENT_IDEAS_DATABASE_ID")
        if missing:
            raise ValueError(f"Missing required settings: {', '.join(missing)}")
