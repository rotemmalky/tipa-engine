"""How the rain moved, and where it goes next.

Plain arithmetic on purpose: the phone runs the same steps in Kotlin (phone/Nowcast.kt) and must get the same answer.
"""
import numpy as np

REACH = 8  # cells per 5 minutes that rain can move, about 100 km/h
BLOCK = 48  # cells; a tile is 2 x 2 blocks
SPREAD = 60.0  # cells: how far the motion of one tile counts
BACK = 3  # steps of history that are used
_SHIFTS = range(-REACH, REACH + 1)


def _echo(mm):
    """Logarithm of the rain, blurred, so that light and heavy rain both count."""
    k = np.exp(-np.arange(-6, 7) ** 2 / 8.0)
    k /= k.sum()
    a = np.log10(1 + mm.astype(float) / 0.1)
    for _ in range(2):
        a = np.pad(a, ((6, 6), (0, 0)))
        a = sum(w * a[i:len(a) - 12 + i] for i, w in enumerate(k)).T
    return a


def _tiles(a):
    n = a.shape[0] // BLOCK
    b = a.reshape(n, BLOCK, n, BLOCK).sum((1, 3))
    return b[1:, 1:] + b[:-1, 1:] + b[1:, :-1] + b[:-1, :-1]


def _shift(a, dy, dx):
    """a moved up by dy and left by dx, with zeros coming in."""
    n = a.shape[0]
    out = np.zeros_like(a)
    out[max(0, -dy):n - max(0, dy), max(0, -dx):n - max(0, dx)] = \
        a[max(0, dy):n - max(0, -dy), max(0, dx):n - max(0, -dx)]
    return out


def _peak(score):
    """Best (dy, dx) of a score surface, finer than one cell."""
    i, j = np.unravel_index(score.argmax(), score.shape)

    def fine(before, at, after):
        bend = before - 2 * at + after
        return 0.5 * (before - after) / bend if bend < 0 else 0.0
    dy = fine(score[i - 1, j], score[i, j], score[i + 1, j]) if 0 < i < 2 * REACH else 0.0
    dx = fine(score[i, j - 1], score[i, j], score[i, j + 1]) if 0 < j < 2 * REACH else 0.0
    return np.array([i - REACH + dy, j - REACH + dx])


def flow(slots):
    """(2, rows, cols): down and right motion in cells per step, or None when nothing can be compared.

    slots: pictures 5 minutes apart, oldest first, None where one is missing. The last one must be there.
    """
    slots = slots[-BACK - 1:]
    n = slots[-1].shape[0]
    have = [i for i, s in enumerate(slots) if s is not None]
    if len(have) < 2:
        return None
    side = n // BLOCK - 1
    both, second = np.zeros((2, len(_SHIFTS), len(_SHIFTS), side, side))
    first = np.zeros((side, side))
    echo = {i: _echo(slots[i]) for i in have}
    for i, j in zip(have, have[1:]):
        a, b, lag = echo[i], echo[j], j - i
        first += _tiles(a * a)
        for y in _SHIFTS:
            for x in _SHIFTS:
                moved = _shift(b, y * lag, x * lag)
                both[y + REACH, x + REACH] += _tiles(a * moved)
                second[y + REACH, x + REACH] += _tiles(moved * moved)
    if first.sum() <= 0 or second.sum() <= 0:
        return np.zeros((2, n, n))
    whole = _peak(both.sum((2, 3)) / np.sqrt(first.sum() * second.sum((2, 3)) + 1e-9))
    centre = np.arange(side) * BLOCK + BLOCK - 0.5
    near = np.exp(-((np.arange(n)[:, None] - centre) ** 2) / (2 * SPREAD**2))
    top, weight = np.ones((2, n, n)) * whole[:, None, None], np.ones((n, n))
    for r in range(side):
        for c in range(side):
            if first[r, c] < 1:
                continue
            score = both[:, :, r, c] / np.sqrt(first[r, c] * second[:, :, r, c] + 1e-9)
            v = _peak(score)
            # A tile that disagrees wildly with the whole picture is noise or a fixed echo.
            if np.hypot(*(v - whole)) > 4:
                continue
            w = np.sqrt(first[r, c]) * max(score.max(), 0) ** 4 * np.outer(near[:, r], near[:, c])
            top += v[:, None, None] * w
            weight += w
    return top / weight


def sample(field, y, x):
    """Bilinear, zero outside."""
    n = field.shape[0]
    f = np.pad(field, 1)
    y, x = np.clip(y + 1, 0, n + 1), np.clip(x + 1, 0, n + 1)
    i, j = np.minimum(y.astype(int), n), np.minimum(x.astype(int), n)
    v, u = y - i, x - j
    return (f[i, j] * (1 - u) + f[i, j + 1] * u) * (1 - v) + (f[i + 1, j] * (1 - u) + f[i + 1, j + 1] * u) * v


def carry(mm, v, steps, seen):
    """Move the picture along the motion: every cell looks back to where its rain comes from.

    seen: the cells that the radar sees. Returns (rain, known). A cell is unknown from the step in which its rain
    comes from a place the radar does not see, and stays so.
    """
    n = mm.shape[0]
    y, x = np.mgrid[:n, :n].astype(float)
    out, known = np.empty((steps, n, n), np.float32), np.empty((steps, n, n), bool)
    ok = seen.copy()
    for k in range(steps):
        cy, cx = np.clip(y, 0, n - 1), np.clip(x, 0, n - 1)
        y, x = y - sample(v[0], cy, cx), x - sample(v[1], cy, cx)
        i, j = np.floor(y + 0.5).astype(int), np.floor(x + 0.5).astype(int)
        inside = (i >= 0) & (j >= 0) & (i < n) & (j < n)
        ok &= inside & seen[np.where(inside, i, 0), np.where(inside, j, 0)]
        out[k], known[k] = np.where(ok, sample(mm, y, x), 0), ok
    return out, known
