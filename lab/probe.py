"""One-off: find the colour scale and map bounds that IMS uses for its radar images."""
import json
import re
import urllib.request
from urllib.parse import urljoin

HOST = "https://ims.gov.il"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "radar-archive/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(8_000_000)


def trim(x, n=2):
    if isinstance(x, dict):
        return {k: trim(v) for k, v in x.items()}
    if isinstance(x, list):
        return [trim(v) for v in x[:n]] + ([f"... {len(x)} items"] if len(x) > n else [])
    return x


print(json.dumps(trim(json.loads(get(HOST + "/he/radar_satellite"))), ensure_ascii=False, indent=1)[:12000])
page = get(HOST + "/he/RadarSatellite").decode("utf-8", "replace")
print("page", len(page))
for m in re.finditer(r"(?i)[^\n]{0,200}(legend|mm/h|dbz|bounds)[^\n]{0,300}", page):
    print("PAGE:", m[0][:500])
scripts = {urljoin(HOST, s) for s in re.findall(r'<script[^>]+src="([^"]+)"', page)}
for url in sorted(s for s in scripts if s.startswith(HOST)):
    try:
        js = get(url).decode("utf-8", "replace")
    except OSError as e:
        print(url, e)
        continue
    print("JS", url, len(js))
    for m in re.finditer(r"(?i).{0,250}(imsradar|radar4gis|radarcomposite|imageoverlay|latlngbounds|legend_?radar|radar_?legend).{0,350}", js):
        print("  >>", m[0])
