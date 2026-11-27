"""
MargDarshak - Waterlogging Frame Classifier Detector

Implements a lightweight pretrained image-classification detector
(`EfficientNet-B0` / `MobileNetV3-Small`) behind `BaseDetector` for road-scene
waterlogging presence detection.

Important Frame-Level Limitation:
    Because IRDID provides image-level labels rather than bounding boxes, this
    detector predicts **frame-level waterlogging presence** rather than
    localized water boundaries. When the predicted probability meets or exceeds
    `config.conf_threshold`, it emits a single full-frame `Detection` with
    `BBox(0.0, 0.0, 1.0, 1.0)` and `class_name="waterlogging"`. It never emits
    `pothole`, `crack`, or any other class.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Optional

import numpy as np

from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from inference.base_detector import (
    BaseDetector,
    DependencyUnavailableError,
    DetectorConfig,
    InferenceError,
    ModelLoadError,
)
from inference.road_segmenter import resolve_torch_device

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _build_tv_classifier(arch: str) -> Any:
    try:
        import torch.nn as nn  # type: ignore[import-not-found]
        from torchvision import models  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DependencyUnavailableError(
            "torch and torchvision are required for WaterloggingClassifierDetector."
        ) from exc

    if arch == "efficientnet_b0":
        model = models.efficientnet_b0(weights=None)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, 1)
        return model
    if arch == "mobilenet_v3_small":
        model = models.mobilenet_v3_small(weights=None)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = nn.Linear(in_features, 1)
        return model
    raise ModelLoadError(f"Unsupported waterlogging classifier architecture: '{arch}'")


class WaterloggingClassifierDetector(BaseDetector):
    """
    Frame-level binary waterlogging classifier conforming to `BaseDetector`.

    Emits ONLY `waterlogging` detections (`BBox(0.0, 0.0, 1.0, 1.0)`) when
    predicted probability >= `config.conf_threshold`.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "waterlogging-efficientnet-b0",
        model_version: str = "1.0.0",
        config: Optional[DetectorConfig] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        use_checkpoint_threshold: bool = False,
    ) -> None:
        base_config = config or DetectorConfig(
            conf_threshold=0.40,
            iou_threshold=0.45,
            imgsz=224,
            device="auto",
        )
        resolved_device = resolve_torch_device(base_config.device)
        resolved_config = (
            replace(base_config, device=resolved_device)
            if resolved_device != base_config.device
            else base_config
        )
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=resolved_config,
        )
        self.model_path = Path(model_path)
        self._model_factory = model_factory
        self._use_checkpoint_threshold = use_checkpoint_threshold
        self._model: Any = None
        self._arch: str = "efficientnet_b0"
        self._img_size: int = int(resolved_config.imgsz)

    @property
    def arch(self) -> str:
        return self._arch

    def load(self) -> None:
        """Load local PyTorch classification checkpoint without network downloads."""
        if self._loaded and self._model is not None:
            return

        if not self.model_path.is_file():
            raise ModelLoadError(
                f"Local waterlogging classifier checkpoint not found at '{self.model_path}'. "
                "Automatic weight downloading is disabled."
            )

        if self._model_factory is not None:
            try:
                self._model = self._model_factory(str(self.model_path))
                self._loaded = True
                return
            except Exception as exc:
                self._model = None
                self._loaded = False
                raise ModelLoadError(
                    f"Failed to load waterlogging classifier from '{self.model_path}': {exc}"
                ) from exc

        try:
            import torch  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DependencyUnavailableError(
                "PyTorch is required for WaterloggingClassifierDetector."
            ) from exc

        try:
            ckpt = torch.load(str(self.model_path), map_location="cpu", weights_only=False)
            if not isinstance(ckpt, dict) or "state_dict" not in ckpt:
                raise ModelLoadError(
                    f"Checkpoint '{self.model_path}' is not a valid waterlogging classifier state dict."
                )
            cls_name = str(ckpt.get("class_name", "waterlogging")).strip().lower()
            if cls_name != "waterlogging":
                raise ModelLoadError(
                    f"Checkpoint '{self.model_path}' targets '{cls_name}', expected 'waterlogging'."
                )
            self._arch = str(ckpt.get("arch", "efficientnet_b0"))
            self._img_size = int(ckpt.get("img_size", self.config.imgsz))
            if self._use_checkpoint_threshold and "threshold" in ckpt:
                self.config = replace(self.config, conf_threshold=float(ckpt["threshold"]))

            model = _build_tv_classifier(self._arch)
            model.load_state_dict(ckpt["state_dict"], strict=True)
            model.to(self.config.device)
            model.eval()
            self._model = model
            self._loaded = True
        except ModelLoadError:
            self._model = None
            self._loaded = False
            raise
        except Exception as exc:
            self._model = None
            self._loaded = False
            raise ModelLoadError(
                f"Failed to load waterlogging classifier from '{self.model_path}': {exc}"
            ) from exc

    def unload(self) -> None:
        self._model = None
        super().unload()

    def _preprocess(self, image: np.ndarray) -> Any:
        import torch  # type: ignore[import-not-found]

        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self._img_size, self._img_size), interpolation=cv2.INTER_LINEAR)
        arr = resized.astype(np.float32) / 255.0
        arr = (arr - _IMAGENET_MEAN) / _IMAGENET_STD
        tensor = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0)
        return tensor.to(self.config.device)

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        if self._model is None:
            raise ModelLoadError("Waterlogging classifier model is not initialized")

        try:
            if self._model_factory is not None and hasattr(self._model, "predict_proba"):
                prob = float(self._model.predict_proba(image))
            else:
                import torch  # type: ignore[import-not-found]

                tensor = self._preprocess(image)
                with torch.no_grad():
                    logits = self._model(tensor)
                    prob = float(torch.sigmoid(logits).reshape(-1)[0].item())
        except Exception as exc:
            raise InferenceError(
                f"Waterlogging classifier inference failed on camera '{camera_id}': {exc}"
            ) from exc

        prob = max(0.0, min(1.0, prob))
        if prob < self.config.conf_threshold:
            return []

        return [
            Detection(
                class_id=0,
                class_name="waterlogging",
                confidence=prob,
                bounding_box=BBox(0.0, 0.0, 1.0, 1.0),
                camera_id=camera_id,
                timestamp=timestamp,
            )
        ]
