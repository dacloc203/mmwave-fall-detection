"""Suy luận: nạp checkpoint MobileNetV2 -> P(fall) cho 1 ảnh. (Luật báo động FallAlarm nằm ở alert_manager.py.)"""
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torchvision.models import mobilenet_v2

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(3, 1, 1)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(3, 1, 1)


class FallClassifier:
    def __init__(self, checkpoint: str, device: str = "cpu"):
        ckpt = torch.load(checkpoint, map_location=device, weights_only=False)
        model = mobilenet_v2(weights=None)
        model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
        model.load_state_dict(ckpt["model_state_dict"])
        self.model = model.to(device).eval()
        self.device = device
        self.threshold = ckpt.get("threshold", 0.5)
        self.consecutive = ckpt.get("consecutive", 2)

    @torch.no_grad()
    def predict(self, image: np.ndarray) -> float:
        """image: [0,1] float32 224x224 -> P(fall)."""
        x = np.repeat(image[None], 3, axis=0)
        x = torch.from_numpy((x - IMAGENET_MEAN) / IMAGENET_STD).unsqueeze(0).to(self.device)
        return float(torch.softmax(self.model(x), 1)[0, 1])
