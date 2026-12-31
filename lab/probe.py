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
s, h, page = get("/he/RadarSatellite", "Mozilla/5.0"); page = page.decode("utf8", "replace")
for m in re.finditer(r"(?:item_status|radar_status)", page): print("page:", re.sub(r"\s+", " ", page[max(0, m.start()-150):m.end()+350]))
for f in ("controller", "events"):
    t = get(f"/themes/imst/app/shared/radar-satellite/radar-satellite.{f}.js", "Mozilla/5.0")[2].decode("utf8", "replace").splitlines()
    for i, x in enumerate(t):
        if re.search(r"item_status = |radar_status|radar_satellite_tabs|radar_satellite_frames|is_active", x): print(f, i, "|", " ".join(y.strip() for y in t[max(0, i-2):i+6])[:420])
for path in ("/he/radar_satellite_tabs", "/he/radar_satellite_frames/radar"):
    s, h, b = get(path); print(path, s, h.get("Content-Type"), len(b), b[:500].decode("utf8", "replace"))
    fs = re.findall(r"IMSRadar4GIS_[\w.]+", b.decode("utf8", "replace")); print("   regular files:", len(fs), fs[-4:])
s, h, b = get("/he/radar_satellite"); T = json.loads(b)["data"]["types"]
print("json tail", [(e["file_name"].split("/")[-1], e["created"]) for e in T["IMSRadar"][-4:]], T["radar"][-1]["file_name"][-16:])
