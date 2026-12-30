"""Forecast the next hour of rain from the last radar pictures."""
import numpy as np

from . import motion, radar
from .amount import correct

STEPS = 12  # of 5 minutes
PAST = 7  # pictures, the last one included
WET = 0.1  # mm/h
NO_DATA = 255
_RADAR = 32.007, 34.814  # Bet Dagan
_RANGE_KM = 280


def out_of_range():
    """Cells the radar never sees. They must be shown as unknown, not as dry."""
    row, col = radar.cell(*_RADAR)
    y, x = np.mgrid[:radar.SIZE, :radar.SIZE]
    # Web Mercator keeps shapes, but a cell is not exactly as tall as it is wide.
    merc = lambda lat: np.arcsinh(np.tan(np.radians(lat)))
    km_x = np.cos(np.radians(_RADAR[0])) * 111.32 * (radar.EAST - radar.WEST) / radar.SIZE
    km_y = km_x * (merc(radar.NORTH) - merc(radar.SOUTH)) / np.radians(radar.EAST - radar.WEST)
    return np.hypot((y - row) * km_y, (x - col) * km_x) > _RANGE_KM


def chance(moved):
    """0..1: the share of rain around each cell, in a circle that grows as the forecast gets less certain."""
    out = np.empty(moved.shape, np.float32)
    n = moved.shape[-1]
    for k, field in enumerate(moved):
        r = 1.5 + 0.5 * k
        reach = int(r)
        wet = np.pad(field >= WET, reach).astype(float)
        run = np.pad(wet.cumsum(1), ((0, 0), (1, 0)))
        total, cells = np.zeros((n, n)), 0
        for dy in range(-reach, reach + 1):
            half_width = int((r * r - dy * dy) ** 0.5)
            row = run[reach + dy:reach + dy + n]
            left = reach - half_width
            total += row[:, left + 2 * half_width + 1:][:, :n] - row[:, left:][:, :n]
            cells += 2 * half_width + 1
        out[k] = total / cells
    return out


def half(x):
    """576 -> 288 cells, by averaging."""
    n = radar.SIZE // 2
    return x.reshape(*x.shape[:-2], n, 2, n, 2).mean((-3, -1))


def layers(slots):
    """(forecast, map) byte arrays as the app reads them; see the README.

    slots: PAST pictures as bytes (radar.encode), 5 minutes apart, oldest first, None where one is missing.
    """
    n = radar.SIZE
    mm = [None if s is None else radar.value(s) for s in slots]
    now = mm[-1][None]
    v = motion.flow(mm)
    known = STEPS if v is not None else 0
    moved = motion.carry(now[0], v, STEPS) if known else np.zeros((STEPS, n, n), np.float32)
    small_p = half(np.concatenate([(now >= WET).astype(np.float32), chance(moved)]))
    small_mm = half(np.concatenate([now, moved]))
    # Where rain is likely but the moved picture is dry, use the light rain around it.
    small_mm = np.where((small_p >= 0.4) & (small_mm < WET), WET, small_mm)
    away = out_of_range()
    grid = np.stack([np.rint(100 * small_p).astype(np.uint8), radar.encode(correct(small_mm))])
    grid[..., half(away.astype(np.float32)) > 0.5] = NO_DATA
    grid[:, 1 + known:] = NO_DATA
    maps = np.full((PAST + STEPS, n, n), NO_DATA, np.uint8)
    for k, picture in enumerate([*mm, *moved[:known]]):
        if picture is not None:
            maps[k] = radar.encode(correct(picture))
    maps[:, away] = NO_DATA
    return grid, maps
