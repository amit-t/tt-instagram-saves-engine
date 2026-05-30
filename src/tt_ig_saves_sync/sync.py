from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from .config import Settings
from .instagram import InstagramClient
from .notion import NotionClient
from .state import SyncState


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Sync Instagram saved collection posts into Notion.")
    parser.add_argument("--env", type=Path, default=Path(".env"), help="Path to .env config file.")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and dedupe without writing to Notion/state.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum new saves to create this run.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    try:
        settings = Settings.from_env(args.env)
        settings.validate_for_sync()
        limit = args.limit if args.limit is not None else settings.sync_limit

        instagram = InstagramClient(settings)
        notion = NotionClient(settings)
        state = SyncState.load(settings.state_path)

        created = 0
        skipped_state = 0
        skipped_notion = 0
        fetched = 0

        for media in instagram.iter_saved_media():
            fetched += 1
            if state.has(media.media_id):
                skipped_state += 1
                continue

            existing_page_id = notion.media_exists(settings.notion_saves_database_id, media.media_id)
            if existing_page_id:
                skipped_notion += 1
                if not args.dry_run:
                    if settings.update_existing_collections:
                        notion.update_save_collection(existing_page_id, media.collection)
                    state.mark(media.media_id, existing_page_id, media.collection)
                continue

            if args.dry_run:
                logging.info("[dry-run] Would create Notion save: %s", media.title)
            else:
                page_id = notion.create_instagram_save(settings.notion_saves_database_id, media)
                state.mark(media.media_id, page_id, media.collection)
                logging.info("Created Notion save %s for media %s", page_id, media.media_id)

            created += 1
            if limit and created >= limit:
                break

        if not args.dry_run:
            state.save()

        logging.info(
            "Done. fetched=%s created=%s skipped_state=%s skipped_notion=%s state=%s",
            fetched,
            created,
            skipped_state,
            skipped_notion,
            settings.state_path,
        )
        return 0
    except Exception as exc:
        logging.error("%s", exc)
        if args.verbose:
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
