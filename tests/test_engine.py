import gzip
import io
import json
from datetime import datetime, timezone

import numpy as np
import pytest

pytest.importorskip("pysteps")
from PIL import Image

from engine import forecast, radar, run
from engine.amount import correct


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


def test_rain_moves_on_and_dry_stays_dry():
    frames = np.stack([blob(280, 200 + 4 * k) for k in range(7)])  # 4 cells per step, now at 224
    moved = forecast.advect(frames)
    row, col = np.unravel_index(moved[5].argmax(), moved[5].shape)
    assert abs(row - 280) <= 3 and abs(col - 248) <= 4
    assert forecast.advect(np.zeros_like(frames)).max() == 0


def test_layers_mark_unknown_areas_and_keep_the_contract():
    frames = np.stack([blob(280, 200 + 4 * k) for k in range(7)])
    grid, maps = forecast.layers(frames)
    assert grid.shape == (2, 13, 288, 288) and maps.shape == (19, 576, 576)
    assert (grid[..., 0, 0] == 255).all() and (maps[:, 0, 0] == 255).all()
    known = grid[0][grid[0] != 255]
    assert known.max() <= 100
    b = int(grid[1, 0, 140, 112])
    assert 0.1 * 10 ** ((b - 1) / 40) == pytest.approx(correct(8.0), rel=0.1)


def test_build_writes_latest_last():
    files = run.build(datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc), np.zeros((7, 576, 576), np.float32))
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
