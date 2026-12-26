"""Assignment 5 training, following the supplied baselines.py protocol.

Example: python assignment5/train.py --model mlp --seed 0
Short pipeline check: add --smoke-test (not valid for reproduction results).
"""
import argparse
import copy
import csv
import ctypes
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from sklearn.metrics import (balanced_accuracy_score, confusion_matrix,
                             f1_score, recall_score, roc_auc_score)
from torch.utils.data import DataLoader, Subset

from data import CLASSES, MEAN, STD, DEFAULT_DATA, make_loaders
from models import build_model, count_parameters


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


@torch.no_grad()
def predict(model, loader, device):
    model.eval()
    probabilities, labels = [], []
    for images, targets in loader:
        logits = model(images.to(device))
        probabilities.append(F.softmax(logits.float(), dim=1).cpu())
        labels.append(targets)
    return torch.cat(probabilities).numpy(), torch.cat(labels).numpy()


def ece(probabilities, labels, bins=15):
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == labels
    edges = np.linspace(0, 1, bins + 1)
    error = 0.0
    for lower, upper in zip(edges[:-1], edges[1:]):
        mask = (confidence > lower) & (confidence <= upper)
        if mask.any():
            error += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(error)


def metrics(probabilities, labels):
    predicted = probabilities.argmax(axis=1)
    order = list(range(7))
    # Smoke subsets need not contain every class; undefined AUC is stored as null.
    auc_ovr = (float(roc_auc_score(labels, probabilities, labels=order,
                                 multi_class="ovr", average="macro"))
               if len(np.unique(labels)) == 7 else None)
    melanoma = labels == 4
    detected = probabilities[:, 4] >= 0.5
    return {
        "acc": float((predicted == labels).mean()),
        "bacc": float(balanced_accuracy_score(labels, predicted)),
        "macro_f1": float(f1_score(labels, predicted, average="macro", zero_division=0)),
        # Course reference accidentally used f1_score for this field.
        "per_class_recall": recall_score(labels, predicted, labels=order,
                                         average=None, zero_division=0).tolist(),
        "auc_ovr": auc_ovr,
        "auc_mel": float(roc_auc_score(melanoma, probabilities[:, 4])) if melanoma.any() and (~melanoma).any() else None,
        "ece": ece(probabilities, labels),
        "confusion": confusion_matrix(labels, predicted, labels=order).tolist(),
        "mel_threshold": 0.5,
        "mel_sensitivity": float(detected[melanoma].mean()) if melanoma.any() else None,
        "mel_specificity": float((~detected[~melanoma]).mean()) if (~melanoma).any() else None,
    }


def lr_multiplier(step, total_steps, warmup_steps):
    # Match the course LambdaLR indexing exactly, including its initial step.
    if step < warmup_steps:
        return (step + 1) / max(warmup_steps, 1)
    progress = (step - warmup_steps) / max(total_steps - warmup_steps, 1)
    return 0.5 * (1 + math.cos(math.pi * progress))


