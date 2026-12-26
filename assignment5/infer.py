"""Rebuild a trained classifier and export predictions and calibration results."""
import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from sklearn.metrics import balanced_accuracy_score, confusion_matrix, f1_score, recall_score, roc_auc_score
from torch.nn.functional import cross_entropy
from torch.utils.data import DataLoader

from data import CLASSES, DEFAULT_DATA, DermaDataset, load_arrays
from models import build_model


@torch.no_grad()
def predict_logits(model, arrays, split, checkpoint, device, batch_size):
    dataset = DermaDataset(arrays[f"{split}_x"], arrays[f"{split}_y"],
                           mean=checkpoint["mean"], std=checkpoint["std"],
                           mask=checkpoint.get("config", {}).get("mask", "none"))
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)
    batches = []
    started = perf_counter()
    for images, _ in loader:
        batches.append(model(images.to(device)).cpu())
    return torch.cat(batches), dataset.labels, perf_counter() - started


def fit_temperature(logits, target):
    logits = logits.double()
    target = torch.as_tensor(target)
    log_temperature = torch.zeros((), dtype=torch.double, requires_grad=True)
    optimizer = torch.optim.LBFGS([log_temperature], line_search_fn="strong_wolfe")

    def loss():
        optimizer.zero_grad()
        value = cross_entropy(logits / log_temperature.exp(), target)
        value.backward()
        return value

    optimizer.step(loss)
    return log_temperature.detach().exp().item()


def reliability(probabilities, labels):
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == labels
    edges = np.linspace(0, 1, 16)
    groups = np.searchsorted(edges[1:], confidence, side="left")
    bins = []
    for index in range(15):
        mask = groups == index
        count = int(mask.sum())
        bins.append({
            "lower": float(edges[index]), "upper": float(edges[index + 1]),
            "count": count, "confidence": float(confidence[mask].mean()) if count else None,
            "accuracy": float(correct[mask].mean()) if count else None,
        })
    ece = sum(b["count"] * abs(b["accuracy"] - b["confidence"]) for b in bins if b["count"])
    return bins, ece / len(labels)


def risk_coverage(probabilities, labels):
    confidence = probabilities.max(axis=1)
    order = np.argsort(-confidence, kind="stable")
    errors = (probabilities.argmax(axis=1) != labels)[order]
    retained = np.arange(1, len(labels) + 1)
    return retained / len(labels), np.cumsum(errors) / retained


