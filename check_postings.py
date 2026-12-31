#!/usr/bin/env python3
"""Posting Alert Bot: checks bank and fund job sites and pings your phone when a new posting appears.

It compares every run against seen.json, the full list of postings it has already seen.
Anything posted between two runs is caught on the next run, so nothing is skipped.

Settings (environment variables):
  NTFY_TOPIC   your private ntfy topic name. If it's not set, alerts are only printed.
  DRY_RUN=1    check everything, but don't send pushes or save seen.json.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMS_FILE = os.path.join(HERE, "firms.json")
SEEN_FILE = os.path.join(HERE, "seen.json")
POSTINGS_MD = os.path.join(HERE, "postings.md")
LOG_MD = os.path.join(HERE, "new_postings_log.md")

UA = "Mozilla/5.0 (compatible; posting-alert-bot/1.0)"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
DRY_RUN = os.environ.get("DRY_RUN") == "1"
FAIL_ALERT_AFTER = 96  # tell you once if one firm fails this many runs in a row (~1 day at 15 min)


def http_json(url, payload=None, timeout=25):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    for wait in (5, 15, None):  # if a site says "slow down" (429) or hiccups (5xx), wait briefly and retry; then skip it until next run
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if wait is None or not (e.code == 429 or e.code >= 500):
                raise
            time.sleep(wait)


# ---------- connectors: each returns a list of {id, title, location, url} ----------

def fetch_workday(f):
    jobs = {}
    api = f"{f['base']}/wday/cxs/{f['tenant']}/{f['site']}/jobs"
    for term in f.get("searches", ["analyst"]):
        for offset in range(0, 100, 20):  # first 100 results per search term is plenty
            d = http_json(api, {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            posts = d.get("jobPostings", [])
            for p in posts:
                path = p.get("externalPath", "")
                if not path:
                    continue
                jobs[path] = {
                    "id": path,
                    "title": p.get("title", "").strip(),
                    "location": p.get("locationsText", ""),
                    "url": f"{f['base']}/{f['site']}{path}" if "myworkdayjobs" in f["base"]
                    else f"{f['base']}/recruiting/{f['tenant']}/{f['site']}{path}",
                }
            if len(posts) < 20:
                break
            time.sleep(2)
        time.sleep(2)  # be polite between searches
    return list(jobs.values())


def fetch_greenhouse(f):
    d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{f['board']}/jobs")
    return [{
        "id": str(j["id"]),
        "title": j.get("title", "").strip(),
        "location": (j.get("location") or {}).get("name", ""),
        "url": j.get("absolute_url", ""),
    } for j in d.get("jobs", [])]


CONNECTORS = {"workday": fetch_workday, "greenhouse": fetch_greenhouse}


# ---------- alerts ----------

def push(title, message, click=None, tags="briefcase", priority=3):
    """priority: 1 (min) to 5 (max). New postings use 4 so your phone actually buzzes."""
    print(f"\n🔔 {title}\n{message}\n{click or ''}")
    if DRY_RUN or not NTFY_TOPIC:
        return
    body = {"topic": NTFY_TOPIC, "title": title, "message": message, "tags": [tags], "priority": priority}
    if click:
        body["click"] = click
    try:
        http_json("https://ntfy.sh/", body, timeout=15)
    except Exception as e:  # an alert failing should never crash the run
        print(f"(push failed: {e})")


# ---------- filter: which postings are worth a ping ----------

def make_filter(cfg):
    rx = {k: re.compile(cfg[k], re.I) for k in
          ("internship", "terms", "ignore_years", "deal_team", "exclude_always", "exclude_topics", "exclude_locations")}

    def wanted(job):
        title = re.sub(r"['\u2019](2[78])\b", r"20\1", job["title"])  # Summer '28 -> Summer 2028
        if not rx["internship"].search(title):
            return False
        # "Class of 2028" is a graduation year, not when the internship happens
        if not rx["terms"].search(rx["ignore_years"].sub(" ", title)):
            return False
        if rx["exclude_always"].search(title) or rx["exclude_locations"].search(job["location"] + " " + title):
            return False
        # "Technology Investment Banking" is a deal team, so topic words don't rule it out
        return bool(rx["deal_team"].search(title)) or not rx["exclude_topics"].search(title)
    return wanted


# ---------- main ----------

def main():
    cfg = json.load(open(FIRMS_FILE))
    wanted = make_filter(cfg)
    state = json.load(open(SEEN_FILE)) if os.path.exists(SEEN_FILE) else {}
    seen = state.setdefault("seen", {})        # firm -> {posting id: title}
    fails = state.setdefault("fail_streak", {})  # firm -> consecutive failures
    first_run = not seen
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    current, new_found, errors, baselined = {}, [], [], []
    for f in cfg["firms"]:
        if not f.get("enabled", True):
            continue
        name = f["name"]
        try:
            jobs = CONNECTORS[f["type"]](f)
        except Exception as e:
            fails[name] = fails.get(name, 0) + 1
            errors.append(f"{name}: {str(e)[:80]}")
            if fails[name] == FAIL_ALERT_AFTER:
                push(f"⚠️ Bot can't reach {name}",
                     f"{name} has failed {FAIL_ALERT_AFTER} checks in a row. Its site may have changed.",
                     tags="warning", priority=2)
            continue
        fails[name] = 0
        matches = [j for j in jobs if wanted(j)]
        current[name] = matches
        # The first time a firm is reached, its open postings become the baseline (no alerts),
        # so a site that was blocked earlier doesn't flood you with old postings when it comes back.
        firm_is_new = name not in seen
        firm_seen = seen.setdefault(name, {})
        for j in matches:
            if j["id"] not in firm_seen:
                firm_seen[j["id"]] = j["title"]
                if not firm_is_new:
                    new_found.append((name, j))
        if firm_is_new and not first_run:
            baselined.append(f"{name} ({len(matches)})")

    # alerts
    if first_run:
        total = sum(len(v) for v in current.values())
        push("✅ Posting Alert Bot is live",
             f"Now watching {len(current)} firms. Found {total} matching postings already open "
             f"(see postings.md). You'll get a ping for every new one from here on.",
             tags="white_check_mark")
    else:
        if baselined:
            print("Now also watching:", ", ".join(baselined))
        for name, j in new_found:
            push(f"🆕 {name}: new internship",
                 f"{j['title']}\n📍 {j['location']}", click=j["url"], priority=4)

    # files
    lines = ["# Open matching postings\n",
             "| Firm | Title | Location | Link |", "|---|---|---|---|"]
    for name, jobs in sorted(current.items()):
        for j in sorted(jobs, key=lambda x: x["title"]):
            lines.append(f"| {name} | {j['title']} | {j['location']} | [open]({j['url']}) |")
    if errors:
        lines += ["", "## Could not check this run", *[f"- {e}" for e in errors]]

    print(f"\nChecked {len(current)} firms · {len(new_found)} new · {len(errors)} errors")
    for e in errors:
        print("  ERROR", e)

    if DRY_RUN:
        print("\n".join(lines))
        print("(dry run: nothing saved)")
        return
    open(POSTINGS_MD, "w").write("\n".join(lines) + "\n")
    if new_found and not first_run:
        with open(LOG_MD, "a") as log:
            for name, j in new_found:
                log.write(f"- {now} · **{name}** · {j['title']} · {j['location']} · [open]({j['url']})\n")
    json.dump(state, open(SEEN_FILE, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    sys.exit(main())
