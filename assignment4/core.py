"""Shared data and evaluation protocol for Assignment 4."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 42
ROOT = Path(__file__).resolve().parent


def find_data():
    override = os.environ.get("HW4_DATA_DIR")
    roots = [Path(override)] if override else [
        ROOT.parent / "assignment4-data",
        ROOT.parent.parent / "HW4" / "assignment4-data",
    ]
    for root in roots:
        for candidate in (root, root / "assignment4-data"):
            if all((candidate / name).is_file() for name in ("heart_cleveland.csv", "splits.json")):
                return candidate
    raise FileNotFoundError("Set HW4_DATA_DIR to the directory with heart_cleveland.csv and splits.json")


def load_data(data_dir: Path | None = None):
    data_dir = find_data() if data_dir is None else Path(data_dir)
    with (data_dir / "heart_cleveland.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    features = [name for name in rows[0] if name != "num"]
    x = np.array([[float(row[name]) if row[name] else np.nan for name in features]
                  for row in rows], dtype=float)
    num = np.array([int(row["num"]) for row in rows])
    with (data_dir / "splits.json").open(encoding="utf-8") as f:
        spec = json.load(f)["cleveland"]
    folds = spec["folds"]
    assert len(rows) == spec["n"] == 303
    assert len(folds) == 5
    assert sorted(i for fold in folds for i in fold) == list(range(len(rows)))
    all_idx = np.arange(len(rows))
    cv = [(np.setdiff1d(all_idx, test), np.asarray(test)) for test in folds]
    return x, num, features, cv


def pipeline(model, scale=True):
    steps = [SimpleImputer(strategy="median")]
    if scale:
        steps.append(StandardScaler())
    steps.append(model)
    return make_pipeline(*steps)
