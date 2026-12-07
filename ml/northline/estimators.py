"""Pickle-safe custom Northline estimators imported consistently outside __main__."""

from math import sqrt

import numpy as np
from scipy.special import erf
from sklearn.base import BaseEstimator, ClassifierMixin, RegressorMixin, clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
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
            self.model = LogisticRegression(C=1.0, max_iter=1000)
            self.model.fit(self._logits(probabilities), y_arr)
        return self

    def predict_proba(self, probabilities):
        probs = np.asarray(probabilities, dtype=float)
        if self.model is None:
            return probs if self.constant_prob is None else np.full_like(probs, self.constant_prob)
        return self.model.predict_proba(self._logits(probs))[:, 1]


class OrdinalClassifier(ClassifierMixin, BaseEstimator):
    """Frank-Hall ordered cumulative binary classifier over severity classes 0..K-1."""

    def __init__(
        self,
        max_iter=180,
        max_leaf_nodes=47,
        min_samples_leaf=25,
        learning_rate=0.06,
        l2_regularization=2.0,
        random_state=42,
    ):
        self.max_iter = max_iter
        self.max_leaf_nodes = max_leaf_nodes
        self.min_samples_leaf = min_samples_leaf
        self.learning_rate = learning_rate
        self.l2_regularization = l2_regularization
        self.random_state = random_state

    def fit(self, x, y):
        y_arr = np.asarray(y, dtype=int)
        self.classes_ = np.sort(np.unique(y_arr))
        self.thresholds_ = list(self.classes_[1:])
        self.estimators_ = []
        for threshold in self.thresholds_:
            clf = HistGradientBoostingClassifier(
                max_iter=self.max_iter,
                max_leaf_nodes=self.max_leaf_nodes,
                min_samples_leaf=self.min_samples_leaf,
                learning_rate=self.learning_rate,
                l2_regularization=self.l2_regularization,
                random_state=self.random_state,
            )
            clf.fit(x, (y_arr >= threshold).astype(int))
            self.estimators_.append(clf)
        return self

    def predict_proba(self, x):
        if not self.thresholds_:
            return np.ones((len(x), len(self.classes_)), dtype=float)
        cum = [
            np.clip(est.predict_proba(x)[:, 1], 0.0, 1.0)
            for est in self.estimators_
        ]
        # Enforce non-increasing cumulative tail probabilities P(y >= k).
        for idx in range(1, len(cum)):
            cum[idx] = np.minimum(cum[idx], cum[idx - 1])
        probs = [1.0 - cum[0]]
        for idx in range(len(cum) - 1):
            probs.append(cum[idx] - cum[idx + 1])
        probs.append(cum[-1])
        matrix = np.column_stack(probs)
        totals = np.maximum(matrix.sum(axis=1, keepdims=True), 1e-12)
        return matrix / totals

    def predict(self, x):
        return self.classes_[np.argmax(self.predict_proba(x), axis=1)]


