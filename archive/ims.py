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
KINDS = {"IMSRadar": ("regular", 5), "radar": ("combined", 10)}

# The path comes from the network, so only the exact known shape is accepted.
PATH = re.compile(
    r"^/sites/default/files/ims_data/map_images/(?:IMSRadar4GIS|radarComposite)/"
    r"((?:IMSRadar4GIS|radarComposite)_(\d{12})(?:_\d+)?)\.(png|gif)$"
)


# IMS writes the radar's status as the last digit of a regular image's name.
# Only 0 is a picture. The words are those of the official radar page.
STATUS = {"1": "no significant weather", "2": "down for maintenance", "3": "down, technical fault"}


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
    def status(self):
        parts = self.stem.split("_")
        return parts[2] if len(parts) > 2 else "0"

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


def check_image(data):
    """Raise SourceError unless data holds one complete PNG or GIF image.

    The content decides, not the file extension.
    """
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return check_png(data)
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return check_gif(data)
    except (IndexError, struct.error):
        raise SourceError(f"truncated image, {describe(data)}") from None
    raise SourceError(f"not a PNG or GIF, {describe(data)}")


def describe(data):
    return f"{len(data)} bytes, starts {data[:16].hex()}, ends {data[-16:].hex()}"


def check_png(data):
    pos = 8
    while True:
        size, name = struct.unpack_from(">I4s", data, pos)
        end = pos + 12 + size
        (crc,) = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(data[pos + 4 : end - 4]) != crc:
            raise SourceError(f"PNG checksum mismatch, {describe(data)}")
        if name == b"IEND":
            return
        pos = end


def check_gif(data):
    """Walk the blocks up to the trailer. Bytes after the trailer are allowed."""
    def table(flags):
        return 3 << ((flags & 7) + 1) if flags & 0x80 else 0

    def skip_sub_blocks(pos):
        while data[pos]:
            pos += data[pos] + 1
        return pos + 1

    pos, frames = 13 + table(data[10]), 0
    while True:
        block = data[pos]
        if block == 0x3B:
            if not frames:
                raise SourceError(f"GIF without an image, {describe(data)}")
            return
        if block == 0x21:
            pos = skip_sub_blocks(pos + 2)
        elif block == 0x2C:
            pos = skip_sub_blocks(pos + 10 + table(data[pos + 9]) + 1)
            frames += 1
        else:
            raise SourceError(f"broken GIF at byte {pos}, {describe(data)}")


def fetch(url, tries=4, wait=2):
    error = None
    for attempt in range(tries):
        if attempt:
            time.sleep(wait * attempt)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "radar-archive/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise SourceError("response too large")
            return data
        except (OSError, SourceError) as e:  # URLError and timeouts are OSError
            error = e
    raise SourceError(f"{url}: {error}")


def download(img):
    data = fetch(HOST + img.path)
    check_image(data)
    return data


def missing_scans(stamps, step, start, end):
    """Scan times between start and end (aware datetimes) that have no image."""
    have = {s if isinstance(s, datetime) else to_utc(s) for s in stamps}
    t = datetime.fromtimestamp(-(-start.timestamp() // (step * 60)) * step * 60, timezone.utc)
    out = []
    while t <= end:
        if t not in have:
            out.append(t)
        t += timedelta(minutes=step)
    return out
