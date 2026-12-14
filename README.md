# English vacancy tracker (Lucknow, Noida, Delhi)

Every morning (06:00 IST) a GitHub Action runs `scraper.py`, which checks the sources in `sources.json`,
reads new PDF notices, keeps the ones that mention English (or that it cannot read), saves them to
`data/jobs.json`, and sends you a Telegram message. `index.html` shows the list.

## Set up (about 20 minutes, all free)
1. Create a GitHub account, then a new **public** repository, and upload everything in this folder.
2. Settings → Pages → Source: *Deploy from a branch* → `main` / root. Your site appears at `https://<you>.github.io/<repo>/`.
3. Telegram alerts: message @BotFather → `/newbot` → copy the token. Message your new bot once, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
4. Repo → Settings → Secrets and variables → Actions → add `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.
5. Actions tab → *Update vacancies* → **Run workflow**. The first run saves everything silently; alerts begin from the second run.

## Keep it complete
- Sources marked `"verified": false` in `sources.json` are home pages. Open each one, find the real careers or
  vacancies page, and put that URL in instead. Add every Delhi college you care about the same way.
- The site footer shows which sources worked. A source that fails three days running also triggers a Telegram alert.
- Notices tagged "Check notice" are scanned images the scraper cannot read. Open them yourself.
- Run locally: `pip install -r requirements.txt && python scraper.py && python -m http.server`.
