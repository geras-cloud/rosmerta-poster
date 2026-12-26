"""Rosmerta daily poster: posts the due reels from schedule.json to the Rosmerta Facebook page (reel and story) and Instagram (reel).

Runs on a GitHub timer (see .github/workflows/post.yml). No packages needed.
  python post.py            posts anything due and not yet posted
  python post.py --dry-run  Facebook: saves a private draft only. Instagram: builds the post and checks it, but does not publish.
Secrets come from the environment (ROSMERTA_PAGE_TOKEN); they are never printed.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

GRAPH = "https://graph.facebook.com/v21.0"
BASE_URL = "https://geras-cloud.github.io/rosmerta-poster/"
UK = ZoneInfo("Europe/London")
HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "page_id.txt")) as _f:      # written by make_token.py
    PAGE_ID = _f.read().strip()
IG_ON = False                     # off since 26 Dec 2026: Instagram disabled @rosmertastudio
IG_FROM = "2026-12-17"            # earlier reels were put on Instagram by hand
STORY_FROM = "2026-12-13"         # each reel is also shared as a Story
MAX_LATE = timedelta(hours=14)      # later than this (about midnight UK for a 10:00 post) we do not post, we flag it instead


def tok():
    t = os.environ.get("ROSMERTA_PAGE_TOKEN", "").strip()
    if not t:
        sys.exit("ROSMERTA_PAGE_TOKEN is not set")
    return t


def call(url, data=None, headers=None, method=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")
        msg = msg.replace(tok(), "***")
        raise RuntimeError(f"HTTP {e.code} from {url.split('?')[0]}: {msg[:600]}")


def post_facebook(item, dry):
    if item.get("image"):                        # still picture instead of a reel
        r = call(f"{GRAPH}/{PAGE_ID}/photos", {"url": BASE_URL + item["image"], "caption": item["caption"],
                                               "published": "false" if dry else "true", "access_token": tok()})
        print(f"  facebook: photo {'saved unpublished' if dry else 'published'} id={r.get('id')}")
        return r["id"]
    video_url = BASE_URL + item["video"]
    start = call(f"{GRAPH}/{PAGE_ID}/video_reels", {"upload_phase": "start", "access_token": tok()})
    video_id, upload_url = start["video_id"], start["upload_url"]
    up = call(upload_url, data={}, headers={"Authorization": "OAuth " + tok(), "file_url": video_url})
    if not up.get("success"):
        raise RuntimeError(f"Facebook upload did not succeed: {up}")
    fin = call(f"{GRAPH}/{PAGE_ID}/video_reels", {
        "upload_phase": "finish", "video_id": video_id,
        "video_state": "DRAFT" if dry else "PUBLISHED",
        "description": item["caption"], "access_token": tok()})
    print(f"  facebook: {'draft saved' if dry else 'published'} video_id={video_id} {fin.get('success')}")
    return video_id


def post_instagram(item, dry):
    page = call(f"{GRAPH}/{PAGE_ID}?" + urllib.parse.urlencode({"fields": "instagram_business_account", "access_token": tok()}))
    ig_id = (page.get("instagram_business_account") or {}).get("id")
    if not ig_id:
        raise RuntimeError("no Instagram account visible with this key (the key needs instagram_basic)")
    for attempt in (1, 2, 3):
        media = ({"image_url": BASE_URL + item["image"]} if item.get("image")
                 else {"media_type": "REELS", "video_url": BASE_URL + item["video"]})
        cid = call(f"{GRAPH}/{ig_id}/media", dict(media, caption=item["caption"], access_token=tok()))["id"]
        status = ""
        for _ in range(30):
            status = call(f"{GRAPH}/{cid}?" + urllib.parse.urlencode({"fields": "status_code,status", "access_token": tok()}))
            if status.get("status_code") in ("FINISHED", "ERROR"):
                break
            time.sleep(10)
        if status.get("status_code") == "FINISHED":
            break
        print(f"  instagram attempt {attempt}: not ready: {status}")
        if attempt == 3:
            raise RuntimeError(f"Instagram processing failed: {status}")
        time.sleep(30)
    if dry:
        print(f"  instagram: checked OK, not published (container {cid})")
        return cid
    p = call(f"{GRAPH}/{ig_id}/media_publish", {"creation_id": cid, "access_token": tok()})
    print(f"  instagram: published media_id={p.get('id')}")
    return p.get("id")


def story_facebook(item):
    video_url = BASE_URL + item["video"]
    start = call(f"{GRAPH}/{PAGE_ID}/video_stories", {"upload_phase": "start", "access_token": tok()})
    video_id, upload_url = start["video_id"], start["upload_url"]
    up = call(upload_url, data={}, headers={"Authorization": "OAuth " + tok(), "file_url": video_url})
    if not up.get("success"):
        raise RuntimeError(f"Facebook story upload did not succeed: {up}")
    fin = call(f"{GRAPH}/{PAGE_ID}/video_stories", {"upload_phase": "finish", "video_id": video_id, "access_token": tok()})
    print(f"  facebook story: published post_id={fin.get('post_id')}")
    return fin.get("post_id") or video_id


def main():
    dry = "--dry-run" in sys.argv
    only = None
    force_late = "--force-late" in sys.argv   # hand catch-up of one approved item that is past the late limit
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1]
    sched = json.load(open(os.path.join(HERE, "schedule.json"), encoding="utf-8"))
    state_path = os.path.join(HERE, "state.json")
    state = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else {}
    now = datetime.now(UK)
    failures = 0
    for item in sched:
        if only and item["id"] != only:
            continue
        due = datetime.strptime(item["date"] + " " + item["time"], "%Y-%m-%d %H:%M").replace(tzinfo=UK)
        done = state.setdefault(item["id"], {}) if not dry else {}
        if not dry and now < due:
            continue
        if force_late and only:
            done.pop("missed", None)
        if not dry and not force_late and now - due > MAX_LATE and not done.get("fb"):
            if not done.get("missed"):
                print(f"{item['id']}: more than 12 hours late, not posting. Check it by hand.")
                done["missed"] = True
                failures += 1
            continue
        print(f"{item['id']} ({item['date']} {item['time']} UK){' [dry run]' if dry else ''}")
        jobs = [("fb", lambda it: post_facebook(it, dry))]
        if IG_ON and (dry or item["date"] >= IG_FROM):
            jobs += [("ig", lambda it: post_instagram(it, dry))]
        if not dry and item.get("video") and item["date"] >= STORY_FROM and now - due <= MAX_LATE:
            jobs += [("fb_story", story_facebook)]   # Stories only on the day, never for old posts
        for name, fn in jobs:
            if done.get(name):
                continue
            try:
                res = fn(item)
                if not dry:
                    done[name] = res
            except Exception as e:  # keep going so one platform failing does not block the other
                print(f"  {name} FAILED: {e}")
                failures += 1
        if dry:
            break                                # a dry run tests one item only
    if not dry:
        json.dump(state, open(state_path, "w", encoding="utf-8"), indent=2)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
