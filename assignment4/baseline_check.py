"""Independently reproduce the four required fixed-parameter baselines."""

import json

import numpy as np
from sklearn.metrics import mean_absolute_error, make_scorer
from sklearn.model_selection import cross_val_score
from sklearn.linear_model import Ridge
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeRegressor

from core import SEED, load_data, pipeline


def evaluate(model, x, y, cv, scoring):
    return float(np.mean(cross_val_score(model, x, y, cv=cv, scoring=scoring)))


def main():
    x, num, features, cv = load_data()
    binary = (num > 0).astype(int)
    print(f"Data: {len(num)} rows, {len(features)} features, {np.isnan(x).sum()} missing cells")
    print("Labels:", dict(zip(*np.unique(num, return_counts=True))))
    print("Folds:", [len(test) for _, test in cv])
    results = {}
    for name, estimator in [("SVM (linear)", SVC(kernel="linear")),
                            ("SVM (RBF)", SVC())]:
        model = pipeline(estimator)
        results[f"cleveland/cls/{name}"] = {
            metric: round(evaluate(model, x, binary, cv, score), 6)
            for metric, score in [("accuracy", "accuracy"), ("precision", "precision"),
                                  ("recall", "recall"), ("f1", "f1"),
                                  ("auc", "roc_auc")]
        }
    for name, estimator, scale in [
        ("Ridge (alpha=1)", Ridge(alpha=1.0), True),
        ("Regression Tree (d=3)", DecisionTreeRegressor(max_depth=3, random_state=SEED), False),
    ]:
        model = pipeline(estimator, scale)
        r2 = evaluate(model, x, num, cv, "r2")
        mae = -evaluate(model, x, num, cv, make_scorer(mean_absolute_error, greater_is_better=False))
        mse = -evaluate(model, x, num, cv, "neg_mean_squared_error")
        results[f"cleveland/reg/{name}"] = {
            "r2": round(r2, 6), "mae": round(mae, 6),
            "rmse": round(float(np.sqrt(mse)), 6),
        }
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
