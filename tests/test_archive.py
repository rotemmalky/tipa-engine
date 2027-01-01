import json
import struct
import urllib.error
import zlib
from datetime import datetime, timedelta, timezone

import pytest

from archive import collect, github, ims, report

NOW = datetime(2026, 12, 29, 8, 42, tzinfo=timezone.utc)


def png():
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"x" * 13) + chunk(b"IEND", b"")


def listing(regular=(), combined=()):
    base = "/sites/default/files/ims_data/map_images/"
    def entry(path, n):
        return {"id": str(n), "file_name": base + path, "created": "2026-12-29 08:40:00"}
    return json.dumps({"data": {"types": {
        "IMSRadar": [entry(f"IMSRadar4GIS/IMSRadar4GIS_{s}_0.png", 100 + i) for i, s in enumerate(regular)],
        "radar": [entry(f"radarComposite/radarComposite_{s}.gif", 200 + i) for i, s in enumerate(combined)],
    }}}).encode()


class FakeGitHub:
    def __init__(self):
        self.days, self.issues, self.closed, self.deleted = {}, [], [], []

    def release(self, day, create=False):
        if create:
            self.days.setdefault(day, [])
        return {"id": day} if day in self.days else None

    def assets(self, rid):
        return list(self.days[rid])

    def delete_asset(self, aid):
        self.deleted.append(aid)

    def upload(self, rid, name, label, data):
        assert name not in [a["name"] for a in self.days[rid]]
        self.days[rid].append({"id": name, "name": name, "state": "uploaded"})

    def open_issues(self, label):
        return [i for i in self.issues if i["label"] == label and i["number"] not in self.closed]

    def open_issue(self, title, body, label):
        self.issues.append({"number": len(self.issues) + 1, "label": label, "body": body})

    def close_issue(self, number, comment):
        self.closed.append(number)


def go(gh, raw, now=NOW, download=lambda i: b""):
    return collect.run(gh, now, lambda: raw, download)


FULL = listing(["202612291025", "202612291030", "202612291035"], ["202612291020", "202612291030"])


def test_saves_everything_then_nothing():
    gh = FakeGitHub()
    assert go(gh, FULL) == (5, [], [], [])
    assert go(gh, FULL)[0] == 0
    assert "IMSRadar4GIS_202612291035_0__102.png" in [a["name"] for a in gh.days["2026-12-29"]]


def test_failed_download_is_retried_next_run():
    gh = FakeGitHub()
    def flaky(img):
        if img.id == 101:
            raise ims.SourceError("timeout")
        return b""
    saved, _, _, problems = go(gh, FULL, download=flaky)
    assert (saved, len(problems)) == (4, 1)
    assert go(gh, FULL)[0] == 1


def test_midnight_splits_days():
    gh = FakeGitHub()
    go(gh, listing(["202612282355", "202612290000"]), datetime(2026, 12, 28, 22, 5, tzinfo=timezone.utc))
    assert sorted(gh.days) == ["2026-12-28", "2026-12-29"]


def test_cut_off_upload_is_removed_and_saved_again():
    gh = FakeGitHub()
    gh.days["2026-12-29"] = [{"id": 7, "name": "IMSRadar4GIS_202612291035_0__102.png", "state": "starter"}]
    gh.upload = lambda rid, name, *a: gh.days[rid].append({"id": name, "name": name, "state": "uploaded"})
    assert go(gh, FULL)[0] == 5
    assert gh.deleted == [7]


def test_gap_when_list_does_not_reach_last_image():
    gh = FakeGitHub()
    go(gh, FULL)
    later = listing(["202612291300"], ["202612291040"])
    gaps = go(gh, later, NOW + timedelta(hours=2, minutes=20))[2]
    assert len(gaps) == 1 and "regular" in gaps[0]


def test_scans_marked_down_are_not_downloaded():
    gh = FakeGitHub()
    raw = FULL.replace(b"1035_0.png", b"1035_2.png")
    saved, _, _, problems = go(gh, raw)
    assert saved == 4
    assert problems == ["IMS lists 1 regular scans without a picture: down for maintenance"]
    go(gh, raw)  # a second run does not store the note again
    names = [a["name"] for a in gh.days["2026-12-29"]]
    assert "no-picture_IMSRadar4GIS_202612291035_2__102.txt" in names


def test_growing_gap_is_reported_once():
    gh = FakeGitHub()
    go(gh, FULL)
    for hour in (13, 14):
        go(gh, listing([f"20261229{hour}00"], ["202612291040"]), NOW + timedelta(hours=hour - 10),
           download=lambda i: (_ for _ in ()).throw(ims.SourceError("2 bytes")))
    assert len([i for i in gh.issues if i["label"] == collect.GAP]) == 1


def test_one_issue_while_stuck_and_closed_on_recovery():
    gh = FakeGitHub()
    go(gh, FULL)
    late = NOW + timedelta(hours=2)
    go(gh, b"<html>", late)
    go(gh, b"<html>", late)
    assert len(gh.issues) == 1
    go(gh, listing(["202612291040", "202612291240"], ["202612291040", "202612291240"]), late)
    assert gh.closed == [1]


