from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageFilter
from pytesseract import TesseractError, TesseractNotFoundError


DEFAULT_OCR_LANGUAGE = "chi_sim+eng"
DEFAULT_OCR_CONFIG = "--psm 6"
TWO_COLUMN_PRIMARY_CONFIG = "--psm 3"
REQUIRED_IMAGE_LANGUAGE = "chi_sim"
OCR_HINT_LABELS = ("发票号码", "日期", "金额", "项目", "备注")
STRUCTURED_KEYWORDS = ("发票号码", "日期", "金额", "项目", "备注")
DATE_PATTERN = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")
AMOUNT_PATTERN = re.compile(r"(?<!\d)\d{2,}(?:\.\d{2})")
INVOICE_PATTERN = re.compile(r"[A-Z]{2,}\d{6,}")


@dataclass
class OCRStrategyResult:
    text: str
    strategy_name: str
    score: int


@dataclass
class OCRColumnResult:
    column_name: str
    text: str
    strategy_name: str
    score: int
    ocr_config: str


@dataclass
class ImageOCRResult:
    layout_mode: str
    columns: List[OCRColumnResult]

    @property
    def combined_text(self) -> str:
        return "\n\n".join(column.text for column in self.columns if column.text.strip())

    @property
    def primary_strategy_name(self) -> str:
        if not self.columns:
            return ""
        if len(self.columns) == 1:
            return self.columns[0].strategy_name
        return ",".join(f"{column.column_name}:{column.strategy_name}" for column in self.columns)


def ensure_tesseract_available(tesseract_cmd: Optional[str] = None) -> Tuple[str, List[str]]:
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    try:
        version = str(pytesseract.get_tesseract_version()).splitlines()[0]
    except (TesseractNotFoundError, FileNotFoundError) as error:
        raise RuntimeError(
            "未检测到 Tesseract OCR。请先安装 Tesseract，并将其加入 PATH，"
            "或通过 --tesseract-cmd 指定可执行文件路径。"
        ) from error
    except Exception as error:  # pragma: no cover - defensive path
        raise RuntimeError(f"Tesseract OCR 环境检查失败: {error}") from error

    try:
        languages = sorted(pytesseract.get_languages(config=""))
    except Exception as error:  # pragma: no cover - defensive path
        raise RuntimeError(f"无法读取 Tesseract 语言包列表: {error}") from error

    if REQUIRED_IMAGE_LANGUAGE not in languages:
        installed = ", ".join(languages) if languages else "无"
        raise RuntimeError(
            "Tesseract 缺少中文语言包 chi_sim。"
            f"当前已安装语言: {installed}。"
            "请安装 chi_sim.traineddata 或重新安装并勾选简体中文语言包后再运行图片识别。"
        )

    return version, languages


def extract_text_from_image(
    image_path: Path,
    language: str = DEFAULT_OCR_LANGUAGE,
) -> Tuple[str, str]:
    result = extract_image_ocr_result(image_path=image_path, language=language)
    return result.combined_text, result.primary_strategy_name


def extract_image_ocr_result(
    image_path: Path,
    language: str = DEFAULT_OCR_LANGUAGE,
) -> ImageOCRResult:
    try:
        image = Image.open(image_path)
    except OSError as error:
        raise RuntimeError(f"图片无法打开: {error}") from error

    rgb_image = image.convert("RGB")
    layout_mode, column_images = split_image_for_ocr(rgb_image)

    column_results: List[OCRColumnResult] = []
    for column_name, column_image in column_images:
        column_results.append(
            extract_best_ocr_for_image(
                image=column_image,
                language=language,
                column_name=column_name,
                preferred_config=TWO_COLUMN_PRIMARY_CONFIG if layout_mode == "two_column" else DEFAULT_OCR_CONFIG,
                allowed_configs=(TWO_COLUMN_PRIMARY_CONFIG, DEFAULT_OCR_CONFIG, "--psm 11")
                if layout_mode == "two_column"
                else (DEFAULT_OCR_CONFIG, "--psm 4"),
            )
        )

    if not any(column.text.strip() for column in column_results):
        raise RuntimeError("OCR 未识别出有效文本")

    return ImageOCRResult(layout_mode=layout_mode, columns=column_results)


