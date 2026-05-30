from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from .config import Settings
from .notion import NotionClient, SaveRecord


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fetch saves and write approved content ideas to Notion.")
    parser.add_argument("--env", type=Path, default=Path(".env"), help="Path to .env config file.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch = subparsers.add_parser("fetch", help="Fetch unprocessed Instagram saves from Notion.")
    fetch.add_argument("--limit", type=int, default=10)
    fetch.add_argument("--format", choices=["json", "markdown"], default="markdown")

    save = subparsers.add_parser("save-approved", help="Create approved content ideas and mark saves reviewed.")
    save.add_argument("ideas_file", type=Path, help="JSON file containing approved ideas.")
    save.add_argument("--dry-run", action="store_true")

    drop = subparsers.add_parser("drop-save", help="Mark an Instagram save as Dropped.")
    drop.add_argument("page_id", help="Notion source page ID to mark Dropped.")
    drop.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = Settings.from_env(args.env)
        settings.validate_for_ideas()
        notion = NotionClient(settings)

        if args.command == "fetch":
            records = notion.fetch_unprocessed_saves(settings.notion_saves_database_id, args.limit)
            if args.format == "json":
                print(json.dumps([record_to_dict(record) for record in records], indent=2))
            else:
                print(records_to_markdown(records))
            return 0

        if args.command == "save-approved":
            ideas = load_ideas(args.ideas_file)
            for idea in ideas:
                validate_idea(idea)
                if args.dry_run:
                    print(f"[dry-run] Would save idea for source {idea['source_page_id']}: {idea.get('name')}")
                    continue
                page_id = notion.create_content_idea(settings.notion_content_database_id or "", idea)
                notion.mark_save_reviewed(str(idea["source_page_id"]))
                print(f"Saved content idea {page_id} and marked source {idea['source_page_id']} Reviewed")
            return 0

        if args.command == "drop-save":
            if args.dry_run:
                print(f"[dry-run] Would mark source {args.page_id} Dropped")
                return 0
            notion.mark_save_dropped(str(args.page_id))
            print(f"Marked source {args.page_id} Dropped")
            return 0
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 1


def record_to_dict(record: SaveRecord) -> dict[str, str]:
    return {
        "page_id": record.page_id,
        "name": record.name,
        "collection": record.collection,
        "caption": record.caption,
        "spoken_content": record.spoken_content,
        "transcript_status": record.transcript_status,
        "saved": record.saved,
        "media_id": record.media_id,
        "status": record.status,
        "author": record.author,
        "type": record.content_type,
        "url": record.url,
    }


def records_to_markdown(records: list[SaveRecord]) -> str:
    if not records:
        return "No unprocessed Instagram saves found."
    chunks: list[str] = []
    for index, record in enumerate(records, start=1):
        caption = record.caption.strip() or "(no caption)"
        spoken_content = record.spoken_content.strip() or "(no spoken content captured)"
        chunks.append(
            "\n".join(
                [
                    f"## {index}. {record.name}",
                    f"- source_page_id: `{record.page_id}`",
                    f"- collection: {record.collection}",
                    f"- author: {record.author}",
                    f"- type: {record.content_type}",
                    f"- transcript_status: {record.transcript_status or 'unknown'}",
                    f"- saved: {record.saved}",
                    f"- url: {record.url}",
                    "",
                    "### Spoken Content",
                    spoken_content,
                    "",
                    "### Caption",
                    caption,
                ]
            )
        )
    return "\n\n".join(chunks)


def load_ideas(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "ideas" in data:
        data = data["ideas"]
    if not isinstance(data, list):
        raise ValueError("Approved ideas JSON must be a list or an object with an 'ideas' list.")
    return data


def validate_idea(idea: dict[str, Any]) -> None:
    required = ["source_page_id", "name", "hook_options", "outline", "platform_breakdowns"]
    missing = [key for key in required if not idea.get(key)]
    if missing:
        raise ValueError(f"Idea is missing required field(s): {', '.join(missing)}")


if __name__ == "__main__":
    sys.exit(main())
