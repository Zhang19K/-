from __future__ import annotations

from pathlib import Path
from typing import Iterable, List


RESULT_DIR_PREFIX = "识别结果_"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def scan_txt_files(input_dir: Path) -> List[Path]:
    return _scan_files(input_dir, allowed_extensions={".txt"})


def scan_image_files(input_dir: Path) -> List[Path]:
    return _scan_files(input_dir, allowed_extensions=IMAGE_EXTENSIONS)


def _scan_files(input_dir: Path, allowed_extensions: Iterable[str]) -> List[Path]:
    normalized_extensions = {extension.lower() for extension in allowed_extensions}
    return sorted(
        path
        for path in input_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() in normalized_extensions
        and not any(part.startswith(RESULT_DIR_PREFIX) for part in path.parts)
    )
