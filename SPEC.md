# Build spec (the prompt this project was built from)

> Build **Kingston Free Food**, a website that tells Queen's University students
> where and when they can get free food (or very cheap food) in Kingston, Ontario.
>
> **Collector (Python, runs on a schedule):**
> 1. Pull from many public sources, each a small, independent adapter that can fail
>    without breaking the run:
>    - Queen's Events Calendar (official RSS feed + daily calendar pages)
>    - AMS club and society events (myams.org, WordPress "The Events Calendar" JSON API)
>    - QUIC (Queen's University International Centre) community lunches
>    - Reddit: r/queensuniversity and r/KingstonOntario searches
>    - Instagram club accounts, **only via the official Instagram Graph API**
>      (Business Discovery). No logged-out scraping, which breaks Instagram's terms and gets blocked.
>    - Google, **via the Programmable Search JSON API**, for "free food/pizza/BBQ"
>      announcements on public pages
>    - Any extra RSS feed or web page listed in `config/sources.yaml`
>    - A hand-checked list of recurring student deals in Kingston (`config/deals.yaml`)
> 2. Classify every item: is it free food, a food deal, or noise? Use a transparent
>    keyword and phrase scorer with negatives such as "food drive" and "bring a snack"
>    so the result is explainable and testable.
> 3. Work out when it happens (start date/time) from structured fields first, then the text.
> 4. Normalize, de-duplicate across sources, drop past items, and write
>    `public/data/events.json`, including the status of each source.
>
> **Website (static, no build step):** a fast, mobile-first page that lists
> upcoming free food grouped by day (Today / Tomorrow / This week), with filters
> (free food vs deals, on-campus, source), search, a "happening now" badge,
> a link to the original post, and a "last updated" time plus source health.
>
> **Automation:** a GitHub Actions cron job runs the collector every 3 hours and commits
> the new JSON; Vercel redeploys on every push.
>
> **Quality bar:** unit tests for the classifier, date extraction, every adapter
> (from fixture payloads), and the end-to-end pipeline. No fabricated listings: the
> site only shows what was collected or hand-checked, each with a source link.
