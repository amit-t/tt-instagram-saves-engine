# Move Instagram Saves To Content Ideas

Use this when your Instagram saves are already synced into Notion and you want an agent to turn `Status = New` saves into production-ready ideas.

For the Tiny Trauma v2 site workflow, prefer the global daemon:

```zsh
tt-content-ideas
```

That opens Codex in the v2 site workspace, reads the v2 skills, calls back to this engine for Notion queue actions, and writes approved drafts to `content/musings/` or `content/shorts/`.

## 1. Confirm the save is ready

In the `Instagram Saves` database, use saves where:

- `Status` is `New`
- `Transcript Status` is `Transcribed` for reels/videos, or `Not applicable` for posts/carousels
- `Spoken Content` is populated when the source is a reel/video

The agent should treat `Spoken Content` as the primary source for what was said in the video. `Caption` is supporting context.

## 2. Fetch unprocessed saves

Run:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env fetch --limit 10 --format markdown
```

This prints the saves an agent should review. Keep the batch small so the review step stays easy.

## 3. Load the portable agent skill

Tell the agent to use:

```text
skills/instagram-saves-content-ideas/SKILL.md
```

The skill is intentionally generic, so it can be used from Claude Code, Codex, Gemini, Antigravity, or any agent that can read local files and run shell commands.

For each save, the agent should:

- Read `Spoken Content` first, then `Caption`
- Extract the Tiny Trauma source principles: friction, seed line, voice, notable quote, and raw source
- Reframe the concept for beginner AI solo founders
- Generate 3 hook variations
- Produce a structured outline: Hook, Key Points, CTA
- Produce platform-specific breakdowns for Instagram, TikTok, and YouTube
- Present the ideas for your approval before writing anything

## 4. Save only approved ideas

After review, the agent should create an `approved-ideas.json` file that follows the skill output format, then run:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env save-approved approved-ideas.json
```

That command writes approved ideas to the `Content Ideas` database and marks the original Instagram save as `Reviewed`.

To reject a save from the queue, run:

```zsh
.venv/bin/python -m tt_ig_saves_sync.ideas_cli --env .env drop-save NOTION_SOURCE_PAGE_ID
```

That marks the source save as `Dropped` without creating a content idea.

## 5. Keep the queue clean

Use these Notion statuses:

- `New`: synced save that has not been turned into an idea yet
- `Reviewed`: source save has at least one approved content idea
- `Dropped`: source save was reviewed and intentionally rejected
- `Used`: source save has already been used in published or planned content

If you want the agent to revisit a save, change its `Status` back to `New`.
