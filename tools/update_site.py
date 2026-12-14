#!/usr/bin/env python3
"""Keep cybershieldtv.com in step with the YouTube channel.

Runs daily on GitHub (see .github/workflows/update-site.yml). It:
  1. reads the channel's public video feed and the series playlists,
  2. skips Shorts (watch hours come from long videos),
  3. rewrites the blocks between <!-- AUTO:name --> and <!-- /AUTO:name -->
     (the home page "Latest videos" strip and the sleep page's volume list),
  4. downloads a thumbnail for every video the site shows into assets/thumbs/,
     and replaces it when the thumbnail changes on YouTube.

If YouTube can't be reached, nothing is changed.
"""
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNEL_ID = "UCa1sJO4Iz1a81XAV8OMRh2Q"
PLAYLISTS = {  # series -> playlist id (order matters: first match wins for links)
    "sleep": "PLaMa1D_oHm-U",
    "re": "PLPS-kkRyyLMo",
    "decoded": "PLYPTwQOIuw1s",
}
SERIES_LABEL = {"sleep": ("sl", "For Sleep"), "re": ("re", "Re-Examined"), "decoded": ("de", "Decoded")}
CACHE = os.path.join(ROOT, "tools", "videos.json")
THUMBS = os.path.join(ROOT, "assets", "thumbs")
UA = {"User-Agent": "Mozilla/5.0 (cybershieldtv.com site updater)", "Accept-Language": "en-US,en;q=0.9"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def is_short(vid):
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request("https://www.youtube.com/shorts/" + vid, headers=UA, method="HEAD")
    try:
        r = opener.open(req, timeout=20)
        return r.status == 200
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return False
        raise


def length_seconds(vid):
    page = get("https://www.youtube.com/watch?v=" + vid).decode("utf-8", "replace")
    m = re.search(r'"lengthSeconds":"(\d+)"', page)
    return int(m.group(1)) if m else None


def feed(kind, ident):
    raw = get(f"https://www.youtube.com/feeds/videos.xml?{kind}={ident}")
    root = ET.fromstring(raw)
    out = []
    for e in root.findall("a:entry", NS):
        out.append({
            "id": e.find("yt:videoId", NS).text,
            "title": e.find("a:title", NS).text or "",
            "published": e.find("a:published", NS).text[:10],
        })
    return out


def clean_title(t):
    t = re.sub(r"\s*#\w+", "", t)  # drop hashtags
    return re.sub(r"\s{2,}", " ", t).strip()


def fmt_len(s):
    if not s:
        return ""
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def fmt_date(iso):
    d = datetime.strptime(iso, "%Y-%m-%d")
    return d.strftime("%b %-d, %Y")


def watch_url(vid, series):
    url = "https://www.youtube.com/watch?v=" + vid
    if series:
        url += "&amp;list=" + PLAYLISTS[series]
    return url


def vcard(v, series=None, show_tag=True):
    tag = ""
    if series and show_tag:
        cls, label = SERIES_LABEL[series]
        tag = f'<span class="tag {cls}">{label}</span>'
    length = fmt_len(v.get("len"))
    len_html = f'<span class="len">{length}</span>' if length else ""
    title = html.escape(clean_title(v["title"]))
    return (
        f'<a class="vcard" href="{watch_url(v["id"], series)}" rel="noopener">'
        f'<span class="thumb"><img src="/assets/thumbs/{v["id"]}.jpg" alt="" loading="lazy" width="640" height="360" onerror="this.remove()">{len_html}</span>'
        f'<span class="body">{tag}<h3>{title}</h3><span class="meta">{fmt_date(v["published"])}</span></span></a>'
    )


# Homepage cards for videos that have their own site page open that page (player + checklist).
# Sleep volumes keep opening YouTube directly. Add a line here when a new page goes live.
SITE_PAGES = {
    "NozsDveEwk4": "/ai-scams/",
    "_auTu0CrOYA": "/phone-listening/",
    "Hu0OztOzJo4": "/smart-tv-privacy/",
    "m7soVzR3PHQ": "/karen-read/",
}


def latest_card(v, series):
    c = vcard(v, series)
    page = SITE_PAGES.get(v["id"])
    if page:
        c = re.sub(r'href="[^"]+" rel="noopener"', f'href="{page}"', c, count=1)
    return c


def render_latest(videos, series_of):
    cards = "\n        ".join(latest_card(v, series_of.get(v["id"])) for v in videos)
    return f'\n      <div class="vids">\n        {cards}\n      </div>\n      '


def render_sleep(videos):
    cards = "\n        ".join(vcard(v, "sleep", show_tag=False) for v in videos)
    return f'\n      <div class="vids">\n        {cards}\n      </div>\n      '


def replace_block(path, name, inner):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    pat = re.compile(r"(<!-- AUTO:%s -->)(.*?)(<!-- /AUTO:%s -->)" % (name, name), re.S)
    if not pat.search(text):
        print(f"  no AUTO:{name} block in {path}")
        return False
    new = pat.sub(lambda m: m.group(1) + inner + m.group(3), text)
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
        print(f"  updated AUTO:{name} in {os.path.relpath(path, ROOT)}")
        return True
    return False


def html_files():
    for d, _, files in os.walk(ROOT):
        if "/." in d or "/tools" in d:
            continue
        for fn in files:
            if fn.endswith(".html"):
                yield os.path.join(d, fn)


def ensure_thumbs():
    ids = set()
    for p in html_files():
        with open(p, encoding="utf-8") as f:
            t = f.read()
        ids |= set(re.findall(r'data-yt="([\w-]{11})"', t))
        ids |= set(re.findall(r"/assets/thumbs/([\w-]{11})\.jpg", t))
    os.makedirs(THUMBS, exist_ok=True)
    try:
        from PIL import Image
        import io
    except ImportError:
        Image = None
    for vid in sorted(ids):
        out = os.path.join(THUMBS, vid + ".jpg")
        data = None
        for name in ("maxresdefault", "sddefault", "hqdefault"):
            try:
                data = get(f"https://i.ytimg.com/vi/{vid}/{name}.jpg")
                break
            except Exception:
                continue
        if not data:
            print(f"  no thumbnail for {vid}")
            continue
        if Image:
            im = Image.open(io.BytesIO(data)).convert("RGB")
            w, h = im.size
            target_h = round(w * 9 / 16)  # crop 4:3 letterboxing to 16:9
            if h > target_h:
                top = (h - target_h) // 2
                im = im.crop((0, top, w, top + target_h))
            im = im.resize((640, 360), Image.LANCZOS)
            # Re-check every run so a thumbnail changed in YouTube Studio replaces the old file.
            # Only rewrite when the picture really changed, so re-encoding noise doesn't make commits.
            if os.path.exists(out) and not _looks_different(Image.open(out), im):
                continue
            im.save(out, "JPEG", quality=80, optimize=True, progressive=True)
        else:
            if os.path.exists(out):
                continue
            with open(out, "wb") as f:
                f.write(data)
        print(f"  thumbnail saved: {vid}")


def _looks_different(a, b, threshold=6):
    """Compare two images at 32x18 grayscale; True if the average pixel difference is above threshold (0-255)."""
    a = a.convert("L").resize((32, 18))
    b = b.convert("L").resize((32, 18))
    pa, pb = list(a.getdata()), list(b.getdata())
    return sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa) > threshold


