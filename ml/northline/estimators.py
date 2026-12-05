"""Pickle-safe custom Northline estimators imported consistently outside __main__."""

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, RegressorMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC


class LinearGradientDescent(RegressorMixin, BaseEstimator):
    """NumPy MSE gradient descent; standardization belongs to training preprocessing."""

    def __init__(self, epochs=200, learning_rate=0.005):
        self.epochs = epochs
        self.learning_rate = learning_rate

    def fit(self, x, y):
        self.intercept_ = float(np.mean(y))
        self.coef_ = np.zeros(x.shape[1])
        self.loss_curve_ = []
        for _ in range(self.epochs):
            residual = x @ self.coef_ + self.intercept_ - y
            self.loss_curve_.append(float(np.mean(residual**2)))
            self.coef_ -= self.learning_rate * 2 * (x.T @ residual) / len(y)
            self.intercept_ -= self.learning_rate * 2 * float(np.mean(residual))
        return self

    def predict(self, x):
        return x @ self.coef_ + self.intercept_


class CalibratedLinearSVC(ClassifierMixin, BaseEstimator):
    """LinearSVC wrapped with internal sigmoid probability calibration."""

    def __init__(self, C=0.01, class_weight="balanced", max_iter=2000, random_state=42):
        self.C = C
        self.class_weight = class_weight
        self.max_iter = max_iter
        self.random_state = random_state

    def fit(self, x, y):
        y_arr = np.asarray(y, dtype=int)
        counts = np.bincount(y_arr, minlength=2)
        base = LinearSVC(
            C=self.C,
            class_weight=self.class_weight,
            dual=False,
            max_iter=self.max_iter,
            random_state=self.random_state,
        )
        self.classes_ = np.array([0, 1])
        if counts.min() >= 2:
            folds = min(3, int(counts.min()))
            self.estimator_ = CalibratedClassifierCV(base, method="sigmoid", cv=folds)
            self.estimator_.fit(x, y_arr)
            self.calibrated_ = True
        else:
            base.fit(x, y_arr)
            self.estimator_ = base
            self.calibrated_ = False
        return self

    def predict_proba(self, x):
        if self.calibrated_:
            return self.estimator_.predict_proba(x)
        margins = np.clip(self.estimator_.decision_function(x), -20.0, 20.0)
        pos = 1.0 / (1.0 + np.exp(-margins))
        return np.column_stack([1.0 - pos, pos])

    def predict(self, x):
        return (self.predict_proba(x)[:, 1] >= 0.5).astype(int)


class PlattRiskCalibrator:
    """1D logistic calibration on logit probabilities, fit strictly on calibration data."""

    def __init__(self):
        self.model = None
        self.constant_prob = None

    def _logits(self, probabilities):
        clipped = np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1.0 - 1e-6)
        return np.log(clipped / (1.0 - clipped)).reshape(-1, 1)

    def fit(self, y, probabilities):
        y_arr = np.asarray(y, dtype=int)
        if len(np.unique(y_arr)) < 2:
            self.constant_prob = float(np.mean(y_arr))
            self.model = None
        else:
            self.constant_prob = None
            self.model = LogisticRegression(C=1.0, max_iter=200)
            self.model.fit(self._logits(probabilities), y_arr)
        return self

    def predict_proba(self, probabilities):
        probs = np.asarray(probabilities, dtype=float)
        if self.model is None:
            return probs if self.constant_prob is None else np.full_like(probs, self.constant_prob)
        return self.model.predict_proba(self._logits(probs))[:, 1]
