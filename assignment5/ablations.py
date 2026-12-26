"""Seed-0 comparisons. Reuse completed runs and retain interrupted attempts."""
import argparse
import json
from pathlib import Path

import torch

import train
from data import DEFAULT_DATA

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
MODELS = ("mlp", "cnn", "vit")


def jobs():
    yield "mlp_s0_wide", "mlp", ["--hidden", "512"]
    for percent in (10, 25, 50):
        for model in MODELS:
            yield f"{model}_s0_p{percent}", model, ["--train-percent", str(percent)]
    yield "vit_s0_no_position", "vit", ["--no-position"]
    for mask in ("border", "center"):
        yield f"cnn_s0_{mask}", "cnn", ["--mask", mask]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def complete(folder, args):
    if not all((folder / name).is_file() for name in ("metrics.json", "config.json", "log.csv", "best.pt")):
        return False
    try:
        config = read_json(folder / "config.json")
        result = read_json(folder / "metrics.json")
    except json.JSONDecodeError:
        return False
    return (config["epochs"] == 40 and not config["smoke_test"] and config["num_workers"] == 4
            and config["model"] == result["model"] == args.model
            and config["seed"] == result["seed"] == args.seed
            and config["model_kwargs"].get("hidden", 256) == args.hidden
            and config.get("train_percent", 100) == args.train_percent
            and config.get("mask", "none") == args.mask
            and config.get("no_position", False) == args.no_position
            and len((folder / "log.csv").read_text().splitlines()) == 41
            and (folder / "best.pt").stat().st_size > 0 and "macro_f1" in result)


def ensure_run(folder, model, seed, options, device):
    args = train.parse_args(["--model", model, "--seed", str(seed), "--device", device,
                             "--num-workers", "4", "--eval-workers", "0", "--threads", "4",
                             "--out-dir", str(folder), *options])
    folder.parent.mkdir(parents=True, exist_ok=True)
    attempts = [folder, *sorted(folder.parent.glob(folder.name + "_retry_*"))]
    for attempt in attempts:
        if complete(attempt, args):
            print(f"Reusing {attempt}", flush=True)
            return attempt
    # Reserve a fresh directory. Keep partial logs and checkpoints available for inspection.
    candidate = folder
    retry = 0
    while candidate.exists():
        retry += 1
        candidate = folder.with_name(f"{folder.name}_retry_{retry:03d}")
    candidate.mkdir()
    args.out_dir = candidate
    train.run(args)
    if not complete(candidate, args):
        raise RuntimeError(f"Incomplete training results in {candidate}")
    return candidate


def plot_results(paths, base, output, data=DEFAULT_DATA):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image
    from data import CLASSES, build_transform, load_arrays
    from explain import rollout, scale_maps
    from models import build_model

    output.mkdir(parents=True, exist_ok=True)
    results = {key: read_json(folder / "metrics.json") for key, folder in paths.items()}
    full = {name: read_json(folder / "metrics.json") for name, folder in base.items()}
    fig, ax = plt.subplots(figsize=(7, 4))
    for name in MODELS:
        scores = [results[f"{name}_s0_p{p}"]["macro_f1"] for p in (10, 25, 50)]
        ax.plot([10, 25, 50, 100], scores + [full[name]["macro_f1"]], "o-", label=name.upper())
    ax.set(xlabel="Training data (%)", ylabel="Test macro-F1", xticks=[10, 25, 50, 100])
    ax.legend()
    fig.savefig(output / "data_curve.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    arrays = load_arrays(data)
    labels = arrays["test_y"]
    comparisons = {**results, **{f"{m}_s0": row for m, row in full.items()}}
    majority = int(torch.as_tensor(arrays["train_y"]).bincount().argmax())
    proportion = float((labels == majority).mean())
    comparisons["majority"] = {"acc": proportion, "macro_f1": 2 * proportion / (1 + proportion) / 7}
    summary = {name: {key: row[key] for key in ("acc", "macro_f1")} for name, row in comparisons.items()}
    train.save_json(output / "ablation_scores.json", summary)
    for name, row in summary.items():
        print(f"{name}: accuracy={row['acc']:.4f} macro-F1={row['macro_f1']:.4f}")

    indices = [449, 968, 1669]
    fig, axes = plt.subplots(3, 3, figsize=(8, 8), layout="constrained")
    for row, index in zip(axes, indices):
        row[0].imshow(arrays["test_x"][index])
        row[0].set_title(f"#{index} | true {CLASSES[labels[index]]}")
    for col, (name, folder) in enumerate([("ViT", base["vit"]), ("No position", paths["vit_s0_no_position"])], 1):
        ckpt = torch.load(folder / "best.pt", map_location="cpu", weights_only=True)
        model = build_model("vit", **ckpt["model_kwargs"])
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        if col == 2 and torch.count_nonzero(model.pos_embed).item():
            raise ValueError("Frozen position embedding changed")
        transform = build_transform(mean=ckpt["mean"], std=ckpt["std"])
        inputs = torch.stack([transform(Image.fromarray(arrays["test_x"][i])) for i in indices])
        logits, maps, _ = rollout(model, inputs)
        grids, _ = scale_maps(maps)
        for row, grid, pred in zip(axes, grids, logits.argmax(1).tolist()):
            heat = row[col].imshow(grid, interpolation="nearest", vmin=0, vmax=1, cmap="magma")
            row[col].set_title(f"{name} | {CLASSES[pred]}")
    for ax in axes.flat:
        ax.set_axis_off()
    fig.colorbar(heat, ax=axes[:, 1:], fraction=0.04)
    fig.supxlabel("Attention rollout, 7×7 grids, per-image min–max")
    fig.savefig(output / "position_rollout.png", dpi=160)
    plt.close(fig)


def run(device, base):
    paths = {}
    tasks = list(jobs())
    for index, (name, model, options) in enumerate(tasks, 1):
        print(f"[{index}/{len(tasks)}] {name}", flush=True)
        paths[name] = ensure_run(RUNS / "ablations" / name, model, 0, options, device)
    plot_results(paths, base, ROOT / "figures" / "ablations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda", "auto"], default="auto")
    args = parser.parse_args()
    base = {name: RUNS / f"{name}_s0" for name in MODELS}
    for name, folder in base.items():
        if not complete(folder, train.parse_args(["--model", name])):
            parser.error(f"Missing full-data seed 0 run: {folder}")
    run(args.device, base)
