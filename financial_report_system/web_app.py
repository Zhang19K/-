from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List
from uuid import uuid4

from flask import Flask, redirect, render_template, request, send_file, url_for

from financial_report_system.pipeline import run_pipeline
from financial_report_system.scanner import IMAGE_EXTENSIONS


BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = BASE_DIR / "templates"
WEB_UPLOADS_DIR = BASE_DIR / "web_uploads"
WEB_RESULTS_DIR = BASE_DIR / "web_results"
TEXT_EXTENSIONS = {".txt"}
SUPPORTED_UPLOAD_EXTENSIONS = TEXT_EXTENSIONS | IMAGE_EXTENSIONS


@dataclass
class ResultViewModel:
    output_dir: str = "-"
    input_mode: str = "-"
    source_summary: str = "-"
    scanned_files: int = 0
    success_records: int = 0
    failed_records: int = 0
    duplicate_records: int = 0
    files: Dict[str, str] = field(default_factory=dict)
    summary_headers: List[str] = field(default_factory=list)
    summary_rows: List[List[str]] = field(default_factory=list)
    detail_headers: List[str] = field(default_factory=list)
    detail_rows: List[List[str]] = field(default_factory=list)
    errors_headers: List[str] = field(default_factory=list)
    errors_rows: List[List[str]] = field(default_factory=list)


def create_app() -> Flask:
    app = Flask(__name__, template_folder=str(TEMPLATE_DIR))
    app.config["LAST_RESULT"] = ResultViewModel()

    @app.route("/", methods=["GET"])
    def index():
        return render_template(
            "web_index.html",
            result=app.config["LAST_RESULT"],
            error_message="",
            form_data=_default_form_data(),
        )

    @app.route("/run", methods=["POST"])
    def run():
        form_data = {
            "input_mode": request.form.get("input_mode", "auto").strip() or "auto",
            "tesseract_cmd": request.form.get("tesseract_cmd", "").strip(),
        }
        uploaded_files = [
            file
            for file in (
                request.files.getlist("source_files")
                + request.files.getlist("source_folder_files")
            )
            if file and file.filename
        ]

        try:
            if not uploaded_files:
                raise ValueError("请先上传要识别的 txt 文本或票据图片。")

            upload_dir, saved_files = save_uploaded_files(uploaded_files)
            effective_mode = resolve_input_mode(form_data["input_mode"], saved_files)

            result = run_pipeline(
                input_dir=upload_dir,
                output_root=WEB_RESULTS_DIR,
                config_path=None,
                input_mode=effective_mode,
                tesseract_cmd=form_data["tesseract_cmd"] or None,
            )
            app.config["LAST_RESULT"] = build_result_view_model(
                result=result,
                input_mode=effective_mode,
                source_summary=build_source_summary(saved_files),
            )
            return redirect(url_for("index"))
        except Exception as error:  # noqa: BLE001
            return render_template(
                "web_index.html",
                result=app.config["LAST_RESULT"],
                error_message=str(error),
                form_data=form_data,
            )

    @app.route("/download/<file_key>", methods=["GET"])
    def download(file_key: str):
        result: ResultViewModel = app.config["LAST_RESULT"]
        file_path = result.files.get(file_key)
        if not file_path:
            return redirect(url_for("index"))
        return send_file(file_path, as_attachment=False)

    return app


def build_result_view_model(result, input_mode: str, source_summary: str) -> ResultViewModel:
    output_dir = result.output_dir.resolve()
    summary_headers, summary_rows = read_csv_preview(output_dir / "daily_summary.csv")
    detail_headers, detail_rows = read_csv_preview(output_dir / "bill_details.csv")
    errors_headers, errors_rows = read_csv_preview(output_dir / "parse_errors.csv")

    return ResultViewModel(
        output_dir=str(output_dir),
        input_mode="图片模式" if input_mode == "image" else "文本模式",
        source_summary=source_summary,
        scanned_files=result.scanned_files,
        success_records=result.success_records,
        failed_records=result.failed_records,
        duplicate_records=result.duplicate_records,
        files=build_file_links(output_dir),
        summary_headers=summary_headers,
        summary_rows=summary_rows[:8],
        detail_headers=detail_headers,
        detail_rows=detail_rows[:8],
        errors_headers=errors_headers,
        errors_rows=errors_rows[:8],
    )


