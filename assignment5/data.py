"""Official DermaMNIST splits and preprocessing (course handout sections 2/4).

Augmentation order follows the supplied assignment5-data/baselines.py.
Paths default to HW5/assignment5-data regardless of the current directory.
"""
from pathlib import Path

import numpy as np
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

CLASSES = ["akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"]
MEAN = (0.7631, 0.5381, 0.5614)
STD = (0.1366, 0.1543, 0.1692)
DEFAULT_DATA = Path(__file__).resolve().parent.parent / "assignment5-data" / "dermamnist_28.npz"
SPLIT_SIZES = {"train": 7007, "val": 1003, "test": 2005}


def build_transform(train=False, mean=MEAN, std=STD):
    """Keep the order and defaults identical to the reference pipeline."""
    operations = []
    if train:
        operations.extend([
            transforms.RandomResizedCrop(28, scale=(0.7, 1.0), antialias=True),
            transforms.RandomHorizontalFlip(),
            transforms.RandomVerticalFlip(),
            transforms.ColorJitter(0.1, 0.1, 0.1, 0.02),
        ])
    return transforms.Compose(operations + [
        transforms.ToTensor(), transforms.Normalize(mean, std)
    ])


def load_arrays(path=DEFAULT_DATA):
    """Read, validate and preserve all six official arrays; never resplit."""
    arrays = {}
    with np.load(path, allow_pickle=False) as archive:
        for split, size in SPLIT_SIZES.items():
            images = archive[f"{split}_images"]
            labels = archive[f"{split}_labels"]
            if images.shape != (size, 28, 28, 3) or images.dtype != np.uint8:
                raise ValueError(f"Invalid {split} images: {images.shape}, {images.dtype}")
            if labels.shape != (size, 1) or not np.issubdtype(labels.dtype, np.integer):
                raise ValueError(f"Invalid {split} labels: {labels.shape}, {labels.dtype}")
            if np.any((labels < 0) | (labels >= len(CLASSES))):
                raise ValueError(f"Invalid class index in {split}")
            arrays[f"{split}_x"] = images
            arrays[f"{split}_y"] = labels.ravel().astype(np.int64)
    return arrays


class DermaDataset(Dataset):
    """RGB uint8 HWC arrays -> normalized float32 CHW tensors and int labels."""
    def __init__(self, images, labels, train=False, mean=MEAN, std=STD, mask="none"):
        if images.ndim != 4 or images.shape[1:] != (28, 28, 3) or images.dtype != np.uint8:
            raise ValueError("Expected uint8 images of shape (N, 28, 28, 3)")
        labels = np.asarray(labels).ravel()
        if len(labels) != len(images):
            raise ValueError("Image and label counts differ")
        self.images = images
        self.labels = labels.astype(np.int64)
        self.tf = build_transform(train, mean, std)
        if mask not in ("none", "center", "border"):
            raise ValueError(f"Unknown mask: {mask}")
        self.mask = mask

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, index):
        image = self.tf(Image.fromarray(self.images[index]))
        # Mask after augmentation and normalization, so zero denotes the training mean.
        if self.mask == "border":
            image[:, 4:-4, 4:-4] = 0
        elif self.mask == "center":
            image[:, :4] = image[:, -4:] = 0
            image[:, :, :4] = image[:, :, -4:] = 0
        return image, int(self.labels[index])


# Short reference-compatible name for downstream scripts.
Derma = DermaDataset


def make_loaders(path=DEFAULT_DATA, batch_size=128, eval_batch_size=256,
                 num_workers=4, pin_memory=False, eval_num_workers=None,
                 train_percent=100, mask="none"):
    """Return train/val/test loaders in that order.

    Seed Python, NumPy and torch BEFORE calling this and creating the model.
    No separate generator or worker seeding changes the reference RNG sequence.
    On Windows call this from a guarded ``if __name__ == '__main__'`` entry.
    Set pin_memory=True for CUDA. CPU defaults avoid the unused-memory warning.
    """
    arrays = load_arrays(path)
    loaders = []
    for split in SPLIT_SIZES:
        training = split == "train"
        images, labels = arrays[f"{split}_x"], arrays[f"{split}_y"]
        if training and train_percent != 100:
            # Prefixes of one fixed permutation, shared by all three architectures.
            indices = np.random.default_rng(0).permutation(len(labels))[:round(len(labels) * train_percent / 100)]
            images, labels = images[indices], labels[indices]
        dataset = DermaDataset(images, labels, training, mask=mask)
        loaders.append(DataLoader(
            dataset, batch_size=batch_size if training else eval_batch_size,
            shuffle=training, drop_last=training,
            num_workers=num_workers if training or eval_num_workers is None else eval_num_workers,
            pin_memory=pin_memory if training else False,
        ))
    return tuple(loaders)
