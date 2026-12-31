"""One gentle look at the IMS radar source, for telling a source fault from ours."""
import json, re, time, urllib.error, urllib.request
from datetime import datetime, timezone
H = "https://ims.gov.il"
def get(path, ua="radar-archive/1.0"):
    time.sleep(1)
    url = path if path.startswith("http") else H + path
    for n in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua, "Cache-Control": "no-cache"}), timeout=15) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except OSError as e:
            err = e; time.sleep(2)
    return None, {}, repr(err).encode()
def show(name, r):
    s, h, b = r
    kind = "PNG" if b[:4] == b"\x89PNG" else "GIF" if b[:3] == b"GIF" else "other"
    print(f"{name}\n   status={s} type={h.get('Content-Type')} bytes={len(b)} is={kind} modified={h.get('Last-Modified')} cache={h.get('X-Cache') or h.get('CF-Cache-Status')} head={b[:24]!r}")
print("now", datetime.now(timezone.utc))
lists = {}
for lang in ("he", "en"):
    s, h, b = get(f"/{lang}/radar_satellite"); print(lang, "list", s, h.get("Content-Type"), len(b))
    try: lists[lang] = json.loads(b)
    except ValueError: print("  not json", b[:80])
j = lists["he"]
print("top keys", list(j), "| data keys", list(j["data"]), "| types", {k: len(v) for k, v in j["data"]["types"].items()})
for k, v in j.items():
    if k != "data" and "colorbar" not in k: print("  ", k, "=", json.dumps(v)[:200])
T = j["data"]["types"]
for k in ("IMSRadar", "radar"):
    print(k, "fields", sorted({f for e in T[k] for f in e})); print("  first", T[k][0]); [print("  last ", e) for e in T[k][-3:]]
print("suffixes", sorted({re.sub(r".*_\d{12}", "", e["file_name"]) for e in T["IMSRadar"]}))
if "en" in lists: print("en list last regular", lists["en"]["data"]["types"]["IMSRadar"][-1]["file_name"])
last = T["IMSRadar"][-1]["file_name"]; prev = T["IMSRadar"][-6]["file_name"]
show("listed regular, latest: " + last, get(last))
show("same, browser user agent", get(last, "Mozilla/5.0"))
show("listed regular, 25 min earlier: " + prev, get(prev))
for alt in ("_0.png", "_1.png", ".png"): show("unlisted name " + alt, get(re.sub(r"_2\.png$", alt, last)))
show("control, last good 07:45", get("/sites/default/files/ims_data/map_images/IMSRadar4GIS/IMSRadar4GIS_202612310745_0.png"))
show("listed combined, latest: " + T["radar"][-1]["file_name"], get(T["radar"][-1]["file_name"]))
s, h, page = get("/he/RadarSatellite", "Mozilla/5.0"); print("official page", s, h.get("Content-Type"), len(page))
page = page.decode("utf8", "replace")
print("  title", re.findall(r"<title>(.*?)</title>", page, re.S)[:1]); print("  hits", sorted(set(re.findall(r"[\w/.-]*(?:adar)[\w/.-]*", page)))[:40])
seen = set()
for src in re.findall(r'<script[^>]+src="([^"]+)"', page):
    if not (src.startswith("/") and not src.startswith("//") or src.startswith(H)): continue
    if len(seen) >= 12: break
    seen.add(src); s, h, b = get(src, "Mozilla/5.0"); t = b.decode("utf8", "replace")
    found = sorted(set(m.group(0) for m in re.finditer(r".{0,90}(?:radar_satellite|IMSRadar|map_images).{0,90}", t)))
    print("  script", src[:110], s, len(b), "matches", len(found)); [print("      ", f) for f in found[:14]]
