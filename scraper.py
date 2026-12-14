#!/usr/bin/env python3
"""Daily scraper: English teaching vacancies in Lucknow, Noida and Delhi colleges.
Reads sources.json, writes data/jobs.json, sends Telegram alerts for new items."""
import datetime as dt, hashlib, io, json, os, re
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH, SRC_PATH = os.path.join(ROOT, "data", "jobs.json"), os.path.join(ROOT, "sources.json")
HEAD = {"User-Agent": "Mozilla/5.0 (personal vacancy tracker)"}
TODAY = dt.date.today()

CITIES = {"Lucknow": ["lucknow"], "Noida": ["noida", "gautam buddh"], "Delhi": ["delhi"]}
OTHER = ["sitapur", "hardoi", "raebareli", "rae bareli", "kheri", "lakhimpur", "unnao", "barabanki",
         "sultanpur", "kanpur", "varanasi", "prayagraj", "gorakhpur", "agra", "meerut"]
ENG = re.compile(r"\benglish\b|communicat|literature|linguistic|soft skills|\bELT\b", re.I)
JOB = re.compile(r"assistant professor|associate professor|professor|guest|contractual|visiting|lecturer|"
                 r"faculty|teacher|atithi|adjunct|vacanc|recruit|walk.?in|appointment|advertisement|opening", re.I)
NEG = re.compile(r"\blaw\b|llb|b\.?sc|bba|bca|b\.?com|agricultur|pharm|medical|research (assistant|associate|fellow)|"
                 r"project|engineer|resident|nurs|tender|admission|result", re.I)
CAREER = re.compile(r"career|recruit|vacanc|job|opening|faculty position|work with us", re.I)
GENERIC = {"view", "download", "click here", "click here to view", "pdf", "view pdf", "read more", "details", "here", "apply", "open"}
DOC = re.compile(r"\.(pdf|docx?)(\?|$)", re.I)

def get(url, timeout=40):
    r = requests.get(url, headers=HEAD, timeout=timeout)
    r.raise_for_status()
    return r

def extract(html, base):
    """Return (title, url, in_table_row) for every link on the page."""
    out = []
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = urljoin(base, a["href"].strip())
        if not href.startswith("http"):
            continue
        title = " ".join(a.get_text(" ", strip=True).split())
        row = a.find_parent("tr")
        if title.lower().strip(" .") in GENERIC or len(title) < 6:
            node = row or a.find_parent("li") or a.parent
            ctx = " ".join(node.get_text(" ", strip=True).split()) if node else ""
            if ctx and len(ctx) <= 600:
                title = ctx[:300]
        out.append((title, href, row is not None))
    return out

def pdf_text(url):
    if not PdfReader or not DOC.search(url):
        return ""
    try:
        r = get(url, 60)
        if len(r.content) > 8_000_000:
            return ""
        return " ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages[:3])
    except Exception:
        return ""

def posted_from_url(url):
    m = re.search(r"siteContent/(20\d{2})(\d{2})(\d{2})", url)
    try:
        return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat() if m else None
    except ValueError:
        return None

def candidate(title, url, in_row, src):
    is_doc = bool(DOC.search(url))
    if src.get("listing"):
        return in_row or (is_doc and JOB.search(title))
    return JOB.search(title) and (is_doc or in_row or ENG.search(title))

def evaluate(title, text, src):
    """Return (city, location_confirmed, tier) or None if the notice should be dropped."""
    low = f"{title} {text}".lower()
    city = next((c for c, ks in CITIES.items() if any(k in low for k in ks)), None)
    if not city and any(k in low for k in OTHER):
        return None
    if ENG.search(title) or ENG.search(text):
        tier = "english"
    elif src.get("listing") and not text.strip() and not NEG.search(title):
        tier = "possible"  # scanned or unreadable notice: a human should look
    else:
        return None
    return (city or src["city"], bool(city), tier)

def load_db():
    if os.path.exists(DB_PATH):
        return json.load(open(DB_PATH, encoding="utf-8"))
    return {"meta": {"ran": False, "skipped": []}, "updated": None, "sources": {}, "items": {}}

def telegram(msg):
    tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        print(msg)
        return
    for i in range(0, len(msg), 3800):
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      data={"chat_id": chat, "text": msg[i:i + 3800], "disable_web_page_preview": True}, timeout=30)

def main():
    db, srcs = load_db(), json.load(open(SRC_PATH, encoding="utf-8"))
    items, skipped = db["items"], set(db["meta"]["skipped"])
    first_run, new, alerts = not db["meta"]["ran"], [], []
    for src in srcs:
        prev = db["sources"].get(src["name"], {})
        try:
            pages = [(src["url"], get(src["url"]).text)]
            if src.get("follow"):
                for t, h, _ in extract(pages[0][1], src["url"]):
                    if CAREER.search(t) and h != src["url"] and not DOC.search(h) and len(pages) < 6:
                        try:
                            pages.append((h, get(h).text))
                        except Exception:
                            pass
            seen = 0
            for base, html in pages:
                for title, url, in_row in extract(html, base):
                    if not candidate(title, url, in_row, src):
                        continue
                    seen += 1
                    uid = hashlib.sha1(url.encode()).hexdigest()[:12]
                    if uid in items:
                        items[uid]["last_seen"] = TODAY.isoformat()
                        continue
                    if uid in skipped:
                        continue
                    posted = posted_from_url(url)
                    if posted and (TODAY - dt.date.fromisoformat(posted)).days > 150:
                        skipped.add(uid)
                        continue
                    text = pdf_text(url)
                    verdict = evaluate(title, text, src)
                    if not verdict:
                        skipped.add(uid)
                        continue
                    if len(title) < 15 and text:
                        title = " ".join(text.split())[:140]
                    city, confirmed, tier = verdict
                    items[uid] = {"id": uid, "title": title, "url": url, "source": src["name"], "city": city,
                                  "loc_confirmed": confirmed, "tier": tier, "posted": posted,
                                  "first_seen": TODAY.isoformat(), "last_seen": TODAY.isoformat()}
                    new.append(items[uid])
            db["sources"][src["name"]] = {"ok": True, "links": seen, "checked": TODAY.isoformat(),
                                           "fail_streak": 0, "verified": src.get("verified", False)}
        except Exception as e:
            streak = prev.get("fail_streak", 0) + 1
            db["sources"][src["name"]] = {"ok": False, "error": str(e)[:120], "checked": TODAY.isoformat(),
                                           "fail_streak": streak, "verified": src.get("verified", False)}
            if streak == 3:
                alerts.append(f"Source failing 3 days in a row: {src['name']} ({src['url']})")
    db["meta"].update(ran=True, skipped=sorted(skipped))
    db["updated"] = dt.datetime.utcnow().isoformat(timespec="minutes") + "Z"
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    json.dump(db, open(DB_PATH, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if new and not first_run:
        lines = [f"{len(new)} new English vacancy notice(s):"]
        for it in new:
            flag = "" if it["tier"] == "english" else " (check: English not confirmed)"
            lines.append(f"\n• {it['title'][:160]}\n  {it['city']}{flag}\n  {it['url']}")
        telegram("\n".join(lines))
    if alerts:
        telegram("\n".join(alerts))
    print(f"done: {len(new)} new, {len(items)} total")

if __name__ == "__main__":
    main()
