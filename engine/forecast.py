"""Forecast the next hour of rain from the last radar pictures."""
import cv2
import numpy as np

from . import radar
from .amount import correct

STEPS = 12  # of 5 minutes
WET = 0.1  # mm/h
NO_DATA = 255
_RADAR = 32.007, 34.814  # Bet Dagan
_RANGE_KM = 280


def out_of_range():
    """Cells the radar never sees. They must be shown as unknown, not as dry."""
    row, col = radar.cell(*_RADAR)
    y, x = np.mgrid[:radar.SIZE, :radar.SIZE]
    km_x = np.cos(np.radians(_RADAR[0])) * 111.32 * (radar.EAST - radar.WEST) / radar.SIZE
    # Web Mercator keeps shapes, so a cell is as tall as it is wide.
    km_y = km_x * (_merc(radar.NORTH) - _merc(radar.SOUTH)) / np.radians(radar.EAST - radar.WEST)
    return np.hypot((y - row) * km_y, (x - col) * km_x) > _RANGE_KM


def _merc(lat):
    return np.arcsinh(np.tan(np.radians(lat)))


def dbz(mm):
    return np.where(mm >= 0.05, 10 * np.log10(200 * np.maximum(mm, 0.05) ** 1.6), 0).astype(np.float32)


def advect(frames):
    """Move the last picture along the motion of the last four. (steps, rows, cols) in mm/h."""
    from pysteps import extrapolation, motion
    if frames[-1].max() < WET:
        return np.zeros((STEPS, *frames[-1].shape), np.float32)
    flow = motion.get_method("LK")(dbz(frames[-4:]), verbose=False)
    moved = extrapolation.get_method("semilagrangian")(frames[-1], flow, STEPS)
    return np.nan_to_num(moved).astype(np.float32)


def chance(moved):
    """0..1: the share of rain around each cell, in a circle that grows as the forecast gets less certain."""
    out = np.empty_like(moved)
    for k, field in enumerate(moved):
        size = 2 * round(1 + 0.5 * (k + 1)) + 1
        disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)).astype(np.float32)
        out[k] = cv2.filter2D((field >= WET).astype(np.float32), -1, disc / disc.sum(), borderType=cv2.BORDER_CONSTANT)
    return np.clip(out, 0, 1)


def encode(mm):
    """mm/h -> one byte: 0 is dry, else 0.1 * 10 ** ((b - 1) / 40)."""
    b = np.rint(40 * np.log10(np.maximum(mm, WET) / WET)) + 1
    return np.where(mm < WET, 0, np.minimum(b, 254)).astype(np.uint8)


def half(x):
    """576 -> 288 cells, by averaging."""
    n = radar.SIZE // 2
    return x.reshape(*x.shape[:-2], n, 2, n, 2).mean((-3, -1))


def layers(frames):
    """(forecast, map) byte arrays as the app reads them; see the README."""
    moved = advect(frames)
    p = np.concatenate([(frames[-1:] >= WET).astype(np.float32), chance(moved)])
    mm = np.concatenate([frames[-1:], moved])
    small_p, small_mm = half(p), half(mm)
    # Where rain is likely but the moved picture is dry, use the light rain around it.
    small_mm = np.where((small_p >= 0.4) & (small_mm < WET), WET, small_mm)
    away = out_of_range()
    grid = np.stack([np.rint(100 * small_p).astype(np.uint8), encode(correct(small_mm))])
    grid[..., half(away.astype(np.float32)) > 0.5] = NO_DATA
    pictures = encode(correct(np.concatenate([frames[-7:], moved])))
    pictures[:, away] = NO_DATA
    return grid, pictures