def write_plots(directory, stem, original, calibrated, coverage, risk):
    directory.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], "--", color="0.5")
    for bins, label in [(original, "Original"), (calibrated, "Temperature scaled")]:
        populated = [item for item in bins if item["count"]]
        ax.plot([item["confidence"] for item in populated],
                [item["accuracy"] for item in populated], "o-", label=label)
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Mean confidence", ylabel="Accuracy")
    ax.legend()
    fig.savefig(directory / f"{stem}_reliability.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot(coverage, risk)
    ax.axhline(0.1, color="0.5", linestyle="--")
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="Coverage", ylabel="Error rate")
    fig.savefig(directory / f"{stem}_risk_coverage.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def run(args):
    device = torch.device("cuda" if args.device == "auto" and torch.cuda.is_available()
                          else "cpu" if args.device == "auto" else args.device)
    if args.threads is not None:
        torch.set_num_threads(args.threads)
    checkpoint = torch.load(args.ckpt, map_location="cpu", weights_only=True)
    classes = checkpoint["classes"]
    if len(classes) != len(CLASSES) or set(classes) != set(CLASSES):
        raise ValueError(f"Unexpected checkpoint class order: {classes}")
    model = build_model(checkpoint["model_name"], **checkpoint["model_kwargs"]).to(device)
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()

    arrays = load_arrays(args.data)
    logits, labels, seconds = predict_logits(model, arrays, args.split, checkpoint, device, args.batch_size)
    # Dataset labels use the course encoding. Probability columns use the checkpoint encoding.
    to_checkpoint = np.array([classes.index(name) for name in CLASSES])
    labels = to_checkpoint[labels]
    if args.split == "val":
        val_logits, val_labels = logits, labels
    else:
        val_logits, val_labels, _ = predict_logits(model, arrays, "val", checkpoint, device, args.batch_size)
        val_labels = to_checkpoint[val_labels]
    temperature = fit_temperature(val_logits, val_labels)

    probabilities = logits.float().softmax(dim=1).numpy()[:, to_checkpoint]
    calibrated = (logits.double() / temperature).softmax(dim=1).numpy()[:, to_checkpoint]
    labels = np.array([CLASSES.index(name) for name in classes])[labels]
    predicted = probabilities.argmax(axis=1)
    errors = np.abs(probabilities.sum(axis=1, dtype=np.float64) - 1)
    if not np.isfinite(probabilities).all() or errors.max() >= 1e-5:
        raise ValueError("Predicted probabilities violate the required row sum tolerance")

    bins, ece = reliability(probabilities, labels)
    calibrated_bins, calibrated_ece = reliability(calibrated, labels)
    coverage, risk = risk_coverage(probabilities, labels)
    melanoma = labels == CLASSES.index("mel")
    detected = probabilities[:, CLASSES.index("mel")] >= args.mel_threshold
    order = list(range(len(CLASSES)))
    metrics = {
        "model": checkpoint["model_name"], "seed": checkpoint["seed"], "split": args.split,
        "device": str(device), "inference_seconds": seconds, "images_per_second": len(labels) / seconds,
        "acc": float((predicted == labels).mean()),
        "bacc": float(balanced_accuracy_score(labels, predicted)),
        "macro_f1": float(f1_score(labels, predicted, labels=order, average="macro", zero_division=0)),
        "per_class_recall": recall_score(labels, predicted, labels=order, average=None, zero_division=0).tolist(),
        "auc_ovr": float(roc_auc_score(labels, probabilities, labels=order, multi_class="ovr", average="macro")),
        "auc_mel": float(roc_auc_score(melanoma, probabilities[:, CLASSES.index("mel")])),
        "mel_threshold": args.mel_threshold,
        "mel_sensitivity": float(detected[melanoma].mean()),
        "mel_specificity": float((~detected[~melanoma]).mean()),
        "confusion": confusion_matrix(labels, predicted, labels=order).tolist(),
        "ece": ece, "temperature": temperature, "temperature_fit_split": "val",
        "temperature_scaled_ece": calibrated_ece, "reliability_bins": bins,
        "temperature_scaled_reliability_bins": calibrated_bins,
        "max_coverage_below_10pct_risk": float(coverage[risk < 0.1].max(initial=0)),
        "risk_at_80pct_coverage": float(risk[np.searchsorted(coverage, 0.8)]),
        "max_probability_row_sum_error": float(errors.max()),
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(["index", *(f"prob_{name}" for name in CLASSES), "pred", "confidence"])
        for index, (row, label) in enumerate(zip(probabilities, predicted)):
            writer.writerow([index, *(format(value, ".10g") for value in row),
                             label, format(row[label], ".10g")])
    metrics_out = args.metrics_out or args.out.with_suffix("") / "metrics.json"
    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    metrics_out.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    if args.figures_dir:
        write_plots(args.figures_dir, args.out.stem, bins, calibrated_bins, coverage, risk)
    print(f"{args.split}: {len(labels)} images, accuracy={metrics['acc']:.6f}, "
          f"macro-F1={metrics['macro_f1']:.6f}, {metrics['images_per_second']:.1f} images/s on {device}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ckpt", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--split", choices=["train", "val", "test"], default="test")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--metrics-out", type=Path)
    parser.add_argument("--figures-dir", type=Path)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--threads", type=int)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--mel-threshold", type=float, default=0.5)
    args = parser.parse_args()
    if args.batch_size < 1 or (args.threads is not None and args.threads < 1):
        parser.error("batch size and thread count must be positive")
    if not 0 <= args.mel_threshold <= 1:
        parser.error("mel threshold must be between zero and one")
    run(args)


if __name__ == "__main__":
    main()
