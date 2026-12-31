import gzip
import io
import json
from datetime import datetime, timezone

import numpy as np
import pytest

pytest.importorskip("numpy")
from PIL import Image

from engine import combined, forecast, motion, radar, run
from engine.amount import correct, uncorrect


@pytest.mark.parametrize("mm,colour", [(m, c) for m, c in radar.SCALE])
def test_scale_colours_give_the_official_rate(mm, colour):
    assert radar.rate(colour >> 16, colour >> 8 & 255, colour & 255) == pytest.approx(mm, rel=0.01)


def test_decode_reads_transparent_as_dry():
    px = np.zeros((940, 940, 4), np.uint8)
    px[100:200, 100:200] = [0x12, 0xF2, 0x18, 255]
    f = io.BytesIO()
    Image.fromarray(px).save(f, "PNG")
    mm = radar.decode(f.getvalue())
    assert mm[150, 150] == pytest.approx(6, rel=0.01) and mm[0, 0] == 0


def blob(row, col):
    y, x = np.mgrid[:radar.SIZE, :radar.SIZE]
    return (8 * np.exp(-((y - row) ** 2 + (x - col) ** 2) / 300)).astype(np.float32)


def moving():
    return [blob(280, 200 + 4 * k) for k in range(7)]  # 4 cells per step, now at 224


def peak(field):
    return np.unravel_index(field.argmax(), field.shape)


@pytest.mark.parametrize("missing", [(), (5,), (4, 5), (3, 5)])
def test_rain_moves_on_even_when_pictures_are_missing(missing):
    slots = [None if k in missing else p for k, p in enumerate(moving())]
    row, col = peak(motion.carry(slots[-1], motion.flow(slots), 12, np.ones((576, 576), bool))[0][5])
    assert abs(row - 280) <= 1 and abs(col - 248) <= 1


def test_dry_stays_dry():
    dry = np.zeros((576, 576), np.uint8)
    grid, maps = forecast.layers([dry] * 7)
    assert set(np.unique(grid)) == {0, 255} and set(np.unique(maps)) == {0, 255}


def test_layers_mark_unknown_areas_and_keep_the_contract():
    grid, maps = forecast.layers([radar.encode(p) for p in moving()])
    assert grid.shape == (2, 13, 288, 288) and maps.shape == (19, 576, 576)
    assert (grid[..., 0, 0] == 255).all() and (maps[:, 0, 0] == 255).all()
    assert grid[0][grid[0] != 255].max() <= 100
    assert radar.value(grid[1, 0, 140, 112]) == pytest.approx(correct(8.0), rel=0.1)


def test_one_picture_gives_the_measurement_and_no_forecast():
    grid, maps = forecast.layers([None] * 6 + [radar.encode(blob(280, 280))])
    assert (grid[:, 1:] == 255).all() and grid[0, 0, 140, 140] == 100
    assert (maps[:6] == 255).all() and (maps[7:] == 255).all() and 0 < maps[6, 280, 280] < 255


def test_rain_from_beyond_the_edge_is_unknown_not_dry():
    # A wide band that moves north and reaches the southern edge of the picture. Eilat is 12 km from it.
    slots = [np.zeros((576, 576), np.float32) for _ in range(7)]
    for k, s in enumerate(slots):
        s[540 - 4 * k:, 150:450] = 3 + np.sin(np.arange(300) / 9) + np.cos(np.arange(36 + 4 * k) / 5)[:, None]
    grid, maps = forecast.layers([radar.encode(s) for s in slots])
    row, col = radar.cell(29.557, 34.952)
    eilat = grid[0, :, round(row) // 2, round(col) // 2].tolist()
    assert min(eilat) >= 80  # rain, and then unknown (255), never dry
    assert grid[0][grid[0] != 255].max() <= 100
    assert eilat[-1] == 255 and maps[-1, round(row), round(col)] == 255
    assert (grid[0, :, 100, 144] == 0).all()  # far from the edge nothing changes


def test_build_writes_latest_last():
    files = run.build(datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc), [np.zeros((576, 576), np.uint8)] * 7)
    assert list(files)[-1] == "latest.json"
    latest = json.loads(files["latest.json"])
    assert latest["radar_time"] == "2026-12-30T08:00:00Z"
    assert len(gzip.decompress(files[latest["forecast"]])) == 2 * 13 * 288 * 288
    assert len(gzip.decompress(files[latest["map"]])) == 19 * 576 * 576


def test_publish_keeps_a_few_old_files():
    class Fake:
        def __init__(self):
            self.a = {f"{k}-{i}": i + 100 * (k == "map") for k in ("forecast", "map") for i in range(6)} | {"latest.json": 999}
            self.log = []
        def assets(self, _): return [{"name": n, "id": i} for n, i in self.a.items()]
        def delete_asset(self, i): self.a = {n: j for n, j in self.a.items() if j != i}
        def upload(self, _, name, label, data): assert name not in self.a; self.a[name] = -len(self.a); self.log.append(name)
    gh = Fake()
    run.publish(gh, 1, {"forecast-9": b"", "map-9": b"", "latest.json": b""})
    assert gh.log[-1] == "latest.json" and len(gh.a) == 2 * 5 + 1 and "forecast-5" in gh.a and "forecast-0" not in gh.a


def test_correction_keeps_dry_dry_and_never_reverses_the_order():
    mm = np.array([0, 0.05, 0.1, 0.15, 0.5, 1, 5, 50, 200])
    out = correct(mm)
    assert out[0] == 0 and out[1] < 0.1 and (np.diff(out) >= 0).all() and out.max() <= 151


def test_combined_picture_lands_on_the_same_place_with_the_same_rain():
    px = np.zeros((1122, 1122), np.float32)
    px[559:563, 559:563] = 1.0  # at the radar: 1 mm in 10 minutes
    grid = combined.to_grid(px)
    row, col = np.argwhere(grid > 0).mean(0)
    want = radar.cell(32.007 + 2.4 / 111.2, 34.814)
    assert abs(row - want[0]) < 1 and abs(col - want[1]) < 1
    assert correct(grid).max() == pytest.approx(6, rel=0.01)


def test_clean_drops_only_rain_from_nowhere():
    before, now = np.zeros((2, 576, 576), np.uint8)
    before[100:110, 100:110] = 9
    now[104:114, 104:114] = 9  # moved a little
    now[300, 200:400] = 99  # a spoke
    out = combined.clean(now, before)
    assert (out[300] == 0).all() and (out[104:114, 104:114] == 9).all()


def test_uncorrect_undoes_correct():
    mm = np.array([0, 0.1, 0.3, 1, 5, 25], np.float32)
    assert uncorrect(correct(mm)) == pytest.approx(mm, rel=0.01)
