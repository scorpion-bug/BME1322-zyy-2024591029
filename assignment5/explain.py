"""Export and audit Grad-CAM and attention rollout on the official test split."""
import argparse
import copy
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from torch.nn import functional as F

from data import CLASSES, DEFAULT_DATA, build_transform, load_arrays
from models import build_model
from PIL import Image


def load_run(checkpoint_path, predictions_path, labels, name):
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    if checkpoint["model_name"] != name or checkpoint["classes"] != CLASSES:
        raise ValueError(f"Unexpected model or class encoding in {checkpoint_path}")
    model = build_model(name, **checkpoint["model_kwargs"])
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()
    transform = build_transform(mean=checkpoint["mean"], std=checkpoint["std"])
    with predictions_path.open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    if [int(row["index"]) for row in rows] != list(range(len(labels))):
        raise ValueError(f"Prediction indices must match the complete test split in {predictions_path}")
    probs = np.array([[float(row[f"prob_{label}"]) for label in CLASSES] for row in rows])
    predictions = np.array([int(row["pred"]) for row in rows])
    confidence = np.array([float(row["confidence"]) for row in rows])
    if (not np.isfinite(probs).all() or np.max(np.abs(probs.sum(1) - 1)) >= 1e-5
            or not np.array_equal(probs.argmax(1), predictions)
            or not np.allclose(probs.max(1), confidence, rtol=0, atol=1e-8)):
        raise ValueError(f"Inconsistent predictions in {predictions_path}")
    return model, transform, probs, predictions, confidence


def gradcam(model, images, classes):
    captured = {}

    def keep_gradient(gradient):
        captured["gradient"] = gradient.detach()

    def keep_features(_module, _inputs, features):
        captured["features"] = features.detach()
        features.register_hook(keep_gradient)

    handle = model.gradcam_layer.register_forward_hook(keep_features)
    try:
        with torch.enable_grad():
            images = images.detach().requires_grad_(True)
            logits = model(images)
            targets = logits.gather(1, classes[:, None]).sum()
            torch.autograd.grad(targets, images)
    finally:
        handle.remove()
    features, gradients = captured["features"], captured["gradient"]
    weights = gradients.mean(dim=(-2, -1), keepdim=True)
    pre_relu = (features * weights).sum(dim=1)
    heatmap = pre_relu.relu()
    # GAP + linear gives a separate closed form for this architecture.
    analytical_weights = model.head.weight.detach()[classes] / (features.shape[-2] * features.shape[-1])
    expected = torch.einsum("bchw,bc->bhw", features, analytical_weights)
    return logits.detach(), heatmap, {
        "pre_relu_max_error": float((pre_relu - expected).abs().max()),
        "relu_max_error": float((heatmap - expected.relu()).abs().max()),
        "gradient_max_error": float((gradients - analytical_weights[:, :, None, None]).abs().max()),
    }


@torch.no_grad()
def rollout(model, images):
    logits, attentions = model(images, return_attention=True)
    identity = torch.eye(attentions[0].shape[-1], dtype=attentions[0].dtype)
    product = identity.expand(images.shape[0], -1, -1)
    corrected_layers = []
    for attention in attentions:
        corrected = attention + identity
        corrected = corrected / corrected.sum(dim=-1, keepdim=True)
        corrected_layers.append(corrected)
        product = corrected @ product
    # Independently propagate only the CLS row from the last layer to the first.
    cls_row = identity[0].expand(images.shape[0], 1, -1)
    for corrected in reversed(corrected_layers):
        cls_row = cls_row @ corrected
    return logits, product[:, 0, 1:].reshape(-1, model.grid, model.grid), {
        "attention_layers": len(corrected_layers),
        "rollout_row_sum_max_error": float((product.sum(-1) - 1).abs().max()),
        "cls_row_max_error": float((product[:, :1] - cls_row).abs().max()),
    }


