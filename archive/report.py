"""Continuity check: python -m archive.report 48

Fails only when an image that IMS published is missing from the archive, or when
there is no proof that it was never published. The rest is listed for information.
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone

from . import ims
from .collect import NO_PICTURE, local, stored
from .github import GitHub

FIRST = ims.to_utc("202612300835")  # the first image of the archive
# IMS keeps about two hours in its list, so a recent image is late, not lost.
STILL_LISTED = timedelta(minutes=90)
# Outages seen in the IMS list itself, from before collection kept a note of each one.
OUTAGES = [("IMSRadar", ims.to_utc("202612310750"), ims.to_utc("202612311345"))]

ASSET = re.compile(rf"^({NO_PICTURE})?(IMSRadar4GIS|radarComposite)_(\d{{12}})(?:_\d+)?__(\d+)\.\w+$")
KIND = {"IMSRadar4GIS": "IMSRadar", "radarComposite": "radar"}


def check(names, start, end, now):
    """{kind: (images in the window, {"lost" | "late" | "unpublished": [scan times]})}"""
    images, notes, ids = {k: {} for k in ims.KINDS}, set(), set()
    for name in names:
        if m := ASSET.match(name):
            kind, t, number = KIND[m[2]], ims.to_utc(m[3]), int(m[4])
            ids.add(number)
            if m[1]:
                notes.add((kind, t))
            else:
                images[kind].setdefault(t, number)

    def reason(kind, t):
        have = images[kind]
        if (kind, t) in notes or any(k == kind and a <= t <= b for k, a, b in OUTAGES):
            return "unpublished"
        # IMS numbers all its radar images in one sequence. If no number is missing
        # around a scan, nothing was published for it.
        before = have.get(max((x for x in have if x < t), default=None))
        after = have.get(min((x for x in have if x > t), default=None))
        if before and after and before < after and ids.issuperset(range(before, after)):
            return "unpublished"
        if now - t < STILL_LISTED:
            return "late"
        return "lost"

    out = {}
    for kind, (_, step) in ims.KINDS.items():
        found = {"lost": [], "late": [], "unpublished": []}
        for t in ims.missing_scans(images[kind], step, max(start, FIRST), end):
            found[reason(kind, t)].append(t)
        out[kind] = (sum(start <= t <= end for t in images[kind]), found)
    return out


def spans(times, step):
    """Join consecutive scans, so that a long outage is one line."""
    out = []
    for t in times:
        if out and t - out[-1][1] == timedelta(minutes=step):
            out[-1][1] = t
        else:
            out.append([t, t])
    return [local(a) if a == b else f"{local(a)} to {local(b)}" for a, b in out]


TEXT = {"lost": "LOST, published by IMS or not proven otherwise", "late": "not collected yet, still in the IMS list",
        "unpublished": "never published by IMS"}


def main():
    hours = int(sys.argv[1]) if len(sys.argv) > 1 else 48
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    # One more day back, so that a scan just after midnight still has one before it.
    first, last = (t.astimezone(ims.ISRAEL).date() for t in (start - timedelta(days=1), now))
    days = [str(first + timedelta(days=n)) for n in range((last - first).days + 1)]
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    names = [n for _, assets in stored(gh, days, clean=False).values() for n in assets]
    lines, lost = [], 0
    for kind, (count, found) in check(names, start, now, now).items():
        label, step = ims.KINDS[kind]
        lost += len(found["lost"])
        lines.append(f"{label}: {count} images, {len(found['lost'])} lost")
        for why, times in found.items():
            if times:
                lines.append(f"  {len(times)} {TEXT[why]}:")
                lines += [f"    {s}" for s in spans(times, step)]
    print("\n".join(lines))
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            f.write("```\n" + "\n".join(lines) + "\n```\n")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
