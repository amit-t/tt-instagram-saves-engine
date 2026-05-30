---
name: instagram-saves-content-ideas
description: Turns unprocessed Instagram saves in Notion into approved content ideas for beginner AI solo founders. Use when the user asks to transform Instagram saves, Notion saves, saved posts, reels, or collections into hooks, outlines, platform breakdowns, or a content idea database.
---

# Instagram Saves Content Ideas

## Required context

Use the Notion databases configured in `.env`:

- `NOTION_INSTAGRAM_SAVES_DATABASE_ID`: source saves database.
- `NOTION_CONTENT_IDEAS_DATABASE_ID`: destination ideas database.
- `NOTION_TOKEN`: Notion integration token with access to both databases.

Source saves are unprocessed when `Status` is `New`. After approved ideas are saved, mark the source save `Status` as `Reviewed`. If the user rejects a save, mark the source save `Status` as `Dropped`.

Treat `Spoken Content` as the primary source for reels/videos. Use `Caption` only as supporting context or fallback. If `Transcript Status` is `Not configured`, `Too large`, or empty, say so before generating ideas because the save may be missing the actual spoken concept.

## Workflow

1. Fetch unprocessed saves:

   ```zsh
   python -m tt_ig_saves_sync.ideas_cli --env .env fetch --limit 10 --format markdown
   ```

2. For each save, run a Tiny Trauma-style extraction pass before reframing:

   - `Friction`: the small practical/emotional tension in the save.
   - `Seed line`: the single image, phrase, or mechanism worth remembering.
   - `Voice`: `mine`, `observed`, `overheard`, `text-on-screen`, or `spoken`.
   - `Notable quote`: the strongest line from `Spoken Content` or `Caption`, lightly cleaned but not copied into final hooks.
   - `Raw source`: preserve whether the idea came from spoken content, caption, or visual context.

   Use the Tiny Trauma content principles for this extraction: specific over abstract, no padding, no emoji, no "we", no generic marketing language, and write `—` when there is no real friction or seed.

3. Reframe the extracted concept for beginner AI solo founders:

   - Preserve the useful insight, structure, tension, or transformation.
   - Do not copy the original creator's wording or brand-specific claim.
   - Generate exactly 3 hook variations.
   - Create an outline with `Hook`, `Key Points`, and `CTA`.
   - Create platform breakdowns for `Instagram`, `TikTok`, and `YouTube`.

4. Present the extraction and ideas for user review before writing to Notion. Ask whether to approve, revise, drop, or stop. Treat `drop` or `cancel this save` as permission to mark the source `Dropped`; treat `stop` as leaving the save `New`.

5. Save only approved ideas. Create a JSON file shaped like:

   ```json
   [
     {
       "source_page_id": "notion-page-id",
       "source_url": "https://www.instagram.com/p/...",
       "name": "Idea title",
       "source_extract": {
         "friction": "Small tension",
         "seed_line": "What to remember",
         "voice": "spoken",
         "notable_quote": "Strongest source line",
         "raw_source": "spoken_content"
       },
       "pillar": "AI Operations",
       "week_of": "2026-06-01",
       "priority": "Medium",
       "angle": "Beginner founder angle",
       "format": "Carousel",
       "platforms": ["Instagram", "TikTok", "YouTube"],
       "hook_options": ["Hook 1", "Hook 2", "Hook 3"],
       "outline": {
         "hook": "Chosen hook",
         "key_points": ["Point 1", "Point 2", "Point 3"],
         "cta": "CTA"
       },
       "platform_breakdowns": {
         "Instagram": "Carousel or Reel execution notes",
         "TikTok": "Short-form video execution notes",
         "YouTube": "Short or long-form execution notes"
       }
     }
   ]
   ```

6. Write approved ideas and mark sources reviewed:

   ```zsh
   python -m tt_ig_saves_sync.ideas_cli --env .env save-approved approved-ideas.json
   ```

7. Drop rejected saves:

   ```zsh
   python -m tt_ig_saves_sync.ideas_cli --env .env drop-save SOURCE_PAGE_ID
   ```

## Quality bar

- Make the idea actionable enough that the user can produce from it immediately.
- Use concrete beginner-founder language: simple systems, client acquisition, tiny automations, founder constraints, offer clarity, content loops, and AI leverage.
- Let the Tiny Trauma extraction sharpen the idea before turning it into platform-native content.
- Prefer sharp, specific hooks over broad claims.
- Keep every platform breakdown native to that platform instead of reusing the same copy.
