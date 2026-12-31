"""The phone engine (Kotlin) must give the same forecast as the Python one."""
import io
import shutil
import subprocess

import pytest

np = pytest.importorskip("numpy")
if not shutil.which("kotlinc"):
    pytest.skip("needs the Kotlin compiler", allow_module_level=True)
from PIL import Image

from engine import combined, forecast, radar


@pytest.fixture(scope="module")
def jar(tmp_path_factory):
    out = tmp_path_factory.mktemp("jar") / "compare.jar"
    subprocess.run(["kotlinc", "phone/Nowcast.kt", "tests/Compare.kt", "-include-runtime", "-d", out], check=True)
    return out


def picture(k):
    """A made-up radar picture: showers of every colour that move and grow, with noise and a fixed echo."""
    rng = np.random.default_rng(5)
    y, x = np.mgrid[:940, :940]
    level = np.zeros((940, 940))
    for _ in range(60):
        r, c, size, top = rng.uniform(0, 940), rng.uniform(0, 940), rng.uniform(8, 60), rng.uniform(2, 15)
        r, c = r + k * (3 + r / 400), c + k * (7 - r / 300)
        level = np.maximum(level, top * np.exp(-((y - r) ** 2 + (x - c) ** 2) / size**2))
    level[500:506, 500:506] = 5
    level += np.random.default_rng(k).normal(0, 0.1, level.shape)
    scale = np.array([[c >> 16, c >> 8 & 255, c & 255] for _, c in radar.SCALE], np.uint8)
    px = np.zeros((940, 940, 4), np.uint8)
    wet = level > 0.5
    px[wet, :3] = scale[np.clip(level[wet], 0, 15).astype(int)]
    px[wet, 3] = 255
    return px


def write_argb(path, px):
    r, g, b, a = (px[..., i].astype(">u4") for i in range(4))
    path.write_bytes(np.array(px.shape[1::-1], ">i4").tobytes() + (a << 24 | r << 16 | g << 8 | b).astype(">u4").tobytes())


def check(jar, folder, pictures):
    """pictures: RGBA arrays or None. Returns what kotlin printed."""
    names, slots = [], []
    for k, px in enumerate(pictures):
        if px is None:
            names.append("-"), slots.append(None)
            continue
        write_argb(folder / f"{k}.argb", px)
        png = io.BytesIO()
        Image.fromarray(px).save(png, "PNG")
        names.append(f"{k}.argb"), slots.append(radar.encode(radar.to_grid(radar.decode(png.getvalue()))))
    said = subprocess.run(["java", "-Xmx192m", "-cp", jar, "CompareKt", folder, *names], check=True,
                          capture_output=True, text=True).stdout
    same(folder, zip(("last", "forecast", "map"), (slots[-1], *forecast.layers(slots))))
    return said


def same(folder, pairs):
    for name, want in pairs:
        got = np.frombuffer((folder / f"{name}.bin").read_bytes(), np.uint8).reshape(want.shape)
        assert ((got == 255) == (want == 255)).all(), name
        gap = np.abs(got.astype(int) - want)
        # Rounding may move a value by one code, and rain at the very threshold may turn on or off.
        assert (gap > 1).mean() < 1e-5 and (gap > 0).mean() < 1e-3, (name, (gap > 0).mean(), gap.max())


def combined_bytes(px):
    png = io.BytesIO()
    Image.fromarray(px).save(png, "PNG")
    return radar.encode(combined.to_grid(radar.decode(png.getvalue())))


def test_same_combined_picture(jar, tmp_path):
    before, now = (np.pad(picture(k), ((91, 91), (91, 91), (0, 0))) for k in (0, 2))
    now[900:904, 300:700] = 255, 168, 0, 255  # a spoke
    write_argb(tmp_path / "now", now), write_argb(tmp_path / "before", before)
    subprocess.run(["java", "-cp", jar, "CompareKt", tmp_path, "combined", "now", "before"], check=True)
    a, b = combined_bytes(now), combined_bytes(before)
    same(tmp_path, [("combined", a), ("clean", combined.clean(a, b))])


@pytest.mark.parametrize("missing", [(), (5,), (3, 4), (0, 1, 2, 3, 4, 5)])
def test_same_answer(jar, tmp_path, missing):
    print(check(jar, tmp_path, [None if k in missing else picture(k) for k in range(7)]))


def test_same_answer_when_dry(jar, tmp_path):
    check(jar, tmp_path, [np.zeros((940, 940, 4), np.uint8)] * 7)
