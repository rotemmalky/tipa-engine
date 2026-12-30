"""Score a frozen picture, plain advection and IRENE on the radar pictures of the archive.

python lab/compare.py fetch DIR | advect DIR | score DIR SHARD SHARDS | sum DIR
"""
import collections
import glob
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import radar

REPO = "rotemmalky/tipa-engine"
LEADS = 12
WET = 0.1  # mm/h, mean of 3x3 cells


def fetch(out):
    """Latest version of every regular picture, decoded, in one file."""
    def get(url):
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    frames = {}
    for rel in json.loads(get(f"https://api.github.com/repos/{REPO}/releases?per_page=100")):
        page = 1
        while assets := json.loads(get(f"{rel['assets_url']}?per_page=100&page={page}")):
            for a in sorted(assets, key=lambda a: a["id"]):
                if m := re.match(r"IMSRadar4GIS_(\d{12})_0__\d+\.png$", a["name"]):
                    with urllib.request.urlopen(a["browser_download_url"], timeout=30) as r:
                        frames[m[1]] = radar.to_grid(radar.decode(r.read()))
            page += 1
    times = sorted(frames)
    np.savez_compressed(f"{out}/frames.npz", times=times, mm=np.stack([frames[t] for t in times]))
    print(len(times), "pictures", times[0], times[-1])


def load(out):
    z = np.load(f"{out}/frames.npz")
    times = [datetime.strptime(t, "%Y%m%d%H%M") for t in z["times"]]
    at = {t: i for i, t in enumerate(times)}
    step = timedelta(minutes=5)
    origins = [i for i, t in enumerate(times)
               if all(t - k * step in at for k in range(1, 6)) and any(t + k * step in at for k in range(1, LEADS + 1))]
    return z["mm"], times, at, step, origins


def advect(out):
    from pysteps import extrapolation, motion
    mm, _, _, _, origins = load(out)
    flow, move = motion.get_method("LK"), extrapolation.get_method("semilagrangian")
    res = []
    for i in origins:
        dbz = np.where(mm[i - 3:i + 1] > 0.05, 10 * np.log10(200 * np.maximum(mm[i - 3:i + 1], 0.05) ** 1.6), 0)
        res.append(np.nan_to_num(move(mm[i], flow(dbz, verbose=False), LEADS)).astype(np.float16))
    np.savez_compressed(f"{out}/advect.npz", origins=origins, mm=np.stack(res))
    print(len(origins), "forecasts")


def wet(x):
    import cv2
    return cv2.blur(x.astype(np.float32), (3, 3)) >= WET


def score(out, shard, shards):
    from convgru_ensemble import RadarLightningModel
    mm, times, at, step, origins = load(out)
    moved = np.load(f"{out}/advect.npz")["mm"]
    model = RadarLightningModel.from_pretrained("it4lia/irene")
    counts = collections.defaultdict(lambda: [0, 0, 0])
    for n in range(shard, len(origins), shards):
        i = origins[n]
        ens = model.predict(mm[i - 5:i + 1], forecast_steps=LEADS, ensemble_size=10)
        for k in range(LEADS):
            j = at.get(times[i] + (k + 1) * step)
            if j is None:
                continue
            seen = wet(mm[j])
            share = np.mean([wet(e[k]) for e in ens], 0)
            tries = {"frozen": wet(mm[i]), "advection": wet(moved[n][k])}
            tries |= {f"irene {p}%": share >= p / 100 - 0.01 for p in (20, 30, 40, 50, 60, 70, 80)}
            for name, said in tries.items():
                c = counts[f"{times[i]:%Y-%m-%d}|{name}|{(k + 1) * 5}"]
                c[0] += int((said & seen).sum()); c[1] += int((~said & seen).sum()); c[2] += int((said & ~seen).sum())
    json.dump(counts, open(f"{out}/score-{shard}.json", "w"))


def total(out):
    sums = collections.defaultdict(lambda: np.zeros(3))
    for f in glob.glob(f"{out}/**/score-*.json", recursive=True):
        for key, c in json.load(open(f)).items():
            _, name, lead = key.split("|")
            sums[name, int(lead)] += c
    print("caught% / false% / CSI%")
    for name in dict.fromkeys(n for n, _ in sums):
        row = []
        for lead in (5, 10, 15, 20, 30, 40, 50, 60):
            h, m, f = sums[name, lead]
            row.append(f"{100 * h / (h + m or 1):3.0f}/{100 * f / (h + f or 1):3.0f}/{100 * h / (h + m + f or 1):3.0f}")
        print(f"{name:10}", "  ".join(row))


if __name__ == "__main__":
    {"fetch": fetch, "advect": advect, "sum": total,
     "score": lambda d, a, b: score(d, int(a), int(b))}[sys.argv[1]](*sys.argv[2:])