def scale_maps(maps):
    enlarged = F.interpolate(maps[:, None], size=(28, 28), mode="bilinear", align_corners=False)[:, 0]
    minimum = maps.amin(dim=(-2, -1), keepdim=True)
    span = maps.amax(dim=(-2, -1), keepdim=True) - minimum
    denominator = torch.where(span > 0, span, 1)
    return ((maps - minimum) / denominator).numpy(), ((enlarged - minimum) / denominator).numpy()


def select_examples(predictions, confidence, labels):
    correct = np.flatnonzero(predictions == labels)
    wrong = np.flatnonzero(predictions != labels)
    if len(correct) < 4 or len(wrong) < 2:
        raise ValueError("Need four correct and two incorrect predictions")
    return {
        "correct_high": correct[np.argsort(-confidence[correct], kind="stable")[:2]].tolist(),
        "correct_low": correct[np.argsort(confidence[correct], kind="stable")[:2]].tolist(),
        "incorrect": wrong[np.argsort(-confidence[wrong], kind="stable")[:2]].tolist(),
    }


def render_triptych(image, heatmap, title, path):
    fig, axes = plt.subplots(1, 3, figsize=(8.5, 3.4), layout="constrained")
    axes[0].imshow(image, interpolation="nearest")
    heat = axes[1].imshow(heatmap, cmap="magma", vmin=0, vmax=1)
    axes[2].imshow(image, interpolation="nearest")
    axes[2].imshow(heatmap, cmap="magma", vmin=0, vmax=1, alpha=0.4)
    for axis, name in zip(axes, ("Input image", "Attribution", "Overlay (alpha 0.4)")):
        axis.set_title(name)
        axis.set_axis_off()
    fig.colorbar(heat, ax=axes[1], fraction=0.045)
    fig.suptitle(title)
    fig.supxlabel("Per-map min–max on the 7×7 grid; bilinear upsampling to 28×28.", fontsize=9)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def render_comparison(images, indices, labels, rendered, path):
    fig, axes = plt.subplots(len(indices), 3, figsize=(8, 2.65 * len(indices)), layout="constrained")
    for row, index in zip(axes, indices):
        row[0].imshow(images[index], interpolation="nearest")
        row[0].set_title(f"#{index} | true {CLASSES[labels[index]]}")
        for axis, model_name, name in zip(row[1:], ("cnn", "vit"), ("Grad-CAM", "Rollout")):
            item = rendered[model_name][index]
            heat = axis.imshow(item["grid"], interpolation="nearest", cmap="magma", vmin=0, vmax=1)
            axis.set_title(f"{name} | {CLASSES[item['prediction']]} ({item['confidence']:.2f})")
        for axis in row:
            axis.set_axis_off()
    fig.colorbar(heat, ax=axes[:, 1:], fraction=0.035)
    fig.supxlabel("Native 7×7 grids with independent min–max scaling. Compare spatial patterns.", fontsize=9)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def check_zero(model, transform, target, out_dir):
    zeros = torch.zeros(3, 28, 28)
    black = transform(Image.fromarray(np.zeros((28, 28, 3), dtype=np.uint8)))
    classes = torch.full((2,), target, dtype=torch.long)
    _, maps, checks = gradcam(model, torch.stack([zeros, black]), classes)
    # A constant image can gain edges from convolutional zero padding once
    # BatchNorm produces a nonzero constant intermediate activation.
    diagnostic = copy.deepcopy(model)
    for module in diagnostic.modules():
        if isinstance(module, torch.nn.Conv2d):
            module.padding_mode = "replicate"
    _, replicate_maps, _ = gradcam(diagnostic, zeros[None], classes[:1])
    maps = torch.cat([maps, replicate_maps])
    fig, axes = plt.subplots(1, 3, figsize=(9.5, 3.2), layout="constrained")
    results = {}
    vmax = max(float(maps.max()), 1e-8)
    names = ("zero_model_input", "black_rgb_input", "zero_input_replicate_padding")
    for name, axis, heatmap in zip(names, axes, maps):
        plot = axis.imshow(heatmap.numpy(), cmap="magma", interpolation="nearest", vmin=0, vmax=vmax)
        span = float(heatmap.max() - heatmap.min())
        results[name] = {"min": float(heatmap.min()), "max": float(heatmap.max()),
                         "range": span, "near_constant_at_1e-4": span <= 1e-4}
        axis.set_title(name.replace("_", " "))
        axis.set_axis_off()
    fig.colorbar(plot, ax=axes, fraction=0.04)
    fig.suptitle(f"Grad-CAM zero-input audit | target {CLASSES[target]} | raw values")
    fig.savefig(out_dir / "gradcam_zero_input.png", dpi=160)
    plt.close(fig)
    return {"target": CLASSES[target], **results, **checks}


