"""One archive run: save every radar image that is in the IMS list and not yet stored."""
import os
import sys
from datetime import datetime, timedelta, timezone

from . import ims
from .github import GitHub, temporary

# IMS lists the last two hours, so one failed run loses nothing and is not reported.
STALE = timedelta(minutes=110)
NO_PICTURE = "no-picture_"  # name prefix of the note kept for a scan that IMS marked down
STUCK, GAP = "archive-stuck", "archive-gap"


def local(t):
    return t.astimezone(ims.ISRAEL).strftime("%d.%m.%Y %H:%M")


def stored(gh, days, create=False, clean=True):
    """{day: (release, {asset name: asset})} for the days that have a release."""
    out = {}
    for day in days:
        release = gh.release(day, create=create)
        if release:
            assets = {}
            for a in gh.assets(release["id"]):
                if a["state"] == "uploaded":
                    assets[a["name"]] = a
                elif clean:
                    gh.delete_asset(a["id"])  # leftover of an upload that was cut off
            out[day] = (release, assets)
    return out


def newest_stamp(assets, kind):
    prefix = "IMSRadar4GIS_" if kind == "IMSRadar" else "radarComposite_"
    return max((n[len(prefix):][:12] for n in assets if n.startswith(prefix)), default=None)


def run(gh, now, get_list=lambda: ims.fetch(ims.LIST_URL), download=ims.download):
    today = now.astimezone(ims.ISRAEL).date()
    recent = {str(today), str(today - timedelta(days=1))}
    before = stored(gh, sorted(recent))
    known = {name for _, assets in before.values() for name in assets}
    problems, gaps, images = [], [], []

    try:
        images, problems = ims.parse_list(get_list())
    except ims.SourceError as e:
        problems.append(str(e))

    # The list no longer reaches back to our newest image, so scans may be lost.
    for kind, (label, step) in ims.KINDS.items():
        last = newest_stamp(known, kind)
        oldest = min((i.stamp for i in images if i.kind == kind), default=None)
        if last and oldest and ims.to_utc(oldest) - ims.to_utc(last) > timedelta(minutes=step):
            gaps.append(f"{label} radar: {local(ims.to_utc(last))} to {local(ims.to_utc(oldest))}")

    saved, down, cut = 0, {}, 0
    releases = {}
    for img in images:
        if img.asset in known:
            continue
        if img.status != "0":
            down[img.status] = down.get(img.status, 0) + 1
            name = NO_PICTURE + img.asset.rsplit(".", 1)[0] + ".txt"
            data = ims.STATUS.get(img.status, f"status {img.status}").encode()
        else:
            name = img.asset
            try:
                data = download(img)
            except ims.SourceError as e:
                problems.append(f"{img.asset}: {e}")
                continue
        if img.day not in releases:
            releases[img.day] = before.get(img.day) or stored(gh, [img.day], create=True)[img.day]
        release, assets = releases[img.day]
        if name not in assets and name not in known:
            try:
                gh.upload(release["id"], name, f"published {img.created} UTC", data)
            except OSError as e:
                # IMS keeps the image for two hours and the next run tries again. If it
                # goes on, the archive gets stale and that opens an issue.
                if not temporary(e):
                    raise
                problems.append(f"{name}: GitHub did not accept the upload: {e}")
                cut += 1
                if cut == 3:
                    break
                continue
            saved += img.status == "0"
        known.add(name)

    for status, count in down.items():
        problems.append(f"IMS lists {count} regular scans without a picture: {ims.STATUS.get(status, 'status ' + status)}")

    stale = []
    for kind, (label, _) in ims.KINDS.items():
        last = newest_stamp(known, kind)
        if last is None or now - ims.to_utc(last) > STALE:
            stale.append(f"{label} radar: " + (f"last image {local(ims.to_utc(last))}" if last else "no images"))
    report(gh, stale, gaps, problems)
    return saved, stale, gaps, problems


def report(gh, stale, gaps, problems):
    """One open issue while the archive is stuck, and one per possible gap."""
    detail = "\n".join(f"- {p}" for p in problems[:20]) or "- none"
    open_now = gh.open_issues(STUCK)
    if stale and not open_now:
        gh.open_issue("Radar collection is stuck", "\n".join(f"- {s}" for s in stale) + f"\n\nProblems in this run:\n{detail}", STUCK)
    elif not stale:
        for issue in open_now:
            gh.close_issue(issue["number"], "Collection is working again.")
    # While IMS keeps publishing broken files the same gap only grows, so it is
    # reported once, by where it starts.
    known = "\n".join(i["body"] or "" for i in gh.open_issues(GAP)) if gaps else ""
    gaps = [g for g in gaps if g.split(" to ")[0] not in known]
    if gaps:
        gh.open_issue("Possible gap in the radar archive", "\n".join(f"- {g}" for g in gaps), GAP)


def main():
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    try:
        saved, stale, gaps, problems = run(gh, datetime.now(timezone.utc))
    except OSError as e:
        if not temporary(e):
            raise
        # The next run catches up. If it cannot, it reports the gap.
        print(f"GitHub is not answering, left for the next run: {e}")
        return
    lines = [f"Saved {saved} new images."] + stale + gaps + problems
    print("\n".join(lines))
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(f"- {x}" for x in lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
