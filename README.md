# Lunchpin

Ontario student food discovery, with a React + TypeScript frontend, MapLibre map and a scheduled Python collector.

**Live site: https://kingston-free-food.vercel.app**

## Local development

- Install Node.js and Python 3.11 or newer.
- Run npm ci, then npm run dev.
- Install requirements.txt plus pytest and tzdata in a Python virtual environment.
- Run python -m pytest -q to verify the collector.
- Run python -m freefood to refresh public/data/events.json.
- Run npm run build to create the production site in dist.
- With the dev server running, run npx playwright test tests/discovery.spec.ts for browser checks.

## Coverage

The campus directory includes Ontario universities and expandable campus IDs. Queen's retains its original event sources. Waterloo and Ottawa have additional calendar adapters, and curated opportunities are provided for all ten priority universities, including McMaster, Waterloo, TMU and Ottawa. Coverage varies with available source feeds and academic calendars. Campus centers are approximate browsing locations; individual pins require known venue coordinates.

Add campus-specific sources to config/sources.yaml, curated offers to config/ontario_deals.yaml, and campus records to public/data/campuses.json. Use official school and merchant pages to verify price, dates, eligibility and location before publication.

## Optional integrations

The collector supports Instagram Business Discovery using IG_ACCESS_TOKEN and IG_USER_ID, and Reddit using REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET. Missing credentials are visible in source health. The legacy Google search integration is optional and should be retired before its discontinuation. Public calendars and standing offers work without credentials.

The GitHub Actions workflow refreshes the JSON every three hours. Vercel builds using npm ci and npm run build. No credentials are needed by the browser. Location, saved finds and manual budget amounts are handled locally.

Offers can expire or run out. Always check the linked source before traveling.

## Credential-free club discovery

The scheduled club discovery source discovers Instagram usernames from public student-union and university directories for the campuses in config/club_directories.yaml. It visits a rotating batch of club/event pages and can render JavaScript directories with anonymous Playwright. It writes the account list and coverage counts to public/data/club-accounts.json, with per-account discovery provenance. New public dated food announcements are classified by the existing pipeline and cached, so rotation does not remove upcoming events.

Install the browser once with `python -m playwright install chromium`. On Linux, use `python -m playwright install --with-deps chromium`. Tesseract is optional on local machines (install it and put it on PATH for event poster OCR). GitHub Actions installs both Chrome and Tesseract automatically.

Run a focused scan with `python -m freefood --only club_discovery --out data/club-preview.json`. The normal scheduled collector includes this automatically. Every three hours it rotates through directory and club-page queues. Source health reports coverage and restrictions; undiscovered or login-only accounts are not counted as monitored.

Instagram currently publishes a wildcard robots exclusion for automated crawlers and states that automated collection requires permission. The Playwright adapter honors that policy and does not attempt to bypass login, challenge pages, or HTTP rate limits. No Instagram credentials are needed to discover club accounts, check allowed club websites and read dated event announcements hosted by those sites. For Instagram itself, the optional authorized Graph integration remains available if suitable access is later provided.