def peak_process_memory():
    """Peak resident bytes for this process only (DataLoader workers excluded)."""
    if os.name == "nt":
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                    "PagefileUsage", "PeakPagefileUsage")]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)
    import resource
    import sys
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize(device)


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run(args):
    device = torch.device("cuda" if args.device == "auto" and torch.cuda.is_available()
                          else "cpu" if args.device == "auto" else args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable; select --device cpu")
    if args.threads is not None:
        torch.set_num_threads(args.threads)
    set_seed(args.seed)
    model_kwargs = {"num_classes": 7}
    if args.model == "mlp":
        model_kwargs["hidden"] = args.hidden
    elif args.model == "cnn":
        model_kwargs["widths"] = (48, 96, 192)
    else:
        model_kwargs.update(img_size=28, patch=4, dim=128, depth=4, heads=4)
    out = args.out_dir or Path(__file__).resolve().parent / "runs" / (
        f"{args.model}_s{args.seed}" + ("_wide" if args.model == "mlp" and args.hidden != 256 else "")
        + ("_smoke" if args.smoke_test else ""))
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Output directory is nonempty: {out}. Choose a new --out-dir.")
    out.mkdir(parents=True, exist_ok=True)
    loaders = make_loaders(args.data, num_workers=args.num_workers,
                           pin_memory=device.type == "cuda", eval_num_workers=args.eval_workers,
                           train_percent=args.train_percent, mask=args.mask)
    if args.smoke_test:
        # Deliberately separate from official runs; fixed small balanced subsets.
        shortened = []
        for index, loader in enumerate(loaders):
            targets = loader.dataset.labels
            indices = np.concatenate([np.flatnonzero(targets == cls)[:32 if index == 0 else 8] for cls in range(7)])
            shortened.append(DataLoader(Subset(loader.dataset, indices.tolist()),
                                       batch_size=128 if index == 0 else 256,
                                       shuffle=index == 0, drop_last=index == 0,
                                       num_workers=loader.num_workers, pin_memory=loader.pin_memory))
        loaders = tuple(shortened)
    train_loader, val_loader, test_loader = loaders
    model = build_model(args.model, **model_kwargs).to(device)
    if args.no_position:
        model.pos_embed.requires_grad_(False)
        model.pos_embed.zero_()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=0.05)
    epochs = 2 if args.smoke_test else args.epochs
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda step: lr_multiplier(step, len(train_loader) * epochs, len(train_loader) * 3))
    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    versions = {name: importlib.metadata.version(name) for name in (
        "torch", "torchvision", "numpy", "scikit-learn", "Pillow", "matplotlib")}
    import platform
    config = {
        "model": args.model, "model_kwargs": model_kwargs, "seed": args.seed,
        "classes": CLASSES, "mean": MEAN, "std": STD,
        "data": str(Path(args.data).resolve()),
        "data_sha256": hashlib.sha256(Path(args.data).read_bytes()).hexdigest(),
        "epochs": epochs, "batch_size": 128, "num_workers": args.num_workers,
        "eval_num_workers": val_loader.num_workers,
        "train_percent": args.train_percent, "train_size": len(train_loader.dataset),
        "mask": args.mask, "no_position": args.no_position,
        "lr": 1e-3, "weight_decay": 0.05, "label_smoothing": 0.1,
        "warmup_epochs": 3, "scheduler": "step-wise warmup + cosine",
        "selection": "highest validation macro_f1; earliest epoch on ties",
        "device": str(device), "torch_threads": torch.get_num_threads(),
        "python": platform.python_version(), "versions": versions,
        "cudnn_deterministic": True, "cudnn_benchmark": False,
        "smoke_test": args.smoke_test,
        "official_protocol": (not args.smoke_test and epochs == 40 and args.num_workers == 4
                              and args.hidden == 256 and args.train_percent == 100
                              and args.mask == "none" and not args.no_position),
    }
    save_json(out / "config.json", config)
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    print(f"model={args.model} params={count_parameters(model):,} device={device} "
          f"workers={args.num_workers} eval_workers={val_loader.num_workers} "
          f"threads={torch.get_num_threads()} smoke={args.smoke_test}", flush=True)
    best_score, best_epoch, best_state = -1.0, 0, None
    start = time.perf_counter()
    fields = ["epoch", "train_loss", "val_acc", "val_macro_f1", "lr", "seconds",
              "data_wait_seconds", "compute_seconds", "validation_seconds", "checkpoint_seconds", "total_seconds"]
    with (out / "log.csv").open("w", newline="", encoding="utf-8") as log:
        writer = csv.DictWriter(log, fieldnames=fields)
        writer.writeheader()
        for epoch in range(1, epochs + 1):
            epoch_start = time.perf_counter()
            model.train()
            running_loss, samples = 0.0, 0
            waiting, computing = 0.0, 0.0
            last = time.perf_counter()
            for images, targets in train_loader:
                waiting += time.perf_counter() - last
                compute_start = time.perf_counter()
                images, targets = images.to(device, non_blocking=True), targets.to(device, non_blocking=True)
                optimizer.zero_grad(set_to_none=True)
                with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
                    loss = criterion(model(images), targets)
                scaler.scale(loss).backward()
                scaler.step(optimizer)
                scaler.update()
                used_lr = optimizer.param_groups[0]["lr"]
                scheduler.step()
                running_loss += loss.item() * targets.size(0)
                samples += targets.size(0)
                sync(device)
                computing += time.perf_counter() - compute_start
                last = time.perf_counter()
            validation_start = time.perf_counter()
            probabilities, labels = predict(model, val_loader, device)
            score = float(f1_score(labels, probabilities.argmax(1), average="macro", zero_division=0))
            val_seconds = time.perf_counter() - validation_start
            checkpoint_start = time.perf_counter()
            if score > best_score:
                best_score, best_epoch = score, epoch
                best_state = copy.deepcopy(model.state_dict())
                checkpoint = {
                    "format_version": 1, "state_dict": {k: v.detach().cpu() for k, v in best_state.items()},
                    "model_name": args.model, "model_kwargs": model_kwargs,
                    "classes": list(CLASSES), "mean": list(MEAN), "std": list(STD),
                    "seed": args.seed, "best_epoch": best_epoch, "best_val_macro_f1": best_score,
                    "config": config,
                }
                temporary = out / "best.pt.tmp"
                torch.save(checkpoint, temporary)
                temporary.replace(out / "best.pt")
            ckpt_seconds = time.perf_counter() - checkpoint_start
            row = dict(epoch=epoch, train_loss=running_loss / samples,
                       val_acc=float((probabilities.argmax(1) == labels).mean()), val_macro_f1=score,
                       lr=used_lr, seconds=time.perf_counter() - epoch_start,
                       data_wait_seconds=waiting, compute_seconds=computing,
                       validation_seconds=val_seconds, checkpoint_seconds=ckpt_seconds,
                       total_seconds=time.perf_counter() - start)
            writer.writerow(row)
            log.flush()
            print(f"epoch {epoch:02d}/{epochs} loss={row['train_loss']:.4f} val_f1={score:.4f} "
                  f"epoch={row['seconds']:.1f}s wait={waiting:.1f}s compute={computing:.1f}s "
                  f"val={val_seconds:.1f}s total={row['total_seconds']:.1f}s", flush=True)
    training_seconds = time.perf_counter() - start
    model.load_state_dict(best_state)
    # Test data is evaluated only once, after selection using validation data.
    test_start = time.perf_counter()
    probabilities, labels = predict(model, test_loader, device)
    result = metrics(probabilities, labels)
    result.update(model=args.model, seed=args.seed, params=count_parameters(model),
                  best_epoch=best_epoch, best_val_macro_f1=best_score,
                  training_seconds=training_seconds, seconds=time.perf_counter() - start,
                  test_seconds=time.perf_counter() - test_start, device=str(device),
                  peak_process_memory_bytes=peak_process_memory(),
                  memory_scope="main process only; excludes DataLoader workers",
                  peak_cuda_allocated_bytes=torch.cuda.max_memory_allocated(device) if device.type == "cuda" else None,
                  smoke_test=args.smoke_test, official_protocol=config["official_protocol"])
    if config["official_protocol"]:
        reference_path = Path(__file__).resolve().parent.parent / "assignment5-data" / "baseline_scores.json"
        if reference_path.exists():
            reference = json.loads(reference_path.read_text(encoding="utf-8"))[args.model]["seeds"][str(args.seed)]
            result["reference_check"] = {key: {"value": result[key], "reference": reference[key],
                "delta": result[key] - reference[key], "passed": abs(result[key] - reference[key]) <= 0.015}
                for key in ("acc", "macro_f1")}
    save_json(out / "metrics.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "confusion"}, indent=2), flush=True)
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["mlp", "cnn", "vit"], required=True)
    parser.add_argument("--seed", type=int, choices=[0, 1, 2], default=0)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--num-workers", type=int, default=4)
    parser.add_argument("--eval-workers", type=int, help="Validation/test workers; defaults to --num-workers")
    parser.add_argument("--threads", type=int, help="Optional CPU thread limit; default preserves PyTorch setting")
    parser.add_argument("--hidden", type=int, choices=[256, 512], default=256)
    parser.add_argument("--smoke-test", action="store_true", help="Two epochs on small subsets; not a main experiment")
    parser.add_argument("--train-percent", type=int, choices=[10, 25, 50, 100], default=100)
    parser.add_argument("--mask", choices=["none", "border", "center"], default="none")
    parser.add_argument("--no-position", action="store_true")
    args = parser.parse_args(argv)
    if args.no_position and args.model != "vit":
        parser.error("--no-position requires ViT")
    if args.mask != "none" and args.model != "cnn":
        parser.error("--mask requires CNN")
    if (args.mask != "none" or args.no_position or args.train_percent != 100) and not args.out_dir:
        parser.error("Specify a separate --out-dir for ablations")
    if (args.epochs < 1 or args.num_workers < 0
            or (args.eval_workers is not None and args.eval_workers < 0)
            or (args.threads is not None and args.threads < 1)):
        parser.error("epochs/threads must be positive; num-workers must be nonnegative")
    if args.model != "mlp" and args.hidden != 256:
        parser.error("--hidden is only supported for MLP")
    return args


if __name__ == "__main__":
    run(parse_args())
