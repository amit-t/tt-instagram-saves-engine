# Notion Databases

Your prompt labels the two property sets in the opposite order of how the pipeline uses them. The sync database needs `Collection`, `Caption`, `Media ID`, and `URL`; the generated ideas database needs `Pillar`, `Hook Options`, `Angle`, and `Platform`.

## Before you create databases

1. Create a Notion internal integration at <https://www.notion.so/my-integrations>.
2. Copy the integration token. Put it in `.env` as `NOTION_TOKEN`.
3. After creating each database below, open the database page menu, choose `Connections`, and add your integration.

## Database 1: Instagram Saves

Create a full-page database named `Instagram Saves`.

| Property name | Notion type | Options / notes |
| --- | --- | --- |
| Name | Title | Default title property. |
| Collection | Select | Add options like `Tiny Trauma`, `Writing`, or any other Instagram collection you want to sync. |
| Caption | Text | Notion API type is `rich_text`. |
| Saved | Date | The script uses Instagram's saved timestamp when available, otherwise the sync time. |
| Media ID | Text | Used for dedupe. Keep this exact name. |
| Status | Select | `New`, `Reviewed`, `Dropped`, `Used`. New saves enter as `New`; approved content ideas mark the source `Reviewed`; rejected saves are marked `Dropped`. |
| Author | Text | Instagram username. |
| Type | Select | `Post`, `Reel`, `Carousel`, `IGTV`. |
| URL | URL | Instagram permalink. |
| Spoken Content | Text | Spoken words from reel/video transcription. Notion API type is `rich_text`. |
| Transcript Status | Select | `Not applicable`, `Not configured`, `Transcribed`, `No speech`, `Too large`, `Error`. |

Suggested view: filter `Status is New` and sort `Saved descending`.

## Database 2: Content Ideas

Create a full-page database named `Content Ideas`.

| Property name | Notion type | Options / notes |
| --- | --- | --- |
| Name | Title | Idea title. |
| Pillar | Select | Add your content pillars, for example `AI Operations`, `Solo Founder Mindset`, `Content Systems`, `Offer Building`. |
| Week Of | Date | Planning week. |
| Priority | Select | `High`, `Medium`, `Low`. |
| Hook Options | Text | Stores the three generated hooks. |
| Angle | Text | The reframed beginner AI solo founder angle. |
| Status | Select | `Not started`, `In progress`, `Done`. |
| Format | Select | `Carousel`, `Reel`, `Short Video`, `Long-form Video`. |
| Platform | Multi-select | `Instagram`, `TikTok`, `YouTube`. |

The full outline and platform-specific breakdowns are saved as blocks inside each idea page.

## How to find each database ID

1. Open the database as a full page in Notion.
2. Copy the URL from your browser.
3. Find the 32-character ID after the workspace/page slug and before the query string.

Example:

```text
https://www.notion.so/acme/Instagram-Saves-21b6f8c7e8b04ef8a6f0a4a4d3e2c111?v=abcd
```

Database ID:

```text
21b6f8c7e8b04ef8a6f0a4a4d3e2c111
```

You can paste it into `.env` either compact or hyphenated:

```text
NOTION_INSTAGRAM_SAVES_DATABASE_ID=21b6f8c7e8b04ef8a6f0a4a4d3e2c111
NOTION_CONTENT_IDEAS_DATABASE_ID=...
```

If your database is inline inside another page, click `Open as full page` first, then copy the URL.
