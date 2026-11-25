"""
MargDarshak - Constant-Velocity Kalman Filter for 2D Bounding Box Tracking

State vector (8D):
    [cx, cy, aspect_ratio, height, vx, vy, va, vh]

Measurement vector (4D):
    [cx, cy, aspect_ratio, height]

Used by ByteTrack to predict bounding box motion across frames and handle
short-term occlusions. Implemented purely with NumPy.
"""

from __future__ import annotations

from typing import Tuple

import numpy as np


class KalmanBoxTracker:
    """
    Linear Kalman filter for tracking a single bounding box in image space.
    """

    def __init__(self) -> None:
        ndim = 4
        dt = 1.0

        # State transition matrix F (constant velocity model)
        self._motion_mat = np.eye(2 * ndim, dtype=np.float64)
        for i in range(ndim):
            self._motion_mat[i, ndim + i] = dt

        # Observation matrix H
        self._update_mat = np.eye(ndim, 2 * ndim, dtype=np.float64)

        # Uncertainty weights proportional to box height
        self._std_weight_position = 1.0 / 20.0
        self._std_weight_velocity = 1.0 / 160.0

    def initiate(self, measurement: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        Create a new track state (mean, covariance) from an initial 4D measurement
        [cx, cy, aspect_ratio, height].
        """
        mean_pos = measurement.astype(np.float64)
        mean_vel = np.zeros_like(mean_pos)
        mean = np.r_[mean_pos, mean_vel]

        h = max(float(measurement[3]), 1e-4)
        std = [
            2 * self._std_weight_position * h,
            2 * self._std_weight_position * h,
            1e-2,
            2 * self._std_weight_position * h,
            10 * self._std_weight_velocity * h,
            10 * self._std_weight_velocity * h,
            1e-5,
            10 * self._std_weight_velocity * h,
        ]
        covariance = np.diag(np.square(std))
        return mean, covariance

    def predict(
        self, mean: np.ndarray, covariance: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Run the Kalman prediction step (prior state at t+1).
        """
        h = max(float(mean[3]), 1e-4)
        std_pos = [
            self._std_weight_position * h,
            self._std_weight_position * h,
            1e-2,
            self._std_weight_position * h,
        ]
        std_vel = [
            self._std_weight_velocity * h,
            self._std_weight_velocity * h,
            1e-5,
            self._std_weight_velocity * h,
        ]
        motion_cov = np.diag(np.square(np.r_[std_pos, std_vel]))

        next_mean = self._motion_mat @ mean
        next_cov = self._motion_mat @ covariance @ self._motion_mat.T + motion_cov
        return next_mean, next_cov

    def update(
        self,
        mean: np.ndarray,
        covariance: np.ndarray,
        measurement: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Run the Kalman correction step given a new 4D bounding box measurement.
        """
        h = max(float(mean[3]), 1e-4)
        std = [
            self._std_weight_position * h,
            self._std_weight_position * h,
            1e-1,
            self._std_weight_position * h,
        ]
        innovation_cov = np.diag(np.square(std))

        projected_mean = self._update_mat @ mean
        projected_cov = self._update_mat @ covariance @ self._update_mat.T + innovation_cov

        # Kalman gain: K = P * H^T * (H * P * H^T + R)^(-1)
        kalman_gain = np.linalg.solve(
            projected_cov.T, (covariance @ self._update_mat.T).T
        ).T

        innovation = measurement.astype(np.float64) - projected_mean
        new_mean = mean + kalman_gain @ innovation
        new_cov = covariance - kalman_gain @ projected_cov @ kalman_gain.T
        return new_mean, new_cov
