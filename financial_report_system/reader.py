from __future__ import annotations

from pathlib import Path
from typing import List, Tuple


SUPPORTED_ENCODINGS = ("utf-8", "gbk", "gb18030")


def read_text_file(file_path: Path) -> Tuple[List[str], str]:
    last_error: UnicodeDecodeError | None = None
    for encoding in SUPPORTED_ENCODINGS:
        try:
            with file_path.open("r", encoding=encoding) as handle:
                return handle.readlines(), encoding
        except UnicodeDecodeError as error:
            last_error = error

    if last_error is not None:
        raise last_error

    raise UnicodeDecodeError("utf-8", b"", 0, 1, f"无法读取文件: {file_path}")
