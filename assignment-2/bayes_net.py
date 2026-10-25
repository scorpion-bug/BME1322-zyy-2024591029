"""A small, manually structured Bayesian network for MNIST digits.

Y is the root and a parent of each observed feature. Selected features add
one more parent each. All CPTs use Laplace smoothing; predictions use log
joint probabilities.
"""

import numpy as np


FEATURE_NAMES = (
    "top_left_density", "top_center_density", "top_right_density",
    "middle_left_density", "middle_center_density", "middle_right_density",
    "bottom_left_density", "bottom_center_density", "bottom_right_density",
    "upper_hole_area", "lower_hole_area", "middle_vertical_stroke_runs",
)

# Y is also a parent of each feature. The additional edges connect the
# three vertically aligned density columns and local shape observations.
FEATURE_PARENTS = (
    (), (), (),
    (0,), (1,), (2,),
    (3,), (4,), (5,),
    (1,), (7,), (4,),
)
N_STATES = 4
PIXEL_THRESHOLD = 32
GRID_BINS = (0.12, 0.35, 0.65)
HOLE_BINS = (0.5, 8, 24)


def _count_runs(stripes):
    """Count contiguous foreground segments along a scan line, capped at 3."""
    start = stripes & ~np.pad(stripes[:, :-1], ((0, 0), (1, 0)))
    return np.minimum(start.sum(axis=1), N_STATES - 1)


def _hole_areas(foreground):
    """Find enclosed background pixels with a four-neighbour flood fill.

    Pixels connected to an image edge are exterior background. All other
    background pixels are inside a closed stroke. This is a NumPy-only
    implementation, so feature extraction does not require scipy.
    """
    background = ~foreground
    exterior = np.zeros_like(background)
    exterior[:, 0, :] = background[:, 0, :]
    exterior[:, -1, :] = background[:, -1, :]
    exterior[:, :, 0] = background[:, :, 0]
    exterior[:, :, -1] = background[:, :, -1]
    while True:
        expanded = exterior.copy()
        expanded[:, 1:, :] |= exterior[:, :-1, :]
        expanded[:, :-1, :] |= exterior[:, 1:, :]
        expanded[:, :, 1:] |= exterior[:, :, :-1]
        expanded[:, :, :-1] |= exterior[:, :, 1:]
        expanded &= background
        if np.array_equal(expanded, exterior):
            break
        exterior = expanded
    holes = background & ~exterior
    upper = holes[:, :12, :].sum(axis=(1, 2))
    lower = holes[:, 12:, :].sum(axis=(1, 2))
    return upper, lower


def extract_features(X):
    """Extract twelve four-state features from (n_samples, 784) images.

    F1-F9 are foreground densities in a 3x3 grid fitted to the digit.
    F10 and F11 describe closed-region area in the upper and lower half.
    F12 counts vertical stroke segments through the middle.
    """
    X = np.asarray(X)
    if X.ndim != 2 or X.shape[1] != 784:
        raise ValueError("X must have shape (n_samples, 784)")
    images = X.reshape(-1, 28, 28)
    foreground = images > PIXEL_THRESHOLD
    n = len(images)
    if n == 0:
        return np.empty((0, len(FEATURE_NAMES)), dtype=np.int8)

    occupied_rows = foreground.any(axis=2)
    occupied_cols = foreground.any(axis=1)
    top = occupied_rows.argmax(axis=1)
    bottom = 27 - occupied_rows[:, ::-1].argmax(axis=1)
    left = occupied_cols.argmax(axis=1)
    right = 27 - occupied_cols[:, ::-1].argmax(axis=1)
    height = np.maximum(bottom - top + 1, 1)
    width = np.maximum(right - left + 1, 1)

    # Nearest-neighbour sample of the bounding box to a fixed 24x24 grid.
    rows = np.minimum(
        top[:, None] + ((np.arange(24)[None, :] + 0.5) * height[:, None] / 24).astype(int),
        27,
    )
    cols = np.minimum(
        left[:, None] + ((np.arange(24)[None, :] + 0.5) * width[:, None] / 24).astype(int),
        27,
    )
    resized = foreground[
        np.arange(n)[:, None, None], rows[:, :, None], cols[:, None, :]
    ]
    density = resized.reshape(n, 3, 8, 3, 8).mean(axis=(2, 4)).reshape(n, 9)
    grid_states = np.digitize(density, GRID_BINS)
    upper_hole_area, lower_hole_area = _hole_areas(resized)
    middle_vertical_stripe = resized[:, :, 11:14].mean(axis=2) >= 0.5
    return np.column_stack((
        grid_states,
        np.digitize(upper_hole_area, HOLE_BINS),
        np.digitize(lower_hole_area, HOLE_BINS),
        _count_runs(middle_vertical_stripe),
    )).astype(np.int8)


class BayesNetClassifier:
    """Discrete Bayesian network with a hand-specified DAG."""

    def __init__(self, alpha: float = 1.0):
        if alpha <= 0:
            raise ValueError("alpha must be positive")
        self.alpha = float(alpha)
        self.classes_ = np.arange(10)
        self.parents_ = FEATURE_PARENTS
        self.class_log_prior_ = None
        self.cpt_ = {}

    def fit(self, X, y):
        features = extract_features(X)
        y = np.asarray(y)
        if y.ndim != 1 or len(y) != len(features):
            raise ValueError("y must have shape (n_samples,)")
        if not np.issubdtype(y.dtype, np.integer) or np.any((y < 0) | (y > 9)):
            raise ValueError("y must contain digits 0 through 9")
        counts = np.bincount(y, minlength=10)
        self.class_log_prior_ = np.log(
            (counts + self.alpha) / (len(y) + 10 * self.alpha)
        )
        self.cpt_ = {}
        for i, extra_parents in enumerate(self.parents_):
            if extra_parents:
                parent_state = features[:, extra_parents[0]].astype(np.int64)
                joint_index = (y * N_STATES + parent_state) * N_STATES + features[:, i]
                table = np.bincount(
                    joint_index, minlength=10 * N_STATES * N_STATES
                ).reshape(10, N_STATES, N_STATES)
            else:
                joint_index = y * N_STATES + features[:, i]
                table = np.bincount(
                    joint_index, minlength=10 * N_STATES
                ).reshape(10, 1, N_STATES)
            table = table + self.alpha
            self.cpt_[i] = np.log(table / table.sum(axis=2, keepdims=True))
        return self

    def predict(self, X):
        if self.class_log_prior_ is None:
            raise RuntimeError("Call fit before predict")
        features = extract_features(X)
        scores = np.broadcast_to(self.class_log_prior_, (len(features), 10)).copy()
        for i, extra_parents in enumerate(self.parents_):
            if extra_parents:
                parent_state = features[:, extra_parents[0]]
            else:
                parent_state = np.zeros(len(features), dtype=int)
            scores += self.cpt_[i][:, parent_state, features[:, i]].T
        return scores.argmax(axis=1)
