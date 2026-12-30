"""Turn the IMS radar pictures into rain rate in mm/h on a 1 km grid."""
import io
from functools import lru_cache

import numpy as np
from PIL import Image

# Corners of the regular radar picture in degrees. Rows are evenly spaced in Web Mercator.
NORTH, SOUTH, WEST, EAST = 34.5318966, 29.4468657, 31.7662932, 37.8648132
SIZE = 576  # about 1 km per cell

# Official colour scale, published in the same JSON as the picture list (mm/h, colour).
SCALE = [
    (0.1, 0x0165EF), (0.2, 0x00C3C9), (0.7, 0x00A09B), (1.2, 0x008C4D), (2, 0x00B02C), (4, 0x01D31C),
    (6, 0x12F218), (9, 0x7CFF21), (13, 0xFEFD19), (18, 0xFFCF00), (24, 0xFFA800), (30, 0xFF7D01),
    (40, 0xFB3F00), (50, 0xE10A12), (100, 0xD00078), (200, 0xFF00FE),
]
_RGB = np.array([[c >> 16, c >> 8 & 255, c & 255] for _, c in SCALE], float)
_LOG = np.log([mm for mm, _ in SCALE])


@lru_cache(maxsize=65536)
def rate(r, g, b):
    """mm/h of one colour: the nearest point on the line that joins the colours of the scale."""
    start, step = _RGB[:-1], np.diff(_RGB, axis=0)
    t = np.clip(((np.array([r, g, b]) - start) * step).sum(1) / (step**2).sum(1), 0, 1)
    i = int((((start + step * t[:, None]) - [r, g, b]) ** 2).sum(1).argmin())
    return float(np.exp(_LOG[i] + t[i] * (_LOG[i + 1] - _LOG[i])))


def decode(data):
    """Picture bytes -> mm/h in the pixels of the picture, 0 where it is transparent."""
    px = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))
    keys = px[..., 0].astype(np.uint32) << 16 | px[..., 1].astype(np.uint32) << 8 | px[..., 2]
    keys[px[..., 3] < 128] = 0xFFFFFFFF
    colours, where = np.unique(keys, return_inverse=True)
    mm = [0.0 if k == 0xFFFFFFFF else rate(int(k) >> 16, int(k) >> 8 & 255, int(k) & 255) for k in colours]
    return np.array(mm, np.float32)[where].reshape(keys.shape)


@lru_cache
def _overlap(pixels):
    """How much of every pixel falls in every cell; each row sums to 1."""
    edge = np.arange(SIZE + 1) * pixels / SIZE
    px = np.arange(pixels)
    part = np.minimum(edge[1:, None], px + 1) - np.maximum(edge[:-1, None], px)
    return np.clip(part, 0, None) * SIZE / pixels


def to_grid(mm):
    """Average the pixels into SIZE x SIZE cells, by area."""
    return (_overlap(mm.shape[0]) @ mm.astype(float) @ _overlap(mm.shape[1]).T).astype(np.float32)


def encode(mm):
    """mm/h -> one byte: 0 is dry, else 0.1 * 10 ** ((b - 1) / 40)."""
    b = np.rint(40 * np.log10(np.maximum(mm, 0.1) / 0.1)) + 1
    return np.where(mm < 0.1, 0, np.minimum(b, 254)).astype(np.uint8)


def value(b):
    """One byte -> mm/h."""
    return np.where(b == 0, 0, 0.1 * 10 ** ((b.astype(float) - 1) / 40)).astype(np.float32)


def cell(lat, lon):
    """Row and column (fractions allowed) of a point on the grid."""
    y = lambda deg: np.arcsinh(np.tan(np.radians(deg)))
    return (y(NORTH) - y(lat)) / (y(NORTH) - y(SOUTH)) * SIZE - 0.5, (lon - WEST) / (EAST - WEST) * SIZE - 0.5
