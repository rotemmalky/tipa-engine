"""Correct the rain intensity of the regular radar, which shows several times less rain than falls.

The curve matches the regular radar to the combined one, which IMS adjusts to rain gauges. It is a first estimate
from one morning (30 December 2026, 11 pairs of pictures) and should be learned again from more rainy days.
"""
import numpy as np

SEEN = 0.1, 0.2, 0.35, 0.7, 1.0, 2.4, 4.5, 30.0  # mm/h, regular radar
REAL = 0.1, 0.45, 1.1, 3.3, 5.5, 13.5, 30.0, 150.0  # mm/h, combined radar


def correct(mm):
    fixed = np.exp(np.interp(np.log(np.maximum(mm, SEEN[0])), np.log(SEEN), np.log(REAL)))
    return np.where(mm < SEEN[0], mm, fixed).astype(np.float32)


def uncorrect(mm):
    """The other way: what the regular radar would show for this much rain."""
    seen = np.exp(np.interp(np.log(np.maximum(mm, REAL[0])), np.log(REAL), np.log(SEEN)))
    return np.where(mm < REAL[0], mm, seen).astype(np.float32)
