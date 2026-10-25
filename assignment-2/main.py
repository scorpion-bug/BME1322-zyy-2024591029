"""Train, evaluate, and visualize both handwritten-digit classifiers."""

from pathlib import Path
import sys

import numpy as np

from naive_bayes import NaiveBayesClassifier
from bayes_net import BayesNetClassifier, FEATURE_NAMES, FEATURE_PARENTS


def confusion_matrix(y_true, y_pred, n_classes=10):
    matrix = np.zeros((n_classes, n_classes), dtype=int)
    for actual, predicted in zip(y_true, y_pred):
        matrix[int(actual), int(predicted)] += 1
    return matrix


def classification_metrics(y_true, y_pred, n_classes=10):
    cm = confusion_matrix(y_true, y_pred, n_classes)
    tp = np.diag(cm).astype(float)
    precision = np.divide(tp, cm.sum(axis=0), out=np.zeros(n_classes),
                          where=cm.sum(axis=0) != 0)
    recall = np.divide(tp, cm.sum(axis=1), out=np.zeros(n_classes),
                       where=cm.sum(axis=1) != 0)
    f1 = np.divide(2 * precision * recall, precision + recall,
                   out=np.zeros(n_classes), where=(precision + recall) != 0)
    return {
        "accuracy": float(tp.sum() / cm.sum()),
        "macro_precision": float(precision.mean()),
        "macro_recall": float(recall.mean()),
        "macro_f1": float(f1.mean()),
    }


def save_confusion_matrix(cm, title, path):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib 未安装，跳过图像生成。")
        return
    fig, ax = plt.subplots(figsize=(8, 7))
    image = ax.imshow(cm, cmap="Blues")
    fig.colorbar(image, ax=ax)
    ax.set(title=title, xlabel="Predicted label", ylabel="True label")
    labels = np.arange(cm.shape[0])
    ax.set_xticks(labels)
    ax.set_yticks(labels)
    ax.set_xticks(np.arange(-0.5, cm.shape[1], 1), minor=True)
    ax.set_yticks(np.arange(-0.5, cm.shape[0], 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=0.5)
    ax.tick_params(which="minor", bottom=False, left=False)
    for row, col in np.ndindex(cm.shape):
        value = int(cm[row, col])
        color = "white" if image.norm(value) > 0.55 else "#172033"
        ax.text(col, row, str(value), ha="center", va="center",
                fontsize=8, color=color)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def save_network_diagram(path):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib 未安装，跳过网络结构图。")
        return
    count = len(FEATURE_NAMES)
    positions = {0: (0.5, 0.90)}
    positions.update({i + 1: (0.04 + 0.92 * i / (count - 1), 0.38)
                      for i in range(count)})
    fig, ax = plt.subplots(figsize=(16, 5))
    ax.set_xlim(-0.03, 1.03)
    ax.set_ylim(0.0, 1.05)
    ax.axis("off")
    for i in range(count):
        x0, y0 = positions[0]
        x1, y1 = positions[i + 1]
        ax.annotate("", xy=(x1, y1 + 0.055), xytext=(x0, y0 - 0.045),
                    arrowprops={"arrowstyle": "->", "color": "#8b96a7",
                                "lw": 0.8})
    for i, parents in enumerate(FEATURE_PARENTS):
        for parent in parents:
            x0, y0 = positions[parent + 1]
            x1, y1 = positions[i + 1]
            ax.annotate("", xy=(x1 - 0.026, y1), xytext=(x0 + 0.026, y0),
                        arrowprops={"arrowstyle": "->", "color": "#d97706",
                                    "lw": 1.5, "connectionstyle": "arc3,rad=-0.35"})
    for i in range(count + 1):
        x, y = positions[i]
        ax.text(x, y, "Y" if i == 0 else f"F{i}", ha="center", va="center",
                fontsize=11, bbox={"boxstyle": "round,pad=0.35",
                                   "fc": "#fef3c7" if i == 0 else "#dbeafe",
                                   "ec": "#64748b"})
    ax.set_title("Hand-designed Bayesian Network", fontsize=13)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def save_misclassified_examples(X, y_true, y_pred, cm, path, model_name, ink_threshold):
    """Save three representative errors from one model's most confused pairs."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib 未安装，跳过误分类样例图。")
        return
    errors = cm.copy()
    np.fill_diagonal(errors, 0)
    order = np.argsort(errors.ravel())[::-1]
    selected = []
    seen_pairs = set()
    for flat_index in order:
        actual, predicted = np.unravel_index(flat_index, errors.shape)
        if errors[actual, predicted] == 0:
            break
        pair = tuple(sorted((int(actual), int(predicted))))
        if pair in seen_pairs:
            continue
        candidates = np.flatnonzero((y_true == actual) & (y_pred == predicted))
        ink = (X[candidates] > ink_threshold).sum(axis=1)
        index = int(candidates[np.argsort(ink)[len(candidates) // 2]])
        selected.append((int(actual), int(predicted), index, int(errors[actual, predicted])))
        seen_pairs.add(pair)
        if len(selected) == 3:
            break
    if not selected:
        return
    fig, axes = plt.subplots(1, len(selected), figsize=(3.3 * len(selected), 3.7))
    for ax, (actual, predicted, index, count) in zip(np.atleast_1d(axes), selected):
        ax.imshow(X[index].reshape(28, 28), cmap="gray", vmin=0, vmax=255)
        ax.set_title(f"True {actual} / Pred {predicted}\nTest index {index}")
        ax.axis("off")
    fig.suptitle(f"{model_name}: representative errors", y=0.98)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    fig.savefig(path, dpi=180)
    plt.close(fig)
    print(f"{model_name} misclassified examples "
          "(true, predicted, test index, pair count):", selected)


def main():
    data_dir = Path(__file__).resolve().parents[1] / "assignment2-data" / "assignment2-data" / "mnist"
    sys.path.insert(0, str(data_dir))
    from mnist_loader import load_mnist

    X_train, y_train, X_test, y_test = load_mnist(str(data_dir))
    X_train = X_train.reshape(len(X_train), -1)
    X_test = X_test.reshape(len(X_test), -1)
    figures_dir = Path(__file__).parent / "figures"
    figures_dir.mkdir(exist_ok=True)
    save_network_diagram(figures_dir / "bayesian_network.png")
    for name, model in (("Naive Bayes", NaiveBayesClassifier()),
                        ("Bayesian Network", BayesNetClassifier())):
        model.fit(X_train, y_train)
        pred = model.predict(X_test)
        metrics = classification_metrics(y_test, pred)
        print(f"\n{name}")
        for key, value in metrics.items():
            print(f"{key}: {value:.4f}")
        cm = confusion_matrix(y_test, pred)
        print(cm)
        safe_name = name.lower().replace(" ", "_")
        try:
            np.savetxt(figures_dir / f"{safe_name}_confusion_matrix.csv", cm,
                       fmt="%d", delimiter=",")
            save_confusion_matrix(cm, f"{name} Confusion Matrix",
                                  figures_dir / f"{safe_name}_confusion_matrix.png")
            save_misclassified_examples(
                X_test, y_test, pred, cm,
                figures_dir / f"{safe_name}_misclassified_examples.png",
                name, 0 if name == "Naive Bayes" else 32,
            )
        except PermissionError:
            print("无法写入 figures/，已保留终端中的评估结果。")


if __name__ == "__main__":
    main()
