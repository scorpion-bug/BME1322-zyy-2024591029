"""Rebuild HW4 tables, figures, and raw results from the course data."""

import json
import subprocess
import sys

import numpy as np

import ablations
import classify
import regress
from core import ROOT, find_data, load_data

CLS = ("accuracy", "precision", "recall", "f1", "auc")
REG = ("r2", "mae", "rmse")


def table(headers, rows):
    def line(cells):
        return "| " + " | ".join(f"{v:.6f}" if isinstance(v, float) else str(v) for v in cells) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def series(mapping, metrics):
    return [(key, *(values[m] for m in metrics)) for key, values in mapping.items()]


def course_reference():
    directory = find_data()
    raw = subprocess.check_output([sys.executable, "-X", "utf8", str(directory / "baselines.py"), "--json"],
                                  cwd=directory, encoding="utf-8")
    return json.loads(raw[raw.index("\n{") + 1:])


def build_tables(a, b, controls, official):
    tree = b["tree_depth_scan"]
    ridge = b["ridge_scan"]
    best_tree = max(tree, key=lambda d: tree[d]["r2"])
    best_ridge = max(ridge, key=lambda alpha: ridge[alpha]["r2"])
    references = [
        ("cls/SVM (linear)", a["baseline"]["linear"], CLS),
        ("cls/SVM (RBF)", a["baseline"]["rbf"], CLS),
        ("reg/Regression Tree (d=3)", tree["3"], REG),
        ("reg/Ridge (alpha=1)", ridge["1"], REG),
    ]
    check = []
    for method, ours, metrics in references:
        for metric in metrics:
            ref = official[f"cleveland/{method}"][metric]
            check.append((method.split("/", 1)[1], metric, ref, ours[metric], ours[metric] - ref))
    if any(abs(row[-1]) > 0.01 for row in check):
        raise ValueError("The reproduced baselines exceed the course tolerance of 0.01")

    def comparison(metrics, models):
        return table(("模型", "基线（固定参数）", "我的最优（扫描后）",
                      *(f"{m}（基线 → 最优）" for m in metrics)),
                     [(name, baseline_params, best_params,
                       *(f"{baseline[m]:.6f} → {best[m]:.6f}" for m in metrics))
                      for name, baseline_params, best_params, baseline, best in models])

    linear_best, rbf_best = a["best"]["linear"], a["best"]["rbf"]
    majority = dict.fromkeys(CLS, 0.0)
    majority.update(accuracy=a["majority_accuracy"], auc=0.5)
    classification = comparison(CLS, [
        ("SVM linear", "C=1", f'C={linear_best["C"]}', a["baseline"]["linear"], linear_best),
        ("SVM RBF", "C=1, gamma=scale", f'C={rbf_best["C"]}, gamma={rbf_best["gamma"]}',
         a["baseline"]["rbf"], rbf_best),
        ("多数类参考", "恒预测 0", "恒预测 0", majority, majority),
    ])
    reference = b["mean_reference"]
    regression = comparison(REG, [
        ("回归树预剪枝", "depth=3", f"depth={best_tree}", tree["3"], tree[best_tree]),
        ("岭回归", "alpha=1", f"alpha={best_ridge}", ridge["1"], ridge[best_ridge]),
        ("回归树后剪枝", "不剪枝", f'ccp_alpha={b["best_pruning_alpha_by_r2"]:.6f}',
         tree["None"], b["pruned_tree"]),
        ("均值参考", "每折训练集均值", "每折训练集均值", reference, reference),
    ])
    ranked = [(f"回归树 depth={d}", row) for d, row in tree.items()]
    ranked.extend((f"岭回归 alpha={alpha}", row) for alpha, row in ridge.items())
    ranked.extend((f"后剪枝 ccp_alpha={alpha}", row)
                  for alpha, row in b["tree_pruning_scan"].items() if float(alpha) > 0)
    ranked_r2 = sorted(ranked, key=lambda item: -item[1]["r2"])
    ranked_mae = sorted(ranked, key=lambda item: item[1]["mae"])

    best_svm = max(a["best"].values(), key=lambda row: row["auc"])
    matrix = best_svm["confusion_matrix"]
    converted = controls["ridge_as_classifier"]
    converted_rows = [
        (t, values["accuracy"], values["f1"], converted["auc"])
        for t, values in converted["thresholds"].items()
    ]
    converted_rows.extend((f"SVM {kernel}", row["accuracy"], row["f1"], row["auc"])
                          for kernel, row in a["best"].items())
    coeff = b["coefficients_standardized_features"]
    coefficient_keys = list(coeff)
    return {
        "baseline": table(("方法", "指标", "课程基线", "复现值", "差值"), check),
        "classification": classification,
        "regression": regression,
        "classes": table(("模型", "设置", "类别", *CLS), [
            (kernel, setting_name, label, *(metrics[m] for m in CLS))
            for setting, setting_name in (("baseline", "基线"), ("best", "最优"))
            for kernel, model in a[setting].items() for label, metrics in model["by_class"].items()
        ]),
        "regression_rank": table(("名次", "按 R² 排序", "R²", "按 MAE 排序", "MAE"), [
            (i, r2_name, r2_row["r2"], mae_name, mae_row["mae"])
            for i, ((r2_name, r2_row), (mae_name, mae_row)) in enumerate(zip(ranked_r2, ranked_mae), 1)
        ]),
        "reference_gain": table(("模型", "R² 提升", "MAE 降低", "RMSE 降低"), [
            (name, row["r2"] - reference["r2"], reference["mae"] - row["mae"], reference["rmse"] - row["rmse"])
            for name, row in [("最佳预剪枝树", tree[best_tree]), ("最佳后剪枝树", b["pruned_tree"]),
                              ("最佳岭回归", ridge[best_ridge])]
        ]),
        "error_tail": table(("树深", "绝对误差 > 1 的样本数", "占绝对误差总和", "占平方误差总和"), [
            (d, tree[d]["large_errors"], f'{tree[d]["large_error_absolute_share"]:.2%}',
             f'{tree[d]["large_error_squared_share"]:.2%}') for d in ("3", "4")
        ]),
        "matrix": table(("实际类别", "预测 0", "预测 1"),
                        [(label, *row) for label, row in enumerate(matrix)]),
        "linear": table(("C", "训练 AUC", "测试 AUC"), series(a["linear_scan"], ("train_auc", "auc"))),
        "rbf": table(("C", "gamma", "训练 AUC", "测试 AUC"),
                     [(c, g, row["train_auc"], row["auc"])
                      for c, sub in a["rbf_scan"].items() for g, row in sub.items()]),
        "depth": table(("max_depth", *REG, "平均叶节点", "平均树深"),
                       series(tree, (*REG, "mean_leaves", "mean_depth"))),
        "pruning": table(("ccp_alpha", *REG, "平均叶节点", "平均树深"),
                         series(b["tree_pruning_scan"], (*REG, "mean_leaves", "mean_depth"))),
        "pruning_paths": table(("训练折", "路径断点数", "所选阈值以下的最后一个路径断点"), [
            (row["fold"], row["path_points"], row["breakpoint_at_best_alpha"])
            for row in b["pruning_path_summary"]
        ]),
        "ridge": table(("alpha", *REG), series(ridge, REG)),
        "coefficients": table(("特征", *coefficient_keys),
                              [(f, *(coeff[k][f] for k in coefficient_keys)) for f in coeff["0.01"]]),
        "removal": table(("模型", "指标", "13 特征", "去掉 ca、thal", "差值"), [
            (name, m, full[m], reduced[m], reduced[m] - full[m])
            for name, (full, reduced) in controls["feature_removal"].items()
            for m in (CLS if name in {"linear", "rbf"} else REG)
        ]),
        "scaling": table(("核", "C", "标准化 AUC", "未标准化 AUC"),
                         [(kernel, c, *values) for kernel, rows in controls["scaling_auc"].items()
                          for c, values in rows.items()]),
        "single": table(("种子或汇总", "R²"),
                        [*controls["single_split"]["scores"].items(),
                         *((k, controls["single_split"][k]) for k in ("min", "max", "std", "fixed_cv_r2"))]),
        "polynomial": table(("模型 / alpha", *REG), [
            ("线性 / " + best_ridge, *(ridge[best_ridge][m] for m in REG)),
            *series(controls["polynomial_ridge"], REG),
        ]),
        "thresholds": table(("岭回归阈值或 SVM", "accuracy", "F1", "连续分数 AUC"), converted_rows),
    }


