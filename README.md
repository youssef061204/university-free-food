# 🍕 Kingston Free Food

Free food for Queen's students in Kingston, Ontario, collected automatically every 3 hours from club events,
campus calendars, Reddit, Instagram and Google, plus a hand-checked list of standing student deals.

- **Website:** a static page in `public/`, hosted on Vercel
- **Collector:** a Python package in `freefood/`, run by GitHub Actions (`.github/workflows/scrape.yml`)
- **Data:** `public/data/events.json`, committed by the bot. Each commit triggers a Vercel redeploy.

The full build spec is in [SPEC.md](SPEC.md).

## Sources

| Source | How it's collected | Needs setup? |
|---|---|---|
| Queen's Events Calendar | Official RSS feed + daily calendar pages | No |
| AMS clubs & events (myams.org) | WordPress *The Events Calendar* JSON API | No |
| QUIC community lunches | Events page | No |
| Reddit (r/queensuniversity, r/KingstonOntario) | Official OAuth API | Yes on GitHub Actions: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` (Reddit blocks anonymous requests from cloud servers; works without keys from a home connection) |
| Instagram club accounts | **Official Instagram Graph API** (Business Discovery) | Yes: `IG_ACCESS_TOKEN`, `IG_USER_ID`, and handles in `config/sources.yaml` |
| Google | **Programmable Search JSON API** (100 free queries/day) | Yes: `GOOGLE_API_KEY`, `GOOGLE_CSE_ID` |
| Standing deals | `config/deals.yaml`, hand-checked with source links | Edit the file |

Instagram and Google are read through their official APIs. Scraping them while logged out breaks their terms and
gets blocked within days. A source without keys is shown as "not configured" on the site, and the rest keep working.

### Turning on Instagram

1. Turn an Instagram account into a **professional** account and link it to a Facebook Page.
2. Create a Meta app with *Instagram Graph API* access and generate a long-lived token
   (`instagram_basic`, `pages_show_list`, `pages_read_engagement`).
3. Add the repo secrets `IG_ACCESS_TOKEN` and `IG_USER_ID` (the IG business account id).
4. List club handles under `instagram.handles` in `config/sources.yaml`. Business Discovery can only read
   **professional** accounts. Personal accounts are listed as notes in the run log.

### Turning on Reddit

At reddit.com/prefs/apps create a **script** app (redirect URI can be `http://localhost`), then add the repo secrets
`REDDIT_CLIENT_ID` (the id under the app name) and `REDDIT_CLIENT_SECRET`.

### Turning on Google

Create a Programmable Search Engine (search the whole web) at programmablesearchengine.google.com, enable the
*Custom Search JSON API* in Google Cloud, then add the repo secrets `GOOGLE_API_KEY` and `GOOGLE_CSE_ID`.

### Adding a source

Any RSS feed → add a `type: rss` entry. Any page with event cards → `type: webpage`. Any WordPress site using
The Events Calendar (many venues do) → `type: tribe_events`. No code changes needed.

## How classification works

`freefood/classify.py` is a transparent phrase scorer:
"free pizza", "lunch provided", "refreshments will be served", "complimentary…", "community lunch" add points.
"Food drive", "bring a snack", "bake sale", "gluten-free", "free admission" and job posts subtract points or don't count.
Deals ("50% off", "BOGO", "student discount", "$5 wings") are a separate category. Each listing publishes its
reasons, so you can see why it's on the site. Dates come from structured fields when a source has them, otherwise
from the text ("tomorrow at 1pm", "Tues 5-7pm", "Dec 10 at noon"), read relative to when it was posted.

## Run locally

```bash
pip install -r requirements.txt pytest
python -m pytest -q                 # 37 tests, offline (fixtures)
python -m freefood                  # collect -> public/data/events.json
python -m freefood --only ams,reddit
python -m http.server -d public 8000
```

## Deploy

- **GitHub:** push this repo. The workflow runs on a schedule and can also be started from the Actions tab.
- **Vercel:** import the repo, with no framework and output directory `public` (already set in `vercel.json`).
  Each data commit from the bot redeploys the site.

## Etiquette

The collector identifies itself, waits 1 second between requests, retries politely, and only reads public pages
and official APIs. If a site owner asks for their source to be removed, set `enabled: false` on that source.

*Independent student project. Not affiliated with Queen's University or the AMS.*
