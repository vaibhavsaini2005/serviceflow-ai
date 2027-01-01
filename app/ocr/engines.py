from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Optional

from app.core.config import Settings
from app.ocr.base import BaseOCREngine
from app.schemas.contracts import OCRLine, OCRResult


class NoOpOCREngine(BaseOCREngine):
    """Honest fallback when no local OCR binary/model is installed. Never invents text."""

    name = "none"
    version = "1.0"

    def is_available(self) -> bool:
        return True

    def extract(self, image_path: Path) -> OCRResult:
        return OCRResult(
            engine=self.name,
            version=self.version,
            full_text="",
            lines=[],
            avg_confidence=0.0,
            runtime_ms=0,
            available=False,
            warning=(
                "No local OCR engine (Tesseract / EasyOCR / PaddleOCR) is installed. "
                "Enter fields manually in the Review Queue or install Tesseract."
            ),
        )


class TesseractOCREngine(BaseOCREngine):
    name = "tesseract"
    version = "pytesseract"

    def __init__(self, tesseract_cmd: Optional[str] = None):
        self._cmd = tesseract_cmd or self._discover_cmd()

    @staticmethod
    def _discover_cmd() -> Optional[str]:
        found = shutil.which("tesseract")
        if found:
            return found
        candidates = (
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path.home() / "AppData" / "Local" / "Tesseract-OCR" / "tesseract.exe",
        )
        for c in candidates:
            if c.exists():
                return str(c)
        return None

    def is_available(self) -> bool:
        if not self._cmd:
            return False
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return False
        return True

    def extract(self, image_path: Path) -> OCRResult:
        import pytesseract
        from PIL import Image

        if not self.is_available():
            return OCRResult(
                engine=self.name,
                version=self.version,
                available=False,
                warning="Tesseract binary not found.",
            )

        pytesseract.pytesseract.tesseract_cmd = self._cmd
        t0 = time.perf_counter()
        with Image.open(image_path) as img:
            data = pytesseract.image_to_data(
                img,
                output_type=pytesseract.Output.DICT,
                config="--oem 3 --psm 6",
            )
        lines_map: dict[tuple[int, int, int], list[tuple[str, float]]] = {}
        n = len(data.get("text", []))
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                conf = -1.0
            if not txt or conf < 0:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines_map.setdefault(key, []).append((txt, conf / 100.0))

        lines: list[OCRLine] = []
        confs: list[float] = []
        for words in lines_map.values():
            line_text = " ".join(w for w, _ in words)
            line_conf = sum(c for _, c in words) / max(len(words), 1)
            lines.append(OCRLine(text=line_text, confidence=round(line_conf, 3)))
            confs.append(line_conf)

        avg = sum(confs) / len(confs) if confs else 0.0
        elapsed = int((time.perf_counter() - t0) * 1000)
        return OCRResult(
            engine=self.name,
            version=self.version,
            full_text="\n".join(ln.text for ln in lines),
            lines=lines,
            avg_confidence=round(avg, 3),
            runtime_ms=elapsed,
            available=True,
        )


class EasyOCREngine(BaseOCREngine):
    """Optional lazy-loaded EasyOCR wrapper (heavier RAM usage; check before enabling)."""

    name = "easyocr"
    version = "lazy"

    def __init__(self) -> None:
        self._reader = None

    def is_available(self) -> bool:
        try:
            import easyocr  # noqa: F401
            return True
        except ImportError:
            return False

    def extract(self, image_path: Path) -> OCRResult:
        if not self.is_available():
            return OCRResult(
                engine=self.name,
                available=False,
                warning="easyocr package is not installed.",
            )
        import easyocr

        t0 = time.perf_counter()
        if self._reader is None:
            self._reader = easyocr.Reader(["en"], gpu=False)
        raw = self._reader.readtext(str(image_path))
        lines: list[OCRLine] = []
        confs: list[float] = []
        for _bbox, txt, conf in raw:
            txt_s = str(txt).strip()
            if not txt_s:
                continue
            c = float(conf)
            lines.append(OCRLine(text=txt_s, confidence=round(c, 3)))
            confs.append(c)
        avg = sum(confs) / len(confs) if confs else 0.0
        return OCRResult(
            engine=self.name,
            version=self.version,
            full_text="\n".join(ln.text for ln in lines),
            lines=lines,
            avg_confidence=round(avg, 3),
            runtime_ms=int((time.perf_counter() - t0) * 1000),
            available=True,
        )


class PaddleOCREngine(BaseOCREngine):
    """Optional lazy-loaded PaddleOCR wrapper."""

    name = "paddleocr"
    version = "lazy"

    def __init__(self) -> None:
        self._ocr = None

    def is_available(self) -> bool:
        try:
            import paddleocr  # noqa: F401
            return True
        except ImportError:
            return False

    def extract(self, image_path: Path) -> OCRResult:
        if not self.is_available():
            return OCRResult(
                engine=self.name,
                available=False,
                warning="paddleocr package is not installed.",
            )
        from paddleocr import PaddleOCR

        t0 = time.perf_counter()
        if self._ocr is None:
            self._ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        raw = self._ocr.ocr(str(image_path), cls=True) or []
        lines: list[OCRLine] = []
        confs: list[float] = []
        for page in raw:
            for item in page or []:
                txt_s, conf = item[1]
                c = float(conf)
                lines.append(OCRLine(text=str(txt_s).strip(), confidence=round(c, 3)))
                confs.append(c)
        avg = sum(confs) / len(confs) if confs else 0.0
        return OCRResult(
            engine=self.name,
            version=self.version,
            full_text="\n".join(ln.text for ln in lines),
            lines=lines,
            avg_confidence=round(avg, 3),
            runtime_ms=int((time.perf_counter() - t0) * 1000),
            available=True,
        )


def select_ocr_engine(settings: Settings) -> BaseOCREngine:
    """Choose OCR engine according to config while respecting offline/privacy defaults."""
    choice = (settings.ocr_backend or "auto").lower()
    if choice == "none":
        return NoOpOCREngine()
    if choice == "tesseract":
        eng = TesseractOCREngine(settings.tesseract_cmd)
        return eng if eng.is_available() else NoOpOCREngine()
    if choice == "easyocr":
        eng = EasyOCREngine()
        return eng if eng.is_available() else NoOpOCREngine()
    if choice == "paddleocr":
        eng = PaddleOCREngine()
        return eng if eng.is_available() else NoOpOCREngine()

    # Auto mode: prefer lightest local engine first.
    for eng in (
        TesseractOCREngine(settings.tesseract_cmd),
        PaddleOCREngine(),
        EasyOCREngine(),
    ):
        if eng.is_available():
            return eng
    return NoOpOCREngine()


def list_ocr_availability(settings: Settings) -> dict[str, bool]:
    return {
        "tesseract": TesseractOCREngine(settings.tesseract_cmd).is_available(),
        "paddleocr": PaddleOCREngine().is_available(),
        "easyocr": EasyOCREngine().is_available(),
        "cloud_ocr_enabled": bool(settings.allow_cloud_ocr and settings.cloud_ocr_api_key),
    }