def main():
    cache = {}
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    try:
        channel = feed("channel_id", CHANNEL_ID)
        lists = {k: feed("playlist_id", v) for k, v in PLAYLISTS.items()}
    except Exception as e:
        print("YouTube feed not reachable, leaving the site as is:", e)
        ensure_thumbs()
        return 0

    def info(v):
        c = cache.setdefault(v["id"], {})
        if "short" not in c:
            try:
                c["short"] = is_short(v["id"])
            except Exception:
                try:
                    c["len"] = c.get("len") or length_seconds(v["id"])
                except Exception:
                    pass
                c["short"] = bool(c.get("len")) and c["len"] <= 180
        if not c["short"] and not c.get("len"):
            try:
                c["len"] = length_seconds(v["id"])
            except Exception:
                pass
        return {**v, **c}

    series_of = {}
    for series, items in lists.items():
        for v in items:
            series_of.setdefault(v["id"], series)

    longs = [x for x in (info(v) for v in channel) if not x["short"]]
    latest = sorted(longs, key=lambda x: x["published"], reverse=True)[:3]
    if latest:
        replace_block(os.path.join(ROOT, "index.html"), "latest", render_latest(latest, series_of))

    sleep = [x for x in (info(v) for v in lists["sleep"]) if not x["short"]]
    sleep.sort(key=lambda x: x["published"], reverse=True)
    if sleep:
        replace_block(os.path.join(ROOT, "true-crime-for-sleep", "index.html"), "volumes", render_sleep(sleep))

    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=1, sort_keys=True)
    ensure_thumbs()
    return 0


if __name__ == "__main__":
    sys.exit(main())
