"""Task A: fixed-five-fold SVM classification and parameter scans."""

from __future__ import annotations

import json
from collections import defaultdict

import numpy as np
from sklearn.metrics import (
    accuracy_score, confusion_matrix, f1_score, precision_score,
    recall_score, roc_auc_score,
)
from sklearn.svm import SVC

from core import load_data, pipeline

C_VALUES = (0.1, 1, 10, 100)
GAMMAS = ("scale", 0.01, 0.1, 1)


def evaluate(x, y, cv, *, kernel, c, gamma="scale", scale=True):
    fold_metrics = defaultdict(list)
    predictions = np.empty(len(y), dtype=int)
    by_class = {label: defaultdict(list) for label in (0, 1)}
    for train, test in cv:
        model = pipeline(SVC(kernel=kernel, C=c, gamma=gamma), scale=scale)
        model.fit(x[train], y[train])
        pred = model.predict(x[test])
        score = model.decision_function(x[test])
        predictions[test] = pred
        fold_metrics["accuracy"].append(accuracy_score(y[test], pred))
        fold_metrics["precision"].append(precision_score(y[test], pred, zero_division=0))
        fold_metrics["recall"].append(recall_score(y[test], pred, zero_division=0))
        fold_metrics["f1"].append(f1_score(y[test], pred, zero_division=0))
        fold_metrics["auc"].append(roc_auc_score(y[test], score))
        fold_metrics["train_auc"].append(roc_auc_score(y[train], model.decision_function(x[train])))
        for label in (0, 1):
            actual = y[test] == label
            predicted = pred == label
            class_score = score if label == 1 else -score
            by_class[label]["accuracy"].append(accuracy_score(actual, predicted))
            by_class[label]["precision"].append(precision_score(actual, predicted, zero_division=0))
            by_class[label]["recall"].append(recall_score(actual, predicted, zero_division=0))
            by_class[label]["f1"].append(f1_score(actual, predicted, zero_division=0))
            by_class[label]["auc"].append(roc_auc_score(actual, class_score))
    summary = {key: round(float(np.mean(values)), 6) for key, values in fold_metrics.items()}
    matrix = confusion_matrix(y, predictions, labels=[0, 1])
    summary["confusion_matrix"] = matrix.tolist()
    summary["by_class"] = {
        str(label): {metric: round(float(np.mean(values)), 6)
                     for metric, values in metrics.items()}
        for label, metrics in by_class.items()
    }
    return summary


def run():
    x, num, _, cv = load_data()
    y = (num > 0).astype(int)
    linear = {str(c): evaluate(x, y, cv, kernel="linear", c=c) for c in C_VALUES}
    rbf = {str(c): {str(g): evaluate(x, y, cv, kernel="rbf", c=c, gamma=g)
                    for g in GAMMAS} for c in C_VALUES}
    unscaled = {
        "linear": {str(c): evaluate(x, y, cv, kernel="linear", c=c, scale=False)
                   for c in C_VALUES},
        "rbf_scale": {str(c): evaluate(x, y, cv, kernel="rbf", c=c, scale=False)
                      for c in C_VALUES},
    }
    best_linear_c = max(C_VALUES, key=lambda c: linear[str(c)]["auc"])
    best_rbf_c, best_rbf_g = max(((c, g) for c in C_VALUES for g in GAMMAS),
                                 key=lambda p: rbf[str(p[0])][str(p[1])]["auc"])
    result = {
        "protocol": "course fixed 5 folds; arithmetic mean of fold metrics; AUC from decision_function",
        "positive_count": int(y.sum()),
        "baseline": {"linear": linear["1"], "rbf": rbf["1"]["scale"]},
        "best": {"linear": {"C": best_linear_c, **linear[str(best_linear_c)]},
                 "rbf": {"C": best_rbf_c, "gamma": best_rbf_g,
                         **rbf[str(best_rbf_c)][str(best_rbf_g)]}},
        "linear_scan": linear,
        "rbf_scan": rbf,
        "unscaled_scan": unscaled,
        "majority_accuracy": round(float(max(y.mean(), 1-y.mean())), 6),
    }
    return result


def main():
    print(json.dumps(run(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
