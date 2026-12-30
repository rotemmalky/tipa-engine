"""One-off: does IRENE load from its public weights, and how long does it take without a GPU?"""
import inspect
import os
import time

import numpy as np
import torch
from convgru_ensemble import RadarLightningModel

print("cpus", os.cpu_count(), "torch", torch.__version__, "threads", torch.get_num_threads())
t = time.time()
model = RadarLightningModel.from_pretrained("it4lia/irene")
print("load", round(time.time() - t, 1), "s", sum(p.numel() for p in model.parameters()), "parameters")
print(inspect.getsource(type(model).from_pretrained))
print(inspect.getsource(type(model).predict))
rng = np.random.default_rng(0)
for size in (256, 576):
    x = np.zeros((6, size, size), np.float32)
    for i in range(6):
        x[i, 80 + 2 * i:140 + 2 * i, 60 + 4 * i:120 + 4 * i] = 3 + rng.random((60, 60))
    for members in (1, 10):
        t = time.time()
        y = model.predict(x, forecast_steps=12, ensemble_size=members)
        print(size, members, y.shape, round(time.time() - t, 1), "s, max", float(np.nanmax(y)))
