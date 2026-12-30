"""Continuity check: python -m archive.report 48  ->  scans missing in the last 48 hours."""
import os
import sys
from datetime import datetime, timedelta, timezone

from . import ims
from .collect import local, stored
from .github import GitHub

GRACE = timedelta(minutes=30)  # an image can still be on its way


def main():
    hours = int(sys.argv[1]) if len(sys.argv) > 1 else 48
    end = datetime.now(timezone.utc) - GRACE
    start = end - timedelta(hours=hours)
    first, last = (t.astimezone(ims.ISRAEL).date() for t in (start, end))
    days = [str(first + timedelta(days=n)) for n in range((last - first).days + 1)]
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    names = [n for _, assets in stored(gh, days, clean=False).values() for n in assets]
    total = 0
    for prefix, kind in (("IMSRadar4GIS_", "IMSRadar"), ("radarComposite_", "radar")):
        label, step = ims.KINDS[kind]
        stamps = [n[len(prefix):][:12] for n in names if n.startswith(prefix)]
        missing = ims.missing_scans(stamps, step, start, end)
        total += len(missing)
        print(f"{label}: {len(stamps)} images, {len(missing)} missing")
        for t in missing:
            print("  ", local(t))
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
