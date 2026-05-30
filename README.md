# Tiny Trauma Instagram Saves Engine

This repo gives you a two-part pipeline:

1. Sync selected Instagram saved collections, such as `Tiny Trauma`, into a Notion `Instagram Saves` database.
2. Use a portable agent skill to turn unprocessed saves into content ideas for beginner AI solo founders, then save approved ideas into a separate `Content Ideas` database.

The Instagram side uses your logged-in browser session cookies against Instagram's private web endpoints. Those endpoints are not official public APIs, so the paths are configurable in `.env`.

## Setup

Create the Notion databases first:

- [Notion database walkthrough](docs/notion_databases.md)

Then run the setup script:

```zsh
zsh scripts/setup.zsh
```

The setup script creates `.venv`, installs Python dependencies, checks or
installs `ffmpeg` and `uv` on macOS with Homebrew, prepares MLX Whisper for
local transcription, and creates `config.json` from the example if needed.

Manual install, if you prefer:

```zsh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
cp config.example.env .env
```

Edit `.env`:

- `IG_COOKIE_HEADER`: full Cookie header from a logged-in browser request to Instagram.
- `IG_COLLECTIONS`: comma-separated collections to sync, for example `Tiny Trauma,Writing`.
- `NOTION_TOKEN`: your Notion integration token.
- `NOTION_INSTAGRAM_SAVES_DATABASE_ID`: source saves database ID.
- `NOTION_CONTENT_IDEAS_DATABASE_ID`: generated ideas database ID.

Optional local video transcription:

- `transcription_backend`: defaults to `local`; uses `ffmpeg` plus MLX Whisper through `uv`.
- `transcription_model`: defaults to `mlx-community/whisper-small-mlx`.
- `transcription_fallback_models`: optional list of backup MLX Whisper models to try if the main model fails.
- `transcription_max_mb`: defaults to `150` because local transcription does not have the old cloud upload cap.
- `force_retranscribe`: optional, defaults to `false`; rerun with `TT_FORCE_RETRANSCRIBE=1` to replace existing transcript text and page-body descriptions after changing models.
- `transcribe_video`: defaults to `true`.
- `backfill_spoken_content`: defaults to `true`; reruns can enrich already-synced rows that do not yet have spoken content.

## Run the sync

Dry run first:

```zsh
.venv/bin/python -m tt_ig_saves_sync.sync --env .env --dry-run --verbose
```

Then write to Notion:

```zsh
.venv/bin/python -m tt_ig_saves_sync.sync --env .env
```

The state file at `.state/instagram_saves_state.json` prevents duplicate creates. The script also checks Notion by `Media ID`, so losing the state file should not immediately duplicate old saves.

For the standalone `sync.py`, `state.json` prevents duplicate creates. Reel/video audio is downloaded temporarily, converted with `ffmpeg`, transcribed locally with MLX Whisper, and stored in Notion as `Spoken Content`.

Local transcription requirements:

```zsh
brew install ffmpeg uv
```

`uv` is used to run `mlx-whisper` without adding heavy ML packages to this repo venv. The first transcription may take longer while the local model is downloaded and cached.

`sync.py` also preflights local transcription on every run. If a cloned
machine is missing `ffmpeg`, `uv`, or the MLX Whisper runtime, it stops before
processing posts and tells you to run `zsh scripts/setup.zsh`.

## Install twice-daily launchd sync

By default the installer schedules runs at 9:00 and 21:00 local macOS time.

```zsh
zsh scripts/install_launchd.zsh .env
```

Override the hours if you want:

```zsh
LAUNCHD_HOURS=8,20 zsh scripts/install_launchd.zsh .env
```

Useful commands:

```zsh
launchctl kickstart -k gui/$(id -u)/com.tinytrauma.instagram-saves-sync
launchctl print gui/$(id -u)/com.tinytrauma.instagram-saves-sync
tail -f ~/Library/Logs/tinytrauma/instagram-saves-sync.out.log
```

## Use the agent skill

The portable skill lives at:

```text
skills/instagram-saves-content-ideas/SKILL.md
```

Step-by-step workflow:

- [Move Instagram Saves to Content Ideas](docs/saves_to_content_ideas.md)

Any agent that supports filesystem skills can load that folder. The skill fetches `Status = New` saves, reframes them for beginner AI solo founders, asks you to approve the generated ideas, then writes only approved ideas to Notion and marks the source saves as `Reviewed`.

Fetch saves manually:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env fetch --limit 10 --format markdown
```

Save an approved JSON batch:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env save-approved approved-ideas.json
```

Drop a rejected save:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env drop-save SOURCE_PAGE_ID
```

## Install the Codex review daemon

This repo is also a local Codex plugin and includes a daemon-style launcher named
`tt-content-ideas`. The launcher can run from anywhere, but it opens Codex in
the Tiny Trauma v2 site workspace and calls back to this engine for Notion queue
actions.

Install the global launcher and personal Codex marketplace entry:

```zsh
zsh scripts/install_codex_daemon.zsh
```

Then run:

```zsh
tt-content-ideas
```

By default the site workspace is:

```text
/Users/amittiwari/Projects/TinyTrauma/tiny-trauma-v2
```

Override it when needed:

```zsh
TT_CONTENT_SITE_DIR=/path/to/tiny-trauma-v2 tt-content-ideas
tt-content-ideas --site-dir /path/to/tiny-trauma-v2
```

The session walks one unprocessed save at a time through four decisions:
fetch, review, approve/drop/revise/stop, then write the result. Approved saves
become Content Ideas, are marked `Reviewed`, and produce a draft MDX file in
`tiny-trauma-v2/content/musings/` or `tiny-trauma-v2/content/shorts/`.
Rejected saves are marked `Dropped`.
