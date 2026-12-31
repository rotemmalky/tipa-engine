"""Read the combined radar picture, for when the regular one is down.

It is good enough to show where it rained some 20 minutes ago, not to forecast or to alert: it comes every 10 minutes,
is published about 11 minutes late, hides light rain and sometimes shows interference as rain.
"""
import numpy as np

from . import radar
from .amount import uncorrect

PIXELS, KM = 1122, 0.5  # of the picture, which is centred on the radar and keeps distance and direction from it
RADAR = 32.007, 34.814
EARTH = 6371.0
NORTH_KM = 2.4  # the picture lies this much too far south
AGE = 10  # minutes: the rain it shows is this much older than the time in its name
# The scale says mm/h, but the values fit the regular radar and the gauges only as mm in 10 minutes.
PER_HOUR = 6
REACH = 10  # cells that rain can move between two pictures
SHARE = 0.5


def _where():
    """First row and column of the 2 x 2 pixels under every cell."""
    at = (np.arange(radar.SIZE) + 0.5) / radar.SIZE
    merc = lambda lat: np.arcsinh(np.tan(np.radians(lat)))
    lat = np.arctan(np.sinh(merc(radar.NORTH) + (merc(radar.SOUTH) - merc(radar.NORTH)) * at))[:, None]
    lat0, lon0 = np.radians(RADAR)
    d = np.radians(radar.WEST + (radar.EAST - radar.WEST) * at)[None] - lon0
    c = np.arccos(np.clip(np.sin(lat0) * np.sin(lat) + np.cos(lat0) * np.cos(lat) * np.cos(d), -1, 1))
    k = EARTH * c / np.maximum(np.sin(c), 1e-9) / KM
    x = k * np.cos(lat) * np.sin(d)
    y = k * (np.cos(lat0) * np.sin(lat) - np.sin(lat0) * np.cos(lat) * np.cos(d)) - NORTH_KM / KM
    return np.floor(PIXELS / 2 - y + 0.5).astype(int) - 1, np.floor(PIXELS / 2 + x + 0.5).astype(int) - 1


def to_grid(mm):
    """Decoded picture (radar.decode) -> cells like those of the regular radar, in its units."""
    if mm.shape != (PIXELS, PIXELS):
        raise ValueError(f"unexpected picture size {mm.shape}")
    row, col = _where()
    ok = (row >= 0) & (col >= 0) & (row < PIXELS - 1) & (col < PIXELS - 1)
    row, col, a = np.where(ok, row, 0), np.where(ok, col, 0), mm.astype(float)
    mean = (a[row, col] + a[row, col + 1] + a[row + 1, col] + a[row + 1, col + 1]) / 4
    return uncorrect(np.where(ok, mean * PER_HOUR, 0).astype(np.float32))


def clean(now, before):
    """Drop rain that came from nowhere: patches mostly far from any rain in the picture 10 minutes earlier.

    Both are bytes (radar.encode). This removes the long spokes that interference draws.
    """
    n = radar.SIZE
    wet = np.pad(before > 0, REACH)
    near = np.zeros((n, n), bool)
    for dy in range(-REACH, REACH + 1):
        w = int((REACH * REACH - dy * dy) ** 0.5)
        run = np.pad(wet[REACH + dy:REACH + dy + n].cumsum(1), ((0, 0), (1, 0)))
        near |= run[:, REACH + w + 1:][:, :n] > run[:, REACH - w:][:, :n]
    out, todo = now.copy(), now > 0
    for start in np.argwhere(todo):
        if not todo[tuple(start)]:
            continue
        todo[tuple(start)] = False
        patch = [tuple(start)]
        for y, x in patch:
            for i in range(max(0, y - 1), min(n, y + 2)):
                for j in range(max(0, x - 1), min(n, x + 2)):
                    if todo[i, j]:
                        todo[i, j] = False
                        patch.append((i, j))
        rows, cols = zip(*patch)
        if near[rows, cols].mean() < SHARE:
            out[rows, cols] = 0
    return out
