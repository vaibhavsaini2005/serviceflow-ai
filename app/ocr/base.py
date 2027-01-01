from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from app.schemas.contracts import OCRResult


class BaseOCREngine(ABC):
    name: str = "base"
    version: str = "1.0"

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def extract(self, image_path: Path) -> OCRResult:
        raise NotImplementedError
