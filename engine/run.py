"""Watch the IMS list and publish a forecast for every new radar picture."""
import argparse
import gzip
import json
import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np

from archive import ims
from archive.github import GitHub

from . import forecast, radar

TAG = "live"
KEEP = 4  # older forecasts stay for a while, for phones that already read latest.json
# Shown in the app, so it is in Hebrew.
CREDIT = ("נתוני המכ\"ם: השירות המטאורולוגי הישראלי (ims.gov.il). השירות המטאורולוגי אינו אחראי למידע "
          "ואינו צד לפרסום. התחזית היא עיבוד של הנתונים ואינה תחזית רשמית.")
BODY = ("Rain forecast for the next hour, replaced with every new radar image. Read latest.json first. "
        "Radar data: Israel Meteorological Service (ims.gov.il). The IMS is not responsible for this information "
        "and is not a party to its publication.")
STEP = timedelta(minutes=5)
_seen = {}


def pictures():
    """(time, frames): the newest regular pictures, oldest first and evenly spaced."""
    images, _ = ims.parse_list(ims.fetch(ims.LIST_URL))
    at = {ims.to_utc(i.stamp): i for i in images if i.kind == "IMSRadar"}
    if not at:
        raise ims.SourceError("no regular radar pictures in the list")
    newest = max(at)
    frames = []
    for k in range(6, -1, -1):
        # A missing scan is filled with the one before it.
        t = max((t for t in at if t <= newest - k * STEP), default=min(at))
        if t not in _seen:
            _seen[t] = radar.to_grid(radar.decode(ims.download(at[t])))
        frames.append(_seen[t])
    for t in [t for t in _seen if t < newest - 12 * STEP]:
        del _seen[t]
    return newest, np.stack(frames)


def build(when, frames):
    """{file name: bytes}. latest.json comes last, so it never points at a missing file."""
    grid, maps = forecast.layers(frames)
    stamp = when.strftime("%Y%m%dT%H%MZ")
    files = {f"forecast-{stamp}.bin.gz": gzip.compress(grid.tobytes(), 9, mtime=0),
             f"map-{stamp}.bin.gz": gzip.compress(maps.tobytes(), 9, mtime=0)}
    one, two = files
    iso = "%Y-%m-%dT%H:%M:%SZ"
    files["latest.json"] = json.dumps({
        "schema": 1, "radar_time": when.strftime(iso), "made_at": datetime.now(timezone.utc).strftime(iso),
        "source": "advection", "step_min": 5,
        "north": radar.NORTH, "south": radar.SOUTH, "west": radar.WEST, "east": radar.EAST,
        "forecast": one, "map": two, "credit": CREDIT,
    }, ensure_ascii=False).encode()
    return files


def live_release(gh):
    for r in gh.call("GET", "/releases?per_page=100"):
        if r["tag_name"] == TAG:
            return r["id"]
    return gh.call("POST", "/releases", {
        "tag_name": TAG, "name": "Latest forecast", "body": BODY, "prerelease": True, "make_latest": "false"})["id"]


def publish(gh, release, files):
    before = {a["name"]: a["id"] for a in gh.assets(release)}
    for name, data in files.items():
        if name in before:
            gh.delete_asset(before.pop(name))
        gh.upload(release, name, "", data)
    for kind in ("forecast-", "map-"):
        for name in sorted(n for n in before if n.startswith(kind))[: -KEEP or None]:
            gh.delete_asset(before[name])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--minutes", type=float, default=0, help="keep watching this long")
    p.add_argument("--out", help="write the files to a folder instead of publishing")
    a = p.parse_args()
    gh = None if a.out else GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    release = gh and live_release(gh)
    end, last, failures = time.time() + 60 * a.minutes, None, 0
    while True:
        try:
            when, frames = pictures()
            if when != last:
                files = build(when, frames)
                if a.out:
                    os.makedirs(a.out, exist_ok=True)
                    for name, data in files.items():
                        with open(os.path.join(a.out, name), "wb") as f:
                            f.write(data)
                else:
                    publish(gh, release, files)
                last, failures = when, 0
                late = (datetime.now(timezone.utc) - when).total_seconds() / 60
                print(f"{when:%H:%M}Z published {late:.1f} minutes after the scan,",
                      {n: len(d) for n, d in files.items()}, flush=True)
        except (OSError, ims.SourceError) as e:
            failures += 1
            print("failed:", repr(e), flush=True)
            if failures >= 10 or not a.minutes:
                raise
        if time.time() >= end:
            return
        # In dry weather a new picture can wait a little.
        time.sleep(120 if last and frames[-1].max() < forecast.WET else 30)


if __name__ == "__main__":
    main()
