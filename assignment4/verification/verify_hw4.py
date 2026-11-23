"""Independently check HW4 fold handling, reported metrics, and pruning depth."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import (
    accuracy_score, f1_score, mean_absolute_error, mean_squared_error,
    precision_score, r2_score, recall_score, roc_auc_score,
)
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeRegressor


METRICS = ("accuracy", "precision", "recall", "f1", "auc")
REG_METRICS = ("r2", "mae", "rmse")
TOLERANCE = 1e-6  # Saved results are rounded to six decimal places.


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_data(data_dir):
    if not (data_dir / "heart_cleveland.csv").is_file():
        data_dir = data_dir / "assignment4-data"
    with (data_dir / "heart_cleveland.csv").open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    feature_names = [key for key in rows[0] if key != "num"]
    x = np.array([[float(row[key]) if row[key] else np.nan for key in feature_names] for row in rows])
    y = np.array([int(row["num"]) for row in rows])
    split_file = read_json(data_dir / "splits.json")["cleveland"]
    folds = [np.array(fold, dtype=int) for fold in split_file["folds"]]
    if (len(y) != split_file["n"] or x.shape != (303, 13) or len(folds) != 5
            or not np.array_equal(np.sort(np.concatenate(folds)), np.arange(len(y)))):
        raise ValueError("Dataset or fixed folds do not match the assignment.")
    print(f"Data: {x.shape}, fold sizes: {[len(fold) for fold in folds]}")
    print(f"num counts: {np.bincount(y).tolist()}")
    print("Missing cells:", {name: int(count) for name, count in
                             zip(feature_names, np.isnan(x).sum(axis=0)) if count})
    return x, y, folds


def prepare(train, test, scale):
    """Compute statistics from the training matrix, then transform both matrices."""
    medians = np.nanmedian(train, axis=0)
    train = np.where(np.isnan(train), medians, train)
    test = np.where(np.isnan(test), medians, test)
    if scale:
        center = train.mean(axis=0)
        spread = train.std(axis=0)
        spread[spread == 0] = 1
        train, test = (train - center) / spread, (test - center) / spread
    return train, test


def classification(model, x_train, x_test, y_train, y_test):
    model.fit(x_train, y_train)
    binary = model.predict(x_test)
    continuous = model.decision_function(x_test)
    return [
        accuracy_score(y_test, binary),
        precision_score(y_test, binary, zero_division=0),
        recall_score(y_test, binary, zero_division=0),
        f1_score(y_test, binary, zero_division=0),
        roc_auc_score(y_test, continuous),
        roc_auc_score(y_test, binary),
    ]


def regression(model, x_train, x_test, y_train, y_test):
    model.fit(x_train, y_train)
    predictions = model.predict(x_test)
    return [r2_score(y_test, predictions), mean_absolute_error(y_test, predictions),
            mean_squared_error(y_test, predictions)]


def compare(name, actual, expected):
    failures = 0
    for metric, value in actual.items():
        delta = value - expected[metric]
        passed = abs(delta) <= TOLERANCE
        failures += not passed
        print(f"{name:26} {metric:10} {value:10.6f}  {expected[metric]:10.6f}"
              f"  {delta:+.2e}  {'PASS' if passed else 'FAIL'}")
    return failures


def verify(data_dir, results_dir):
    x, num, folds = read_data(data_dir)
    binary = (num > 0).astype(int)
    task_a = read_json(results_dir / "task1_results.json")
    task_b = read_json(results_dir / "task_b_results.json")
    depth_scan, ridge_scan = task_b["tree_depth_scan"], task_b["ridge_scan"]
    best_depth = max(depth_scan, key=lambda d: depth_scan[d]["r2"])
    best_alpha = max(ridge_scan, key=lambda a: ridge_scan[a]["r2"])
    prune_alpha = task_b["best_pruning_alpha_by_r2"]
    classifiers = {
        "Linear SVM baseline": ({"kernel": "linear", "C": 1}, task_a["baseline"]["linear"]),
        "RBF SVM baseline": ({"kernel": "rbf", "C": 1, "gamma": "scale"}, task_a["baseline"]["rbf"]),
        "Linear SVM best": ({"kernel": "linear", "C": task_a["best"]["linear"]["C"]},
                            task_a["best"]["linear"]),
        "RBF SVM best": ({"kernel": "rbf", "C": task_a["best"]["rbf"]["C"],
                          "gamma": task_a["best"]["rbf"]["gamma"]}, task_a["best"]["rbf"]),
    }
    regressors = {
        "Tree baseline": (lambda: DecisionTreeRegressor(max_depth=3, random_state=42), False, depth_scan["3"]),
        "Tree best depth": (lambda: DecisionTreeRegressor(max_depth=None if best_depth == "None" else int(best_depth),
                                                         random_state=42), False, depth_scan[best_depth]),
        "Tree pruned": (lambda: DecisionTreeRegressor(ccp_alpha=prune_alpha, random_state=42),
                        False, task_b["pruned_tree"]),
        "Ridge baseline": (lambda: Ridge(alpha=1), True, ridge_scan["1"]),
        "Ridge best": (lambda: Ridge(alpha=float(best_alpha)), True, ridge_scan[best_alpha]),
    }
    cls_rows = {name: [] for name in classifiers}
    reg_rows = {name: [] for name in regressors}
    for test_idx in folds:
        train_idx = np.setdiff1d(np.arange(len(num)), test_idx)
        scaled = prepare(x[train_idx], x[test_idx], True)
        unscaled = prepare(x[train_idx], x[test_idx], False)
        for name, (params, _) in classifiers.items():
            cls_rows[name].append(classification(SVC(**params), *scaled, binary[train_idx], binary[test_idx]))
        for name, (factory, scale, _) in regressors.items():
            reg_rows[name].append(regression(factory(), *(scaled if scale else unscaled),
                                             num[train_idx], num[test_idx]))

    linear = np.array(cls_rows["Linear SVM baseline"])
    print("\nLinear SVM baseline: continuous AUC vs. hard-label AUC")
    for fold, (score, hard) in enumerate(linear[:, -2:], 1):
        print(f"  Fold {fold}: {score:.6f} vs. {hard:.6f}")
    print(f"  Mean:   {linear[:, -2].mean():.6f} vs. {linear[:, -1].mean():.6f}")
    print("\nModel                      Metric          Recomputed       Saved        Delta  Status")
    failures = 0
    for name, (_, expected) in classifiers.items():
        values = np.mean(cls_rows[name], axis=0)[:len(METRICS)]
        failures += compare(name, dict(zip(METRICS, values)), expected)
    for name, (_, _, expected) in regressors.items():
        values = np.mean(reg_rows[name], axis=0)
        values[2] = np.sqrt(values[2])
        failures += compare(name, dict(zip(REG_METRICS, values)), expected)

    all_x, _ = prepare(x, x, False)
    tree = DecisionTreeRegressor(ccp_alpha=prune_alpha, random_state=42).fit(all_x, num)
    actual_tree = {"depth": tree.get_depth(), "leaves": tree.get_n_leaves()}
    print("\nPruned tree fitted on the full dataset (the tree used in the figure):")
    failures += compare("Pruned tree shape", actual_tree, task_b["pruned_tree_fit_all"])
    if tree.get_depth() > 3:
        print("  A plot restricted to max_depth=3 would omit splits from this tree.")
    print(f"\nVerification complete: {failures} mismatches.")
    return 1 if failures else 0


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=root / "assignment4-data")
    parser.add_argument("--results-dir", type=Path, default=root / "assignment4")
    args = parser.parse_args()
    raise SystemExit(verify(args.data_dir, args.results_dir))
