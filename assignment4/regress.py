"""Task B: fixed-five-fold regression tree and ridge experiments."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.tree import DecisionTreeRegressor, plot_tree

from core import SEED, load_data, pipeline

PRUNING_ALPHAS = (0, 0.001, 0.002, 0.003, 0.005, 0.008, 0.01, 0.015,
                  0.02, 0.025, 0.03, 0.035, 0.04, 0.045, 0.05, 0.075, 0.1, 0.15)


def evaluate(x, y, cv, estimator, scale):
    rows = []
    for train, test in cv:
        model = pipeline(estimator(), scale=scale)
        model.fit(x[train], y[train])
        pred = model.predict(x[test])
        fitted = model[-1]
        rows.append({
            "r2": r2_score(y[test], pred),
            "mae": mean_absolute_error(y[test], pred),
            "mse": mean_squared_error(y[test], pred),
            "leaves": getattr(fitted, "get_n_leaves", lambda: float("nan"))(),
            "depth": getattr(fitted, "get_depth", lambda: float("nan"))(),
            "errors": np.abs(y[test] - pred),
        })
    summary = {
        "r2": round(float(np.mean([r["r2"] for r in rows])), 6),
        "mae": round(float(np.mean([r["mae"] for r in rows])), 6),
        "rmse": round(float(np.sqrt(np.mean([r["mse"] for r in rows]))), 6),
    }
    if np.isfinite(rows[0]["leaves"]):
        summary["mean_leaves"] = round(float(np.mean([r["leaves"] for r in rows])), 2)
        summary["mean_depth"] = round(float(np.mean([r["depth"] for r in rows])), 2)
        errors = np.concatenate([row["errors"] for row in rows])
        large = errors[errors > 1]
        summary["large_errors"] = int(large.size)
        summary["large_error_absolute_share"] = float(large.sum() / errors.sum())
        summary["large_error_squared_share"] = float(np.square(large).sum() / np.square(errors).sum())
    return summary


def mean_reference(y, cv):
    rows = []
    for train, test in cv:
        pred = np.full(len(test), y[train].mean())
        rows.append((r2_score(y[test], pred), mean_absolute_error(y[test], pred),
                     mean_squared_error(y[test], pred)))
    return {"r2": round(float(np.mean([r[0] for r in rows])), 6),
            "mae": round(float(np.mean([r[1] for r in rows])), 6),
            "rmse": round(float(np.sqrt(np.mean([r[2] for r in rows]))), 6)}


def run():
    x, y, features, cv = load_data()
    depths = [1, 2, 3, 4, 5, 6, 7, 8, None]
    tree_scan = {str(depth): evaluate(x, y, cv,
                   lambda d=depth: DecisionTreeRegressor(max_depth=d, random_state=SEED), False)
                 for depth in depths}
    # Use a fixed grid so no test labels determine the candidate values.
    # In each fold, a threshold selects the subtree reached along that training fold's path.
    paths = []
    for train, _ in cv:
        preprocessor = pipeline(DecisionTreeRegressor(random_state=SEED), scale=False)
        imputed_train = preprocessor[0].fit_transform(x[train])
        path = preprocessor[-1].cost_complexity_pruning_path(imputed_train, y[train])
        paths.append(path.ccp_alphas)
    alphas = PRUNING_ALPHAS
    pruning_scan = {f"{a:.10g}": evaluate(x, y, cv,
        lambda a=a: DecisionTreeRegressor(ccp_alpha=a, random_state=SEED), False)
        for a in alphas}
    best_alpha = max(alphas, key=lambda a: pruning_scan[f"{a:.10g}"]["r2"])
    ridge_alphas = (0.01, 0.1, 1, 10, 100)
    ridge_scan = {str(a): evaluate(x, y, cv, lambda a=a: Ridge(alpha=a), True)
                  for a in ridge_alphas}
    best_ridge_alpha = max(ridge_alphas, key=lambda a: ridge_scan[str(a)]["r2"])
    coefficients = {}
    estimators = {
        "OLS (alpha=0)": LinearRegression(),
        "0.01": Ridge(alpha=0.01),
        str(best_ridge_alpha): Ridge(alpha=best_ridge_alpha),
    }
    for name, estimator in estimators.items():
        fitted = pipeline(estimator, scale=True).fit(x, y)
        coefficients[name] = dict(zip(features, [round(float(v), 6) for v in fitted[-1].coef_]))
    tree = pipeline(DecisionTreeRegressor(ccp_alpha=best_alpha, random_state=SEED),
                    scale=False).fit(x, y)[-1]
    out_dir = Path(__file__).resolve().parent / "figures"
    out_dir.mkdir(exist_ok=True)
    plt.figure(figsize=(20, 11))
    plot_tree(tree, feature_names=features, filled=True, rounded=True, fontsize=7)
    plt.tight_layout()
    plt.savefig(out_dir / "pruned_tree.png", dpi=170)
    plt.close()
    result = {
        "protocol": "course fixed 5 folds; fold-mean R2 and MAE; RMSE from mean fold MSE",
        "mean_reference": mean_reference(y, cv),
        "tree_depth_scan": tree_scan,
        "tree_pruning_scan": pruning_scan,
        "best_pruning_alpha_by_r2": float(best_alpha),
        "pruning_path_summary": [
            {"fold": i, "path_points": len(path),
             "breakpoint_at_best_alpha": float(path[np.searchsorted(path, best_alpha, side="right") - 1])}
            for i, path in enumerate(paths, 1)
        ],
        "full_tree": pruning_scan["0"],
        "pruned_tree": pruning_scan[f"{best_alpha:.10g}"],
        "pruned_tree_fit_all": {"leaves": int(tree.get_n_leaves()), "depth": int(tree.get_depth())},
        "ridge_scan": ridge_scan,
        "best_ridge_alpha_by_r2": float(best_ridge_alpha),
        "coefficients_standardized_features": coefficients,
    }
    return result


def main():
    print(json.dumps(run(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
