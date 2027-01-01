from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps


@dataclass
class ProcessedImageResult:
    derived_path: Optional[Path]
    ocr_image_path: Optional[Path]
    width: int
    height: int
    rotation_applied: int
    blur_score: float
    brightness: float
    perceptual_hash: str
    quality_flags: list[str] = field(default_factory=list)


def compute_dhash(gray: np.ndarray, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (hex) for near-duplicate photo detection."""
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return f"{bits:016x}"


def hamming_distance_hex(hash_a: Optional[str], hash_b: Optional[str]) -> int:
    if not hash_a or not hash_b:
        return 64
    try:
        return (int(hash_a, 16) ^ int(hash_b, 16)).bit_count()
    except ValueError:
        return 64


def _load_with_exif_orientation(path: Path) -> np.ndarray:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        arr = np.array(img)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def _horizontal_text_energy(gray: np.ndarray) -> float:
    """Higher score when strong horizontal edges/text lines dominate over vertical."""
    small = gray
    h, w = gray.shape[:2]
    max_dim = 800
    if max(h, w) > max_dim:
        scale = max_dim / max(h, w)
        small = cv2.resize(gray, (int(w * scale), int(h * scale)))

    # Binarize dark ink / table rules on light paper.
    inv = cv2.adaptiveThreshold(
        small, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 12
    )
    row_sum = inv.sum(axis=1).astype(np.float32)
    col_sum = inv.sum(axis=0).astype(np.float32)
    row_var = float(np.var(row_sum))
    col_var = float(np.var(col_sum))

    # Measure Sobel directional strength (horizontal lines create high |dy|).
    grad_x = np.abs(cv2.Sobel(small, cv2.CV_32F, 1, 0, ksize=3))
    grad_y = np.abs(cv2.Sobel(small, cv2.CV_32F, 0, 1, ksize=3))
    hv_ratio = float(grad_y.mean() / (grad_x.mean() + 1e-5))
    return (row_var / (col_var + 1e-5)) * hv_ratio


def _is_document_like(gray: np.ndarray) -> bool:
    """Check if image looks like a printed/handwritten light-background document."""
    light_ratio = float(np.mean(gray > 165))
    return light_ratio >= 0.35


def detect_rotation_90(bgr: np.ndarray) -> int:
    """Return clockwise rotation (0, 90, 180, 270) needed to orient a document upright.

    For non-document scenes (AC units, outdoor installs), keep 0 unless EXIF rotated.
    For printed forms, check whether rotating 90° improves horizontal text/table energy.
    """
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if not _is_document_like(gray):
        return 0

    score_0 = _horizontal_text_energy(gray)
    rot_90 = cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE)
    score_90 = _horizontal_text_energy(rot_90)

    # Rotate 90° clockwise only when the gain is clearly meaningful.
    if score_90 > score_0 * 1.35:
        return 90
    return 0


def _apply_rotation(bgr: np.ndarray, angle_cw: int) -> np.ndarray:
    if angle_cw == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if angle_cw == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if angle_cw == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return bgr


def preprocess_image(
    source_path: Path,
    derived_dir: Path,
    attachment_key: str,
    min_blur_score: float = 45.0,
    max_ocr_dim: int = 1800,
) -> ProcessedImageResult:
    """Run non-destructive preprocessing; original file at source_path is never modified."""
    derived_dir.mkdir(parents=True, exist_ok=True)
    bgr = _load_with_exif_orientation(source_path)

    rotation_applied = detect_rotation_90(bgr)
    if rotation_applied:
        bgr = _apply_rotation(bgr, rotation_applied)

    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    dhash = compute_dhash(gray)

    flags: list[str] = []
    if blur_score < min_blur_score:
        flags.append("blurry_image")
    if brightness < 60:
        flags.append("too_dark")
    elif brightness > 238:
        flags.append("overexposed")
    if min(h, w) < 400:
        flags.append("low_resolution")
    if rotation_applied:
        flags.append(f"auto_rotated_{rotation_applied}deg")

    # Save display-oriented color preview (capped at 1600px to keep memory & UI fast).
    preview = bgr
    if max(h, w) > 1600:
        scale = 1600 / max(h, w)
        preview = cv2.resize(
            bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA
        )
    derived_path = derived_dir / f"{attachment_key}_preview.png"
    cv2.imwrite(str(derived_path), preview)

    # Save enhanced grayscale working image for OCR (denoise + CLAHE contrast).
    ocr_src = bgr
    if max(h, w) > max_ocr_dim:
        scale = max_ocr_dim / max(h, w)
        ocr_src = cv2.resize(
            bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA
        )
    ocr_gray = cv2.cvtColor(ocr_src, cv2.COLOR_BGR2GRAY)
    denoised = cv2.fastNlMeansDenoising(ocr_gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)
    ocr_path = derived_dir / f"{attachment_key}_ocr.png"
    cv2.imwrite(str(ocr_path), enhanced)

    return ProcessedImageResult(
        derived_path=derived_path,
        ocr_image_path=ocr_path,
        width=w,
        height=h,
        rotation_applied=rotation_applied,
        blur_score=round(blur_score, 2),
        brightness=round(brightness, 2),
        perceptual_hash=dhash,
        quality_flags=flags,
    )