def build_figures(a, b):
    x, y, features, _ = load_data()
    plt = regress.plt
    figures = ROOT / "figures"
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.5), layout="constrained")
    axes[0].bar(range(5), np.bincount(y))
    axes[0].set(xlabel="num", ylabel="Patients", xticks=range(5))
    axes[1].boxplot([x[y == level, features.index("oldpeak")] for level in range(5)])
    axes[1].set(xlabel="num", ylabel="oldpeak", xticks=range(1, 6), xticklabels=range(5))
    fig.savefig(figures / "data_exploration.png", dpi=160)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), layout="constrained")
    grid = [[row[str(g)]["auc"] for g in classify.GAMMAS] for row in a["rbf_scan"].values()]
    heat = axes[0].imshow(grid, aspect="auto")
    axes[0].set(xlabel="gamma", ylabel="C", title="RBF CV AUC", xticks=range(len(classify.GAMMAS)),
                xticklabels=classify.GAMMAS, yticks=range(len(classify.C_VALUES)), yticklabels=classify.C_VALUES)
    fig.colorbar(heat, ax=axes[0])
    depths = b["tree_depth_scan"]
    axes[1].plot(list(depths), [row["r2"] for row in depths.values()], marker="o")
    axes[1].set(xlabel="max_depth", ylabel="CV R²", title="Regression tree")
    ridge = b["ridge_scan"]
    axes[2].semilogx([float(alpha) for alpha in ridge], [row["r2"] for row in ridge.values()], marker="o")
    axes[2].set(xlabel="alpha", ylabel="CV R²", title="Ridge")
    fig.savefig(figures / "parameter_scans.png", dpi=160)
    plt.close(fig)


def update_tables(filename, tables):
    path = ROOT / filename
    content = path.read_text(encoding="utf-8")
    for key, body in tables.items():
        start, end = f"<!-- BEGIN {key} -->", f"<!-- END {key} -->"
        if start in content:
            prefix, _, old = content.partition(start)
            _, _, suffix = old.partition(end)
            if end not in old:
                raise ValueError(f"Missing {end} in {filename}")
            content = f"{prefix}{start}\n\n{body}\n\n{end}{suffix}"
    path.write_text(content, encoding="utf-8")


def main():
    reference = course_reference()
    a, b = classify.run(), regress.run()
    controls = ablations.run(a, b)
    tables = build_tables(a, b, controls, reference)
    build_figures(a, b)
    for filename in ("report.md", "analysis.md"):
        update_tables(filename, tables)
    for name, result in (("task1", a), ("task_b", b), ("ablation", controls)):
        (ROOT / f"{name}_results.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print("Rebuilt tables, 3 figures, and JSON results. All 16 baseline metrics passed.")


if __name__ == "__main__":
    main()
