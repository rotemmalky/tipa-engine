"""Read-only client for the public radar list of the Israel Meteorological Service."""
import json
import re
import struct
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HOST = "https://ims.gov.il"
LIST_URL = HOST + "/he/radar_satellite"
ISRAEL = ZoneInfo("Asia/Jerusalem")
MAX_BYTES = 5_000_000

# key in the list -> (name for people, minutes between scans)
KINDS = {"IMSRadar": ("רגיל", 5), "radar": ("משולב", 10)}

# The path comes from the network, so only the exact known shape is accepted.
PATH = re.compile(
    r"^/sites/default/files/ims_data/map_images/(?:IMSRadar4GIS|radarComposite)/"
    r"((?:IMSRadar4GIS|radarComposite)_(\d{12})(?:_\d+)?)\.(png|gif)$"
)


class SourceError(Exception):
    pass


@dataclass(frozen=True)
class Image:
    kind: str
    path: str
    stem: str
    stamp: str  # scan time as written in the file name, Israel local time
    ext: str
    id: int
    created: str  # when IMS published it, UTC

    @property
    def asset(self):
        # The id keeps names unique when the clock goes back in autumn.
        return f"{self.stem}__{self.id}.{self.ext}"

    @property
    def day(self):
        return f"{self.stamp[:4]}-{self.stamp[4:6]}-{self.stamp[6:8]}"


def to_utc(stamp):
    return datetime.strptime(stamp, "%Y%m%d%H%M").replace(tzinfo=ISRAEL).astimezone(timezone.utc)


def parse_list(raw):
    """Return (images, problems). One bad entry never blocks the others."""
    try:
        types = json.loads(raw)["data"]["types"]
        lists = {kind: types.get(kind) or [] for kind in KINDS}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise SourceError(f"the radar list has an unknown format: {e!r}") from e
    images, problems = {}, []
    for kind, entries in lists.items():
        for entry in entries:
            try:
                m = PATH.match(entry["file_name"])
                if not m:
                    raise ValueError(f"unexpected path {entry['file_name']!r}")
                to_utc(m[2])
                img = Image(kind, m[0], m[1], m[2], m[3], int(entry["id"]), str(entry.get("created", "")))
                images[img.asset] = img
            except (KeyError, TypeError, ValueError) as e:
                problems.append(f"{kind}: {e}")
    return sorted(images.values(), key=lambda i: (i.stamp, i.kind)), problems


def check_image(data, ext):
    """Raise SourceError unless data is one complete PNG or GIF file."""
    if ext == "gif":
        if data[:6] not in (b"GIF87a", b"GIF89a") or data[-1:] != b"\x3b":
            raise SourceError("broken or truncated GIF")
        return
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SourceError("not a PNG")
    pos = 8
    while pos + 12 <= len(data):
        size, name = struct.unpack(">I4s", data[pos : pos + 8])
        end = pos + 12 + size
        if end > len(data):
            break
        if zlib.crc32(data[pos + 4 : end - 4]) != struct.unpack(">I", data[end - 4 : end])[0]:
            raise SourceError("PNG checksum mismatch")
        if name == b"IEND":
            return
        pos = end
    raise SourceError("truncated PNG")


def fetch(url, tries=3, wait=5):
    error = None
    for attempt in range(tries):
        if attempt:
            time.sleep(wait * attempt)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "radar-archive/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise SourceError("response too large")
            return data
        except (OSError, SourceError) as e:  # URLError and timeouts are OSError
            error = e
    raise SourceError(f"{url}: {error}")


def download(img):
    data = fetch(HOST + img.path)
    check_image(data, img.ext)
    return data


def missing_scans(stamps, step, start, end):
    """Scan times between start and end (aware datetimes) that have no image."""
    have = {to_utc(s) for s in stamps}
    t = datetime.fromtimestamp(-(-start.timestamp() // (step * 60)) * step * 60, timezone.utc)
    out = []
    while t <= end:
        if t not in have:
            out.append(t)
        t += timedelta(minutes=step)
    return out
