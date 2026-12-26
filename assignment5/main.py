"""Run HW5 from the repository root, reusing completed experiments."""
import argparse
import csv
import subprocess
import sys

import numpy as np

from ablations import MODELS, ROOT, RUNS, complete, ensure_run, read_json
import ablations
import train


def main_runs(stage, device):
    paths = {}
    rechecks = sorted(RUNS.glob("cpu_recheck_*"), reverse=True)
    for model in MODELS:
        for seed in range(3):
            name = f"{model}_s{seed}"
            options = train.parse_args(["--model", model, "--seed", str(seed)])
            folder = RUNS / name
            candidates = [folder, *sorted(RUNS.glob(name + "_retry_*"))]
            if stage == "infer":
                path = next((p for p in candidates if (p / "best.pt").is_file()), None)
                if path is None:
                    raise FileNotFoundError(f"Missing checkpoint for {name}")
            else:
                path = ensure_run(folder, model, seed, [], device)
            # Fixed CPU replication cases. Keep original results for the comparison.
            if name in {"cnn_s1", "cnn_s2", "vit_s2"}:
                for root in rechecks:
                    if complete(root / name, options):
                        path = root / name
                        break
                else:
                    if stage == "all" and read_json(path / "config.json")["device"] == "cuda":
                        path = ensure_run(RUNS / "cpu_recheck_main" / name, model, seed, [], "cpu")
            paths[name] = path
    return paths


def infer_all(paths):
    import infer
    import torch
    torch.set_num_threads(4)
    summary = {}
    for name, folder in paths.items():
        write_csv = name.endswith("_s0")
        output = ROOT / "preds" if write_csv else RUNS / f"{name}_infer"
        args = argparse.Namespace(ckpt=folder / "best.pt", device="cpu", threads=4,
                                  split="test", data=train.DEFAULT_DATA, batch_size=256,
                                  out=output / f"{name}.csv", mel_threshold=0.5,
                                  metrics_out=RUNS / f"{name}_infer" / "metrics.json",
                                  figures_dir=ROOT / "figures")
        infer.run(args)
        with args.out.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if len(rows) != 2005:
            raise ValueError(f"Unexpected test count for {name}")
        for i, row in enumerate(rows):
            probabilities = np.array([float(row[f"prob_{c}"]) for c in train.CLASSES])
            if (int(row["index"]) != i or not np.isfinite(probabilities).all()
                    or abs(probabilities.sum() - 1) >= 1e-5
                    or int(row["pred"]) != probabilities.argmax()
                    or abs(float(row["confidence"]) - probabilities.max()) >= 1e-6):
                raise ValueError(f"Invalid prediction for {name} at row {i}")
        summary[name] = read_json(args.metrics_out)
    aggregate = {}
    for model in MODELS:
        values = [summary[f"{model}_s{seed}"] for seed in range(3)]
        aggregate[model] = {}
        for metric in ("acc", "bacc", "macro_f1", "auc_ovr", "auc_mel", "ece",
                       "per_class_recall", "mel_sensitivity", "mel_specificity",
                       "temperature_scaled_ece", "risk_at_80pct_coverage"):
            scores = np.array([entry[metric] for entry in values])
            aggregate[model][metric] = {"mean": scores.mean(axis=0).tolist(),
                                        "std": scores.std(axis=0).tolist()}
    train.save_json(RUNS / "inference_summary.json", aggregate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["all", "infer", "figures"], required=True)
    parser.add_argument("--device", choices=["cpu", "cuda", "auto"], default="auto")
    args = parser.parse_args()
    paths = main_runs("infer" if args.stage == "figures" else args.stage, args.device)
    if args.stage == "all":
        ablations.run(args.device, {model: paths[f"{model}_s0"] for model in MODELS})
    if args.stage != "figures":
        infer_all(paths)
    if args.stage == "all":
        subprocess.run([sys.executable, str(ROOT / "explain.py"),
                        "--cnn-ckpt", str(paths["cnn_s0"] / "best.pt"),
                        "--vit-ckpt", str(paths["vit_s0"] / "best.pt"),
                        "--cnn-preds", str(ROOT / "preds" / "cnn_s0.csv"),
                        "--vit-preds", str(ROOT / "preds" / "vit_s0.csv"),
                        "--out", str(ROOT / "figures" / "attribution")], check=True)
    if args.stage in ("all", "figures"):
        from report_figures import generate
        generate(paths, ROOT)


if __name__ == "__main__":
    main()
