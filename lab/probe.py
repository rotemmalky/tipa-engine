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
B = "/themes/imst/app/shared/radar-satellite/radar-satellite"
page = get("/he/RadarSatellite", "Mozilla/5.0")[2].decode("utf8", "replace")
js = "".join(get(B + f, "Mozilla/5.0")[2].decode("utf8", "replace") for f in (".controller.js",))
urls = sorted(set(re.findall(r"[\w/.-]+[.]html", page + js))); print("templates", urls)
print("lang bits", [m for m in re.findall(r"radar[\w.]*status[\w.]*", page + js)][:20])
for u in [u for u in urls if "adar" in u][:5]:
    u = u if u.startswith("/") else "/" + u
    s, h, b = get(u, "Mozilla/5.0"); t = b.decode("utf8", "replace"); print(u, s, len(b))
    for m in re.finditer(r"status", t): print("   ", re.sub(r"\s+", " ", t[max(0, m.start()-120):m.end()+300]))
for m in re.finditer(r"no_data_status|get_message|status_message|return ims.radar_status", js): print("js:", re.sub(r"\s+", " ", js[max(0, m.start()-700):m.end()+300])); break
j = json.loads(get("/he/radar_satellite_frames/radar")[2])["data"]["products"]
for k, v in j.items(): print(k, len(v), "forecast frames:", sum(bool(f.get("forecast")) for f in v), "statuses", sorted({str(f.get("status")) for f in v}), "last", v[-1])
for lang in ("he",):
    s, h, b = get(f"/{lang}/radar_status"); print("radar_status", s, b[:300].decode("utf8", "replace"))
for w in ("אין נתוני", "תקלה", "תחזוקה", "אינו פעיל", "לא זמין", "אין משקעים", "גשם משמעותי"):
    for m in list(re.finditer(w, page))[:3]: print("text", w, "|", re.sub(r"\s+", " ", page[max(0, m.start()-160):m.end()+160]))
