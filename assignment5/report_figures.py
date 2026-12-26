"""Rebuild report plots and Markdown tables from completed HW5 runs."""
import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import PercentFormatter
import numpy as np

from data import CLASSES, load_arrays
from infer import risk_coverage


NAMES = {"mlp": "MLP", "cnn": "CNN", "vit": "ViT"}
COLORS = {"mlp": "#8763a6", "cnn": "#007d77", "vit": "#d05b22"}
INK = "#142e45"
GRID = "#dbe3e9"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(fig, path):
    fig.savefig(path, dpi=180, bbox_inches="tight", pad_inches=0.14)
    plt.close(fig)


def clean(ax):
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=GRID, linewidth=0.75)
    ax.spines[["right", "top"]].set_visible(False)
    ax.tick_params(length=3)


def distribution(arrays, output):
    labels = arrays["train_y"]
    counts = np.bincount(labels)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.7), width_ratios=[1.45, 1], layout="constrained")
    ax = axes[0]
    ax.barh(CLASSES, counts, color=["#007d77" if c == "nv" else "#5083a5" for c in CLASSES], height=.62)
    for i, count in enumerate(counts):
        ax.text(count + 75, i, f"{count:,}   ({count / len(labels):.1%})", va="center", fontsize=10)
    ax.set(xlim=(0, 6400), ylim=(6.5, -.5), xticks=[], title="Training set  /  7,007 images")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0)
    ax = axes[1]
    for i in range(7):
        for j, index in enumerate(np.flatnonzero(labels == i)[:3]):
            ax.imshow(arrays["train_x"][index], extent=(j, j+.94, i+.94, i), interpolation="nearest")
    ax.set(xlim=(0, 3), ylim=(7, 0), xticks=[], yticks=np.arange(7)+.47, yticklabels=CLASSES,
           title="First three per class")
    ax.tick_params(length=0)
    ax.spines[:].set_visible(False)
    save(fig, output / "dataset.png")


def learning_curves(paths, output):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.15), layout="constrained")
    for ax, measure, title in zip(axes, ["train_loss", "val_macro_f1"],
                                  ["Training loss", "Validation macro-F1"]):
        for model, label in NAMES.items():
            runs = []
            for seed in range(3):
                with (paths[f"{model}_s{seed}"] / "log.csv").open(encoding="utf-8") as stream:
                    runs.append([float(row[measure]) for row in csv.DictReader(stream)])
            mean, sd = np.mean(runs, axis=0), np.std(runs, axis=0)
            epochs = np.arange(1, len(mean)+1)
            ax.fill_between(epochs, mean-sd, mean+sd, color=COLORS[model], alpha=.12, linewidth=0)
            ax.plot(epochs, mean, color=COLORS[model], label=label, lw=2)
        ax.set(xlim=(1, 40), xticks=[1, 10, 20, 30, 40], xlabel="Epoch", title=title)
        clean(ax)
    axes[0].legend(frameon=False)
    save(fig, output / "training.png")


def confusion(results, output):
    cmap = LinearSegmentedColormap.from_list("teal", ["#f3f7f8", "#acdcd5", "#288784", "#004243"])
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.3), layout="constrained")
    for ax, model in zip(axes, NAMES):
        counts = np.sum([v["confusion"] for v in results[model]], axis=0)
        shares = counts / counts.sum(axis=1, keepdims=True)
        ax.imshow(shares, cmap=cmap, vmin=0, vmax=1)
        for (i, j), value in np.ndenumerate(shares):
            ax.text(j, i, f"{100*value:.1f}" if value else "·", ha="center", va="center",
                    color="white" if value > .57 else INK, fontsize=9)
        ax.set(xticks=range(7), xticklabels=CLASSES, yticks=range(7), yticklabels=CLASSES,
               title=NAMES[model], xlabel="Predicted class")
        ax.tick_params(length=0, labelsize=9)
        ax.spines[:].set_visible(False)
    axes[0].set_ylabel("True class")
    save(fig, output / "confusion.png")


def reliability(results, output):
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.1), layout="constrained")
    for ax, model in zip(axes, NAMES):
        ax.plot([0, 1], [0, 1], ls="--", color="#8294a1", lw=1)
        for key, label, color in [("reliability_bins", "Raw", "#306198"),
                                  ("temperature_scaled_reliability_bins", "Scaled", "#cc571d")]:
            bins = [v[key] for v in results[model]]
            points = []
            for group in zip(*bins):
                count = sum(b["count"] for b in group)
                if count:
                    points.append([sum(b["count"] * b[k] for b in group if b["count"]) / count
                                   for k in ("confidence", "accuracy")])
            ax.plot(*zip(*points), color=color, label=label, lw=1.8, marker="o", ms=4)
        ax.set(xlim=(0, 1.015), ylim=(0, 1.015), xlabel="Mean confidence", title=NAMES[model], aspect="equal")
        clean(ax)
    axes[0].set_ylabel("Observed accuracy")
    axes[0].legend(loc="upper left", frameon=False)
    save(fig, output / "reliability.png")


