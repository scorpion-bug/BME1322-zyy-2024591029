"""Section 4.5 controls and the regression-to-classification experiment."""

import json

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import accuracy_score, f1_score, r2_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.tree import DecisionTreeRegressor

import classify
import regress
from core import SEED, load_data, pipeline


def run(classification, regression):
    x, num, features, cv = load_data()
    y = (num > 0).astype(int)
    reduced = x[:, [name not in {"ca", "thal"} for name in features]]
    best = classification["best"]
    ridge_alpha = regression["best_ridge_alpha_by_r2"]
    ridge_baseline = next(row for alpha, row in regression["ridge_scan"].items()
                          if float(alpha) == ridge_alpha)
    depths = regression["tree_depth_scan"]
    depth = int(max((d for d in depths if d != "None"), key=lambda d: depths[d]["r2"]))

    def tree():
        return DecisionTreeRegressor(max_depth=depth, random_state=SEED)

    def ridge():
        return Ridge(alpha=ridge_alpha)

    removed = {
        "linear": [best["linear"], classify.evaluate(reduced, y, cv, kernel="linear", c=best["linear"]["C"])],
        "rbf": [best["rbf"], classify.evaluate(reduced, y, cv, kernel="rbf", c=best["rbf"]["C"],
                                              gamma=best["rbf"]["gamma"])],
        "tree": [depths[str(depth)], regress.evaluate(reduced, num, cv, tree, False)],
        "ridge": [ridge_baseline, regress.evaluate(reduced, num, cv, ridge, True)],
    }
    scaling = {}
    for kernel in ("linear", "rbf"):
        scaled = classification["linear_scan"] if kernel == "linear" else {
            c: row["scale"] for c, row in classification["rbf_scan"].items()
        }
        unscaled = classification["unscaled_scan"]["linear" if kernel == "linear" else "rbf_scale"]
        scaling[kernel] = {c: [scaled[c]["auc"], unscaled[c]["auc"]] for c in scaled}

    single = {}
    for seed in range(SEED, SEED + 10):
        train, test = train_test_split(np.arange(len(num)), test_size=0.2, random_state=seed)
        model = pipeline(tree(), scale=False).fit(x[train], num[train])
        single[seed] = float(r2_score(num[test], model.predict(x[test])))

    polynomial = {}
    for alpha in (10, 100, 1000):
        # Standardize expanded terms so Ridge penalizes them on comparable scales.
        model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                              PolynomialFeatures(2, include_bias=False), StandardScaler(),
                              Ridge(alpha=alpha))
        polynomial[alpha] = regress.evaluate(x, num, cv, lambda: model, False)

    thresholds = (0.3, 0.5, 0.7, 1.0)
    auc = []
    threshold_scores = {t: [] for t in thresholds}
    for train, test in cv:
        score = pipeline(ridge()).fit(x[train], num[train]).predict(x[test])
        auc.append(roc_auc_score(y[test], score))
        for threshold in thresholds:
            pred = score >= threshold
            threshold_scores[threshold].append([accuracy_score(y[test], pred),
                                                f1_score(y[test], pred, zero_division=0)])
    return {
        "feature_removal": removed,
        "scaling_auc": scaling,
        "single_split": {"scores": single, "min": min(single.values()), "max": max(single.values()),
                         "std": float(np.std(list(single.values()))), "fixed_cv_r2": depths[str(depth)]["r2"]},
        "polynomial_ridge": polynomial,
        "ridge_as_classifier": {"auc": float(np.mean(auc)), "thresholds": {
            t: dict(zip(("accuracy", "f1"), np.mean(values, axis=0).tolist()))
            for t, values in threshold_scores.items()
        }},
    }


if __name__ == "__main__":
    print(json.dumps(run(classify.run(), regress.run()), indent=2, allow_nan=False))