def run(args):
    torch.set_num_threads(args.threads)
    arrays = load_arrays(args.data)
    images, labels = arrays["test_x"], arrays["test_y"]
    runs = {name: load_run(getattr(args, f"{name}_ckpt"), getattr(args, f"{name}_preds"), labels, name)
            for name in ("cnn", "vit")}
    cases = {name: select_examples(run[3], run[4], labels) for name, run in runs.items()}
    paired_indices = [indices[0] for indices in cases["cnn"].values()]
    args.out.mkdir(parents=True, exist_ok=True)
    rendered, manifest = {}, {"split": "test", "normalization": "per-map min-max on native 7×7",
                              "paired_indices": paired_indices, "models": {}}
    for name, (model, transform, probs, predictions, confidence) in runs.items():
        indices = sorted(set(paired_indices) | {i for group in cases[name].values() for i in group})
        inputs = torch.stack([transform(Image.fromarray(images[i])) for i in indices])
        classes = torch.as_tensor(predictions[indices])
        if name == "cnn":
            logits, maps, checks = gradcam(model, inputs, classes)
        else:
            logits, maps, checks = rollout(model, inputs)
        max_error = float(np.abs(logits.softmax(1).numpy() - probs[indices]).max())
        if (max_error >= 1e-6 or not np.array_equal(logits.argmax(1).numpy(), predictions[indices])
                or maps.shape != (len(indices), 7, 7) or not torch.isfinite(maps).all()
                or bool((maps < 0).any())
                or max(value for key, value in checks.items() if key.endswith("error")) >= 1e-5):
            raise ValueError(f"{name} attribution verification failed: probability error {max_error}, {checks}")
        grids, upsampled = scale_maps(maps)
        rendered[name] = {i: {"grid": grid, "map": heatmap, "prediction": int(predictions[i]),
                              "confidence": float(confidence[i])}
                          for i, grid, heatmap in zip(indices, grids, upsampled)}
        examples = []
        for group, group_indices in cases[name].items():
            for i in group_indices:
                item = rendered[name][i]
                filename = f"{name}_{group}_{i:04d}.png"
                behavior = group.replace("_", " ")
                title = (f"{name.upper()} | #{i} | {behavior} | true {CLASSES[labels[i]]}"
                         f" | predicted {CLASSES[item['prediction']]} ({confidence[i]:.3f})")
                render_triptych(images[i], item["map"], title, args.out / filename)
                examples.append({"index": i, "group": group, "truth": CLASSES[labels[i]],
                                 "predicted": CLASSES[predictions[i]], "confidence": float(confidence[i]),
                                 "file": filename})
        manifest["models"][name] = {"examples": examples, "evaluated_indices": indices,
                                    "max_probability_error_against_csv": max_error, **checks}
    render_comparison(images, paired_indices, labels, rendered, args.out / "same_image_comparison.png")
    cnn, transform, _, predictions, _ = runs["cnn"]
    manifest["gradcam_zero_input"] = check_zero(cnn, transform, int(predictions[paired_indices[0]]), args.out)
    (args.out / "verification.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for model in ("cnn", "vit"):
        parser.add_argument(f"--{model}-ckpt", type=Path, required=True)
        parser.add_argument(f"--{model}-preds", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    run(args)


if __name__ == "__main__":
    main()
