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
s, h, b = get("/he/radar_satellite"); T = json.loads(b)["data"]["types"]
for e in T["IMSRadar"][-5:]: show(f"{e['forecast_time']} created {e['created']} id {e['id']} {e['file_name'].split('/')[-1]}", get(e["file_name"]))
e = T["radar"][-1]; show(e["file_name"], get(e["file_name"]))
s, h, page = get("/he/RadarSatellite", "Mozilla/5.0"); page = page.decode("utf8", "replace")
for src in sorted(set(re.findall(r'src="([^"]*(?:radar|config|constant|service|api)[^"]*[.]js[^"]*)"', page)))[:14]:
    s, h, b = get(src, "Mozilla/5.0"); t = b.decode("utf8", "replace")
    print("script", src, s, len(b))
    for m in list(dict.fromkeys(x.strip()[:260] for x in t.splitlines() if re.search(r"radar_satellite|IMSRadar|map_images|file_name|RADAR", x)))[:25]: print("     ", m)