def coverage_curves(root, labels, output):
    fig, ax = plt.subplots(figsize=(9.7, 4.2), layout="constrained")
    for model, label in NAMES.items():
        curves = []
        for seed in range(3):
            name = f"{model}_s{seed}"
            directory = root / "preds" if seed == 0 else root / "runs" / f"{name}_infer"
            values = np.loadtxt(directory / f"{name}.csv", skiprows=1, delimiter=",")
            if not np.array_equal(values[:, 0], np.arange(len(labels))):
                raise ValueError(f"Unexpected test order: {name}")
            coverage, risk = risk_coverage(values[:, 1:8], labels)
            curves.append(risk)
        mean, sd = np.mean(curves, axis=0), np.std(curves, axis=0)
        ax.plot(coverage, mean, color=COLORS[model], label=label, lw=2)
        ax.fill_between(coverage, mean-sd, mean+sd, color=COLORS[model], alpha=.13, linewidth=0)
    ax.axhline(.1, color=INK, ls="--", lw=1)
    ax.axvline(.8, color=INK, ls=":", lw=1)
    ax.set(xlim=(0, 1), ylim=(0, .27), xlabel="Coverage", ylabel="Error rate among retained images")
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    clean(ax)
    ax.legend(frameon=False, loc="upper left", ncols=3)
    save(fig, output / "coverage.png")


def data_and_masks(scores, output):
    fig, (left, right) = plt.subplots(1, 2, figsize=(11.6, 4.6), layout="constrained")
    for model, name in NAMES.items():
        points = [scores[f"{model}_s0_p{percent}"]["macro_f1"] for percent in (10, 25, 50)]
        left.plot([10, 25, 50, 100], points + [scores[f"{model}_s0"]["macro_f1"]],
                  marker="o", color=COLORS[model], lw=2, label=name)
    left.set(title="Nested training subsets", xlabel="Training data (%)",
             xticks=[10, 25, 50, 100], ylim=(.24, .62), ylabel="Test macro-F1")
    left.legend(frameon=False, loc="lower right")
    keys = ["majority", "cnn_s0_border", "cnn_s0_center", "cnn_s0"]
    for shift, metric, label, color in [(-.18, "acc", "Accuracy", "#537899"),
                                        (.18, "macro_f1", "Macro-F1", COLORS["cnn"])]:
        bars = right.bar(np.arange(4) + shift, [scores[key][metric] for key in keys],
                         width=.34, label=label, color=color)
        right.bar_label(bars, fmt="%.3f", padding=3, fontsize=9)
    right.set(title="CNN input masks", xticks=np.arange(4),
              xticklabels=["Majority", "Border", "Center", "Full"], ylim=(0, 1))
    right.legend(frameon=False, ncols=2, loc="upper left")
    clean(left)
    clean(right)
    save(fig, output / "ablations.png")


def table(headers, rows):
    lines = [headers, ["---"] + ["---:"] * (len(headers)-1), *rows]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


def mean_sd(values, digits=4):
    return f"{np.mean(values):.{digits}f} ± {np.std(values):.{digits}f}"


def tables(paths, results, arrays, reference, scores):
    values = {}
    size = [np.bincount(arrays[split + "_y"]) for split in ("train", "val", "test")]
    values["分布"] = table(["类别", "训练", "验证", "测试"], list(zip(CLASSES, *size)))
    performance, resources = [], []
    for model, label in NAMES.items():
        verify = []
        for seed in range(3):
            item = read(paths[f"{model}_s{seed}"] / "metrics.json")
            row = [seed, item["device"].upper(), item["best_epoch"], f"{item['best_val_macro_f1']:.4f}"]
            for metric in ("acc", "macro_f1"):
                value = item[metric]
                ref = reference[model]["seeds"][str(seed)][metric]
                row.extend([f"{value:.4f}", f"{ref:.4f}", f"{value-ref:+.5f}"])
            verify.append(row)
            seconds = item["training_seconds"]
            gpu = item["peak_cuda_allocated_bytes"]
            resources.append([f"{label} · {seed}", item["device"].upper(), f"{seconds/40:.1f}",
                              f"{seconds/60:.2f}", f"{item['seconds']/60:.2f}",
                              f"{item['peak_process_memory_bytes']/2**20:.1f}", f"{gpu/2**20:.1f}" if gpu else "—"])
        values[label] = table(["种子", "设备", "最佳轮", "验证 F1", "Acc", "参考", "ΔAcc",
                               "宏 F1", "参考", "ΔF1"], verify)
        performance.append([label] + [mean_sd([item[key] for item in results[model]]) for key in
                                      ("acc", "bacc", "macro_f1", "auc_ovr", "ece")])
    values["开销"] = table(["模型 · 种子", "设备", "秒/轮", "训练 min", "总计 min", "内存 MiB", "显存 MiB"], resources)
    values["主表"] = table(["模型", "Accuracy", "Balanced accuracy", "Macro-F1", "AUC (OvR)", "ECE"], performance)
    values["召回"] = table(["真实类别", *NAMES.values()], [
        [c] + [mean_sd([v["per_class_recall"][i] for v in results[m]]) for m in NAMES]
        for i, c in enumerate(CLASSES)])
    values["黑色素瘤"] = table(["模型", "AUC (mel)", "敏感度", "特异度"], [
        [label] + [mean_sd([v[key] for v in results[m]]) for key in
                   ("auc_mel", "mel_sensitivity", "mel_specificity")] for m, label in NAMES.items()])
    values["校准"] = table(["模型", "温度 T", "原始 ECE", "缩放后 ECE", "图/秒"], [
        [label] + [mean_sd([v[key] for v in results[m]], 1 if key == "images_per_second" else 4)
                   for key in ("temperature", "ece", "temperature_scaled_ece", "images_per_second")]
        for m, label in NAMES.items()])
    values["弃权"] = table(["模型", "风险 <10% 的最大覆盖率（%）", "覆盖 80% 时的风险（%）"], [
        [label] + [mean_sd([100*v[key] for v in results[m]], 2)
                   for key in ("max_coverage_below_10pct_risk", "risk_at_80pct_coverage")]
        for m, label in NAMES.items()])
    values["数据量"] = table(["训练集占比", "图像数", *NAMES.values()], [
        [f"{p}%", round(len(arrays["train_y"])*p/100)] +
        [f"{scores[m + '_s0' + (f'_p{p}' if p < 100 else '')]['macro_f1']:.4f}" for m in NAMES]
        for p in (10, 25, 50, 100)])
    ablations = [("多数类 nv", "majority"), ("MLP 256", "mlp_s0"), ("MLP 512", "mlp_s0_wide"),
                 ("ViT 完整", "vit_s0"), ("ViT 无位置编码", "vit_s0_no_position"),
                 ("CNN 完整", "cnn_s0"), ("CNN 仅边框", "cnn_s0_border"), ("CNN 仅中心", "cnn_s0_center")]
    values["消融"] = table(["条件", "Accuracy", "Macro-F1"], [
        [name, f"{scores[key]['acc']:.4f}", f"{scores[key]['macro_f1']:.4f}"] for name, key in ablations])
    return values


