"""手写数字 Naive Bayes 分类器。"""
import numpy as np


class NaiveBayesClassifier:
    """使用二值像素特征的 Bernoulli Naive Bayes。"""

    def __init__(self, alpha: float = 1.0):
        self.alpha = float(alpha)
        self.classes_ = np.arange(10)
        self.class_log_prior_ = None
        self.feature_log_prob_ = None
        self.feature_log_neg_prob_ = None

    @staticmethod
    def _binarize(X):
        X = np.asarray(X)
        if X.ndim == 3:
            X = X.reshape(X.shape[0], -1)
        return (X > 0).astype(np.int8)

    def fit(self, X, y):
        X = self._binarize(X)
        y = np.asarray(y).astype(int)
        if X.ndim != 2 or X.shape[1] != 784:
            raise ValueError("X must have shape (n_samples, 784)")
        if X.shape[0] != y.shape[0]:
            raise ValueError("X and y must contain the same number of samples")
        n_features = X.shape[1]
        self.feature_log_prob_ = np.zeros((10, n_features))
        self.feature_log_neg_prob_ = np.zeros((10, n_features))
        self.class_log_prior_ = np.zeros(10)
        for cls in self.classes_:
            mask = y == cls
            count = int(mask.sum())
            self.class_log_prior_[cls] = np.log((count + self.alpha) /
                                                (len(y) + 10 * self.alpha))
            positive = X[mask].sum(axis=0) if count else np.zeros(n_features)
            p = (positive + self.alpha) / (count + 2 * self.alpha)
            self.feature_log_prob_[cls] = np.log(p)
            self.feature_log_neg_prob_[cls] = np.log1p(-p)
        return self

    def predict_proba(self, X):
        X = self._binarize(X)
        if self.feature_log_prob_ is None:
            raise RuntimeError("Call fit before predict")
        scores = self.class_log_prior_[None, :] + X @ self.feature_log_prob_.T
        scores += (1 - X) @ self.feature_log_neg_prob_.T
        scores -= scores.max(axis=1, keepdims=True)
        probs = np.exp(scores)
        return probs / probs.sum(axis=1, keepdims=True)

    def predict(self, X):
        return self.predict_proba(X).argmax(axis=1)