def test_bad_path_is_rejected_but_others_survive():
    raw = json.loads(FULL)
    raw["data"]["types"]["IMSRadar"][0]["file_name"] = "/sites/../../etc/passwd"
    images, problems = ims.parse_list(json.dumps(raw))
    assert (len(images), len(problems)) == (4, 1)


GIF = (b"GIF89a" + bytes([1, 0, 1, 0, 0x80, 0, 0]) + bytes(6)  # header, two-colour table
       + b"\x21\xf9\x04" + bytes(4) + b"\x00"  # extension
       + b"\x2c" + bytes(9) + b"\x02\x02\x44\x01\x00" + b"\x3b")


@pytest.mark.parametrize("data", [png(), GIF, GIF + b"\r\n"])
def test_complete_images_pass(data):
    ims.check_image(data)


@pytest.mark.parametrize("data", [
    b"", b"<html>", png()[:-5], png().replace(b"xx", b"xy", 1), GIF[:-1], GIF[:20], GIF[:19] + b"\x3b"])
def test_broken_images_fail(data):
    with pytest.raises(ims.SourceError):
        ims.check_image(data)


def test_missing_scans():
    start = ims.to_utc("202612291000")
    assert ims.missing_scans(["202612291000", "202612291010"], 5, start, start + timedelta(minutes=10)) == [
        ims.to_utc("202612291005")]


def continuity(names, now="202701021200"):
    now = ims.to_utc(now)
    found = report.check(names, ims.to_utc("202701020955"), ims.to_utc("202701021010"), now)
    return {why: [collect.local(t)[-5:] for t in times] for why, times in found["IMSRadar"][1].items() if times}


def regular(hhmm, number):
    return f"IMSRadar4GIS_20270102{hhmm}_0__{number}.png"


ENDS = [regular("0955", 10), regular("1005", 12), regular("1010", 13)]


def test_scan_without_a_missing_number_was_never_published():
    assert continuity(ENDS + ["radarComposite_202701021000__11.gif"]) == {"unpublished": ["10:00"]}


def test_scan_with_a_missing_number_is_lost():
    assert continuity(ENDS) == {"lost": ["10:00"]}


def test_scan_with_a_no_picture_note_is_not_lost():
    assert continuity(ENDS + ["no-picture_IMSRadar4GIS_202701021000_2__11.txt"]) == {"unpublished": ["10:00"]}


def test_recent_scans_are_late_and_old_ones_lost():
    names = [regular("0955", 10), regular("1000", 11)]
    assert continuity(names, "202701021020") == {"late": ["10:05", "10:10"]}
    assert continuity(names) == {"lost": ["10:05", "10:10"]}


def test_hours_before_the_first_image_do_not_count():
    now = report.FIRST + timedelta(minutes=5)
    lost = report.check([], report.FIRST - timedelta(hours=5), now, now + timedelta(hours=3))["IMSRadar"][1]["lost"]
    assert lost == [report.FIRST, now]


def http_error(code):
    return urllib.error.HTTPError("https://api.github.com", code, "x", {}, None)


@pytest.mark.parametrize("error", [TimeoutError("timed out"), http_error(502)])
def test_upload_that_fails_once_is_left_for_the_next_run(error):
    gh, real = FakeGitHub(), FakeGitHub.upload
    def flaky(rid, name, *a):
        if "1030_0" in name:
            raise error
        real(gh, rid, name, *a)
    gh.upload = flaky
    saved, _, _, problems = go(gh, FULL)
    assert (saved, len(problems)) == (4, 1)
    del gh.upload
    assert go(gh, FULL)[0] == 1


def test_refused_upload_still_fails_the_run():
    gh = FakeGitHub()
    def refuse(*a):
        raise http_error(403)
    gh.upload = refuse
    with pytest.raises(urllib.error.HTTPError):
        go(gh, FULL)


def test_only_reads_are_repeated(monkeypatch):
    calls = []
    def slow(req, timeout):
        calls.append(req.method)
        raise TimeoutError
    monkeypatch.setattr(github.urllib.request, "urlopen", slow)
    monkeypatch.setattr(github.time, "sleep", lambda s: None)
    for method in ("GET", "POST"):
        with pytest.raises(TimeoutError):
            github.GitHub("a/b", "t").call(method, "/x")
    assert calls == ["GET"] * 3 + ["POST"]


@pytest.mark.parametrize("code, fails", [(503, False), (403, True)])
def test_only_a_lasting_github_error_fails_the_run(monkeypatch, code, fails):
    def broken(gh, now):
        raise http_error(code)
    monkeypatch.setattr(collect, "run", broken)
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    if fails:
        with pytest.raises(urllib.error.HTTPError):
            collect.main()
    else:
        assert not collect.main()


def test_one_missed_run_opens_no_issue():
    gh = FakeGitHub()
    go(gh, FULL)
    assert go(gh, b"<html>", NOW + timedelta(minutes=85))[1] == []
    assert gh.issues == []