def generate(paths, root):
    output = root / "figures" / "report"
    output.mkdir(parents=True, exist_ok=True)
    results = {m: [read(root / "runs" / f"{m}_s{s}_infer" / "metrics.json") for s in range(3)] for m in NAMES}
    arrays = load_arrays(root.parent / "assignment5-data" / "dermamnist_28.npz")
    reference = read(root.parent / "assignment5-data" / "baseline_scores.json")
    scores = read(root / "figures" / "ablations" / "ablation_scores.json")
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 11, "axes.titleweight": "bold",
                         "axes.titlepad": 11, "text.color": INK, "axes.labelcolor": INK,
                         "axes.edgecolor": "#b4c3ce", "xtick.color": INK, "ytick.color": INK}):
        distribution(arrays, output)
        learning_curves(paths, output)
        confusion(results, output)
        reliability(results, output)
        coverage_curves(root, arrays["test_y"], output)
        data_and_masks(scores, output)
    sections = tables(paths, results, arrays, reference, scores)
    checks = []
    for name in ("cnn_s1", "cnn_s2", "vit_s2"):
        model, seed = name.split("_s")
        first_path = root / "runs" / name / "metrics.json"
        if not first_path.is_file():
            continue
        first, repeat = read(first_path), read(paths[name] / "metrics.json")
        if first["device"] != "cuda" or repeat["device"] != "cpu":
            continue
        ref = reference[model]["seeds"][seed]["macro_f1"]
        f1, second = first["macro_f1"], repeat["macro_f1"]
        checks.append([f"{NAMES[model]} · {seed}", f"{first['acc']:.4f}", f"{f1:.4f}",
                       f"{ref:.4f}", f"{f1-ref:+.5f}", f"{second:.4f}", f"{second-ref:+.5f}"])
    if checks:
        sections["设备复查"] = table(["实验", "首轮 GPU Acc", "首轮 GPU F1", "参考 F1",
                                     "首轮 ΔF1", "复查 CPU F1", "复查 ΔF1"], checks)
    # A retrospective example for the discussion. Use raw seed-0 probabilities.
    pred = np.genfromtxt(root / "preds" / "vit_s0.csv", delimiter=",", names=True)
    labels = arrays["test_y"] == CLASSES.index("mel")
    order = np.argsort(-pred["confidence"], kind="stable")
    referral = []
    for k in (len(order), round(0.8 * len(order))):
        kept = order[:k]
        actual = labels[kept]
        flag = pred["prob_mel"][kept] >= 0.5
        deferred = len(order) - k
        referral.append([k, deferred, labels[order[k:]].sum(), (actual & flag).sum(),
                         (~actual & flag).sum(), (actual & ~flag).sum(), deferred + flag.sum()])
    sections["转诊模拟"] = table(["保留数", "弃权数", "弃权中 mel", "保留中真阳性",
                                  "保留中假阳性", "保留中漏检", "转诊总数"], referral)
    text = "\n\n".join(f"## {title}\n\n{body}" for title, body in sections.items())
    (root / "runs" / "report_tables.md").write_text(text + "\n", encoding="utf-8")
    print(f"Report figures saved to {output}")