def split_image_for_ocr(image: Image.Image) -> Tuple[str, List[Tuple[str, Image.Image]]]:
    layout_mode, split_x = detect_image_layout(image)
    if layout_mode != "two_column" or split_x is None:
        return "single_column", [("full_image", image)]

    return "two_column", split_two_column_image(image, split_x)


def detect_image_layout(image: Image.Image) -> Tuple[str, Optional[int]]:
    grayscale = np.array(image.convert("L"))
    text_mask = build_text_mask(grayscale)
    if text_mask.size == 0:
        return "single_column", None

    active_rows = np.where(text_mask.mean(axis=1) > 0.003)[0]
    if active_rows.size == 0:
        return "single_column", None

    top = int(active_rows[0])
    bottom = int(active_rows[-1]) + 1
    content_mask = text_mask[top:bottom]
    width = content_mask.shape[1]

    if width < 400:
        return "single_column", None

    column_density = content_mask.mean(axis=0)
    kernel_size = max(9, width // 80)
    if kernel_size % 2 == 0:
        kernel_size += 1
    smoothing_kernel = np.ones(kernel_size, dtype=np.float32) / kernel_size
    smoothed_density = np.convolve(column_density, smoothing_kernel, mode="same")

    search_start = int(width * 0.3)
    search_end = int(width * 0.7)
    if search_end <= search_start:
        return "single_column", None

    middle_slice = smoothed_density[search_start:search_end]
    if middle_slice.size == 0:
        return "single_column", None

    valley_index = int(np.argmin(middle_slice)) + search_start
    valley_threshold = max(float(smoothed_density.max()) * 0.18, 0.0025)

    left = valley_index
    while left > search_start and smoothed_density[left - 1] <= valley_threshold:
        left -= 1
    right = valley_index
    while right < search_end - 1 and smoothed_density[right + 1] <= valley_threshold:
        right += 1

    valley_width = right - left + 1
    if valley_width < max(int(width * 0.035), 18):
        return "single_column", None

    left_peak = float(smoothed_density[:left].max()) if left > 0 else 0.0
    right_peak = float(smoothed_density[right + 1 :].max()) if right + 1 < width else 0.0
    if left_peak < 0.01 or right_peak < 0.01:
        return "single_column", None

    split_x = (left + right) // 2
    if split_x <= int(width * 0.22) or split_x >= int(width * 0.78):
        return "single_column", None

    return "two_column", split_x


def split_two_column_image(image: Image.Image, split_x: int) -> List[Tuple[str, Image.Image]]:
    grayscale = np.array(image.convert("L"))
    text_mask = build_text_mask(grayscale)
    width, height = image.size
    padding = max(12, width // 100)

    left_bounds = crop_bounds_from_mask(text_mask, 0, split_x, width=width, height=height, padding=padding)
    right_bounds = crop_bounds_from_mask(
        text_mask,
        split_x,
        width,
        width=width,
        height=height,
        padding=padding,
    )

    return [
        ("left_column", image.crop(left_bounds)),
        ("right_column", image.crop(right_bounds)),
    ]


def crop_bounds_from_mask(
    text_mask: np.ndarray,
    x_start: int,
    x_end: int,
    *,
    width: int,
    height: int,
    padding: int,
) -> Tuple[int, int, int, int]:
    column_mask = text_mask[:, x_start:x_end]
    active_rows = np.where(column_mask.mean(axis=1) > 0.003)[0]
    active_cols = np.where(column_mask.mean(axis=0) > 0.003)[0]

    if active_rows.size == 0 or active_cols.size == 0:
        return (x_start, 0, x_end, height)

    left = max(0, x_start + int(active_cols[0]) - padding)
    right = min(width, x_start + int(active_cols[-1]) + padding + 1)
    top = max(0, int(active_rows[0]) - padding)
    bottom = min(height, int(active_rows[-1]) + padding + 1)
    return (left, top, right, bottom)


def build_text_mask(grayscale: np.ndarray) -> np.ndarray:
    _, thresholded = cv2.threshold(grayscale, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return (thresholded > 0).astype(np.uint8)


def extract_best_ocr_for_image(
    image: Image.Image,
    language: str,
    column_name: str,
    preferred_config: str,
    allowed_configs: Sequence[str],
) -> OCRColumnResult:
    results: List[OCRStrategyResult] = []
    for image_strategy_name, prepared_image in generate_ocr_images(image):
        for ocr_config in allowed_configs:
            try:
                text = pytesseract.image_to_string(
                    prepared_image,
                    lang=language,
                    config=ocr_config,
                ).strip()
            except TesseractNotFoundError as error:
                raise RuntimeError(
                    "未检测到 Tesseract OCR。请先安装 Tesseract，并将其加入 PATH，"
                    "或通过 --tesseract-cmd 指定可执行文件路径。"
                ) from error
            except TesseractError as error:
                raise RuntimeError(f"OCR 识别失败: {error}") from error

            score = score_ocr_text(text)
            if ocr_config == preferred_config:
                score += 2

            results.append(
                OCRStrategyResult(
                    text=text,
                    strategy_name=f"{image_strategy_name}_{normalize_config_name(ocr_config)}",
                    score=score,
                )
            )

    best_result = max(results, key=lambda item: (item.score, len(item.text)), default=None)
    if best_result is None or not best_result.text.strip():
        raise RuntimeError("OCR 未识别出有效文本")

    return OCRColumnResult(
        column_name=column_name,
        text=best_result.text,
        strategy_name=best_result.strategy_name,
        score=best_result.score,
        ocr_config=extract_config_from_strategy_name(best_result.strategy_name),
    )


def generate_ocr_images(image: Image.Image) -> Sequence[Tuple[str, Image.Image]]:
    rgb_image = image.convert("RGB")
    grayscale = np.array(rgb_image.convert("L"))
    enlarged = cv2.resize(grayscale, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    denoised = cv2.medianBlur(enlarged, 3)
    thresholded = cv2.adaptiveThreshold(
        denoised,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    sharpened = Image.fromarray(thresholded).filter(ImageFilter.SHARPEN)

    return (
        ("original", rgb_image),
        ("enlarged_grayscale", Image.fromarray(enlarged)),
        ("adaptive_threshold", Image.fromarray(thresholded)),
        ("sharpened_threshold", sharpened),
    )


def score_ocr_text(text: str) -> int:
    label_hits = sum(text.count(label) for label in OCR_HINT_LABELS)
    invoice_matches = INVOICE_PATTERN.findall(text)
    invoice_hits = len(invoice_matches)
    invoice_quality = sum(len(match) for match in invoice_matches)
    date_hits = len(DATE_PATTERN.findall(text))
    amount_hits = len(AMOUNT_PATTERN.findall(text))
    non_empty_lines = len([line for line in text.splitlines() if line.strip()])
    penalty = score_line_merge_penalty(text)
    return (
        label_hits * 10
        + invoice_hits * 5
        + invoice_quality
        + date_hits * 5
        + amount_hits * 3
        + non_empty_lines
        - penalty
    )


def score_line_merge_penalty(text: str) -> int:
    penalty = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        structured_hits = sum(line.count(keyword) for keyword in STRUCTURED_KEYWORDS)
        if structured_hits > 1:
            penalty += (structured_hits - 1) * 12

        invoice_hits = len(INVOICE_PATTERN.findall(line))
        if invoice_hits > 1:
            penalty += (invoice_hits - 1) * 14

        date_hits = len(DATE_PATTERN.findall(line))
        if date_hits > 1:
            penalty += (date_hits - 1) * 10

        amount_hits = len(AMOUNT_PATTERN.findall(line))
        if amount_hits > 1:
            penalty += (amount_hits - 1) * 8

    return penalty


def normalize_config_name(ocr_config: str) -> str:
    parts = ocr_config.split()
    if len(parts) >= 2:
        return f"psm{parts[-1]}"
    return ocr_config.replace(" ", "_")


def extract_config_from_strategy_name(strategy_name: str) -> str:
    if strategy_name.endswith("_psm3"):
        return "--psm 3"
    if strategy_name.endswith("_psm4"):
        return "--psm 4"
    if strategy_name.endswith("_psm11"):
        return "--psm 11"
    return DEFAULT_OCR_CONFIG