class VCBinnedClassifier(ClassifierMixin, BaseEstimator):
    """Continuous V/C regressor converted into ordered congestion bin probabilities."""

    def __init__(
        self,
        estimator=None,
        boundaries=(0.5, 0.8, 1.0),
        min_sigma=0.03,
        use_xgboost=False,
        max_iter=200,
        max_leaf_nodes=63,
        min_samples_leaf=25,
        learning_rate=0.05,
        l2_regularization=2.0,
        n_estimators=200,
        max_depth=5,
        random_state=42,
    ):
        self.estimator = estimator
        self.boundaries = boundaries
        self.min_sigma = min_sigma
        self.use_xgboost = use_xgboost
        self.max_iter = max_iter
        self.max_leaf_nodes = max_leaf_nodes
        self.min_samples_leaf = min_samples_leaf
        self.learning_rate = learning_rate
        self.l2_regularization = l2_regularization
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state

    def _build_regressor(self):
        if self.estimator is not None:
            return clone(self.estimator)
        if self.use_xgboost:
            from xgboost import XGBRegressor

            return XGBRegressor(
                n_estimators=self.n_estimators,
                max_depth=self.max_depth,
                learning_rate=self.learning_rate,
                subsample=0.85,
                colsample_bytree=0.8,
                reg_lambda=self.l2_regularization,
                n_jobs=4,
                random_state=self.random_state,
            )
        return HistGradientBoostingRegressor(
            max_iter=self.max_iter,
            max_leaf_nodes=self.max_leaf_nodes,
            min_samples_leaf=self.min_samples_leaf,
            learning_rate=self.learning_rate,
            l2_regularization=self.l2_regularization,
            random_state=self.random_state,
        )

    def fit(self, x, y, vc_target=None):
        y_arr = np.asarray(y, dtype=int)
        self.classes_ = np.array([0, 1, 2, 3], dtype=int)
        if vc_target is not None:
            vc = np.asarray(vc_target, dtype=float)
            valid = np.isfinite(vc)
        else:
            midpoints = np.array([0.30, 0.65, 0.90, 1.15], dtype=float)
            vc = midpoints[np.clip(y_arr, 0, len(midpoints) - 1)]
            valid = np.isfinite(vc)
        self.regressor_ = self._build_regressor()
        self.regressor_.fit(x[valid], vc[valid])
        residuals = vc[valid] - self.regressor_.predict(x[valid])
        self.sigma_ = max(float(np.std(residuals)), self.min_sigma)
        return self

    def predict_proba(self, x):
        mu = self.regressor_.predict(x)
        denom = self.sigma_ * sqrt(2.0)
        cdfs = [
            0.5 * (1.0 + erf(np.clip((bound - mu) / denom, -8.0, 8.0)))
            for bound in self.boundaries
        ]
        probs = [cdfs[0]]
        for idx in range(len(cdfs) - 1):
            probs.append(np.maximum(cdfs[idx + 1] - cdfs[idx], 0.0))
        probs.append(np.maximum(1.0 - cdfs[-1], 0.0))
        matrix = np.column_stack(probs)
        totals = np.maximum(matrix.sum(axis=1, keepdims=True), 1e-12)
        return matrix / totals

    def predict(self, x):
        mu = self.regressor_.predict(x)
        return np.digitize(mu, self.boundaries).astype(int)


class UndersampledBaggingClassifier(ClassifierMixin, BaseEstimator):
    """Training-only random undersampled GBDT ensemble for extreme binary class imbalance."""

    def __init__(
        self,
        n_bags=15,
        neg_ratio=4,
        max_iter=80,
        max_depth=2,
        min_samples_leaf=40,
        l2_regularization=30.0,
        learning_rate=0.04,
        random_state=42,
    ):
        self.n_bags = n_bags
        self.neg_ratio = neg_ratio
        self.max_iter = max_iter
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.l2_regularization = l2_regularization
        self.learning_rate = learning_rate
        self.random_state = random_state

    def fit(self, x, y):
        y_arr = np.asarray(y, dtype=int)
        self.classes_ = np.array([0, 1], dtype=int)
        pos_idx = np.where(y_arr == 1)[0]
        neg_idx = np.where(y_arr == 0)[0]
        self.estimators_ = []
        if len(pos_idx) == 0 or len(neg_idx) == 0:
            self.constant_prob_ = float(np.mean(y_arr))
            return self
        self.constant_prob_ = None
        rng = np.random.RandomState(self.random_state)
        n_neg = min(len(neg_idx), max(len(pos_idx) * self.neg_ratio, len(pos_idx)))
        for bag in range(self.n_bags):
            sampled_neg = rng.choice(neg_idx, size=n_neg, replace=False)
            bag_idx = np.concatenate([pos_idx, sampled_neg])
            clf = HistGradientBoostingClassifier(
                max_iter=self.max_iter,
                max_depth=self.max_depth,
                min_samples_leaf=self.min_samples_leaf,
                l2_regularization=self.l2_regularization,
                learning_rate=self.learning_rate,
                random_state=self.random_state + bag,
            )
            clf.fit(x[bag_idx], y_arr[bag_idx])
            self.estimators_.append(clf)
        return self

    def predict_proba(self, x):
        if self.constant_prob_ is not None:
            pos = np.full(len(x), self.constant_prob_, dtype=float)
            return np.column_stack([1.0 - pos, pos])
        pos = np.mean([est.predict_proba(x)[:, 1] for est in self.estimators_], axis=0)
        return np.column_stack([1.0 - pos, pos])

    def predict(self, x):
        return (self.predict_proba(x)[:, 1] >= 0.5).astype(int)