def save_uploaded_files(uploaded_files) -> tuple[Path, List[Path]]:
    WEB_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    upload_dir = WEB_UPLOADS_DIR / f"upload_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}"
    upload_dir.mkdir(parents=True, exist_ok=True)

    saved_files: List[Path] = []
    for index, uploaded_file in enumerate(uploaded_files, start=1):
        source_name = Path(uploaded_file.filename).name
        if not source_name:
            continue

        suffix = Path(source_name).suffix.lower()
        if suffix not in SUPPORTED_UPLOAD_EXTENSIONS:
            continue

        target_name = build_safe_upload_name(index, Path(source_name).stem, suffix)
        target_path = upload_dir / target_name
        uploaded_file.save(target_path)
        saved_files.append(target_path)

    if not saved_files:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise ValueError("上传的文件格式不受支持。请上传 txt、png、jpg、jpeg、bmp、tif、tiff 或 webp 文件。")

    return upload_dir, saved_files


def build_safe_upload_name(index: int, stem: str, suffix: str) -> str:
    safe_stem = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in stem).strip("_")
    if not safe_stem:
        safe_stem = f"file_{index}"
    return f"{index:03d}_{safe_stem}{suffix}"


def resolve_input_mode(selected_mode: str, saved_files: Iterable[Path]) -> str:
    suffixes = {path.suffix.lower() for path in saved_files}
    has_text = any(suffix in TEXT_EXTENSIONS for suffix in suffixes)
    has_image = any(suffix in IMAGE_EXTENSIONS for suffix in suffixes)

    if selected_mode in {"txt", "image"}:
        if selected_mode == "txt" and has_image and not has_text:
            raise ValueError("当前上传的是图片文件，请切换到图片模式或自动识别。")
        if selected_mode == "image" and has_text and not has_image:
            raise ValueError("当前上传的是 txt 文件，请切换到文本模式或自动识别。")
        if has_text and has_image:
            raise ValueError("同一次上传请只放一种类型的文件。请分开上传文本账单和票据图片。")
        return selected_mode

    if has_text and has_image:
        raise ValueError("自动识别模式下，当前同时上传了 txt 和图片。请分开上传后再识别。")
    if has_image:
        return "image"
    return "txt"


def build_source_summary(saved_files: Iterable[Path]) -> str:
    saved_files = list(saved_files)
    text_count = sum(1 for path in saved_files if path.suffix.lower() in TEXT_EXTENSIONS)
    image_count = sum(1 for path in saved_files if path.suffix.lower() in IMAGE_EXTENSIONS)
    parts = [f"本次导入 {len(saved_files)} 个文件"]
    if text_count:
        parts.append(f"{text_count} 个文本")
    if image_count:
        parts.append(f"{image_count} 张图片")
    return "，".join(parts)


def build_file_links(output_dir: Path) -> Dict[str, str]:
    file_map = {
        "bill_details_csv": output_dir / "bill_details.csv",
        "bill_details_xlsx": output_dir / "bill_details.xlsx",
        "daily_summary_csv": output_dir / "daily_summary.csv",
        "daily_summary_xlsx": output_dir / "daily_summary.xlsx",
        "parse_errors_csv": output_dir / "parse_errors.csv",
        "duplicate_candidates_csv": output_dir / "duplicate_candidates.csv",
        "ocr_texts_csv": output_dir / "ocr_texts.csv",
    }
    return {key: str(path) for key, path in file_map.items() if path.exists()}


def read_csv_preview(file_path: Path) -> tuple[List[str], List[List[str]]]:
    if not file_path.exists():
        return [], []

    with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        rows = list(reader)

    if not rows:
        return [], []

    headers = rows[0]
    body = [[truncate_cell(cell) for cell in row] for row in rows[1:]]
    return headers, body


def truncate_cell(value: str, limit: int = 60) -> str:
    if len(value) <= limit:
        return value
    return f"{value[:limit]}..."


def _default_form_data() -> dict:
    return {
        "input_mode": "auto",
        "tesseract_cmd": r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    }
