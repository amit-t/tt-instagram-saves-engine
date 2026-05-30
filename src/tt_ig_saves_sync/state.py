from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import json
import os


@dataclass
class SyncState:
    path: Path
    seen_media_ids: set[str] = field(default_factory=set)
    synced_pages: dict[str, str] = field(default_factory=dict)
    collections: dict[str, str] = field(default_factory=dict)
    last_run: str | None = None

    @classmethod
    def load(cls, path: Path) -> "SyncState":
        if not path.exists():
            return cls(path=path)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            path=path,
            seen_media_ids=set(data.get("seen_media_ids", [])),
            synced_pages={str(k): str(v) for k, v in data.get("synced_pages", {}).items()},
            collections={str(k): str(v) for k, v in data.get("collections", {}).items()},
            last_run=data.get("last_run"),
        )

    def has(self, media_id: str) -> bool:
        return media_id in self.seen_media_ids

    def mark(self, media_id: str, page_id: str | None, collection: str | None) -> None:
        self.seen_media_ids.add(media_id)
        if page_id:
            self.synced_pages[media_id] = page_id
        if collection:
            self.collections[media_id] = collection

    def save(self) -> None:
        self.last_run = datetime.now(timezone.utc).isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_run": self.last_run,
            "seen_media_ids": sorted(self.seen_media_ids),
            "synced_pages": self.synced_pages,
            "collections": self.collections,
        }
        tmp_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp_path, self.path)
