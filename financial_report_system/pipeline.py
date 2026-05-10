from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Optional

from financial_report_system.aggregator import build_daily_summary
from financial_report_system.config_loader import load_config
from financial_report_system.deduper import mark_duplicate_candidates
from financial_report_system.exporter import export_results
from financial_report_system.models import OCRTextRecord, ParseErrorRecord, PipelineResult
from financial_report_system.ocr_engine import (
    DEFAULT_OCR_LANGUAGE,
    ensure_tesseract_available,
    extract_image_ocr_result,
)
from financial_report_system.ocr_parser import parse_ocr_columns, parse_ocr_text
from financial_report_system.parser import detect_file_format, parse_bill_blocks, parse_bill_line
from financial_report_system.reader import read_text_file
from financial_report_system.scanner import scan_image_files, scan_txt_files


def run_pipeline(
    input_dir: Path,
    output_root: Optional[Path] = None,
    config_path: Optional[Path] = None,
    input_mode: str = "txt",
    tesseract_cmd: Optional[str] = None,
) -> PipelineResult:
    input_dir = input_dir.resolve()
    if not input_dir.exists() or not input_dir.is_dir():
        raise ValueError(f"输入目录不存在或不是文件夹: {input_dir}")
    if input_mode not in {"txt", "image"}:
        raise ValueError(f"不支持的输入模式: {input_mode}")

    config = load_config(config_path)
    root_dir = output_root.resolve() if output_root else input_dir
    output_dir = root_dir / f"识别结果_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    if input_mode == "image":
        return _run_image_pipeline(
            input_dir=input_dir,
            output_dir=output_dir,
            config=config,
            tesseract_cmd=tesseract_cmd,
            config_path=config_path,
        )

    return _run_text_pipeline(
        input_dir=input_dir,
        output_dir=output_dir,
        config=config,
        config_path=config_path,
    )


def _run_text_pipeline(
    input_dir: Path,
    output_dir: Path,
    config,
    config_path: Optional[Path],
) -> PipelineResult:
    txt_files = scan_txt_files(input_dir)
    records = []
    errors: List[ParseErrorRecord] = []
    run_logs = [
        f"run_at={datetime.now().isoformat()}",
        "input_mode=txt",
        f"input_dir={input_dir}",
        f"output_dir={output_dir}",
        f"config_path={config_path or 'default'}",
        f"scanned_files={len(txt_files)}",
    ]

    for file_path in txt_files:
        try:
            lines, encoding = read_text_file(file_path)
            run_logs.append(f"read_file={file_path} encoding={encoding} lines={len(lines)}")
        except UnicodeDecodeError as error:
            errors.append(
                ParseErrorRecord(
                    source_file=str(file_path),
                    line_no=0,
                    raw_text="",
                    reason=f"文件读取失败: {error}",
                    record_format="file",
                )
            )
            run_logs.append(f"read_failed={file_path} error={error}")
            continue

        record_format = detect_file_format(lines)
        run_logs.append(f"detected_format={file_path} format={record_format}")

        if record_format == "block":
            file_records, file_errors = parse_bill_blocks(
                lines=lines,
                source_file=str(file_path),
                config=config,
            )
            records.extend(file_records)
            errors.extend(file_errors)
            run_logs.append(
                f"block_parse_stats={file_path} records={len(file_records)} errors={len(file_errors)}"
            )
            continue

        line_success = 0
        line_errors = 0
        for line_no, line in enumerate(lines, start=1):
            record, parse_error = parse_bill_line(
                line=line,
                source_file=str(file_path),
                line_no=line_no,
                config=config,
            )
            if record:
                records.append(record)
                line_success += 1
            if parse_error:
                errors.append(parse_error)
                line_errors += 1

        run_logs.append(f"line_parse_stats={file_path} records={line_success} errors={line_errors}")

    return _finalize_pipeline_output(
        output_dir=output_dir,
        scanned_files=len(txt_files),
        records=records,
        errors=errors,
        run_logs=run_logs,
        ocr_text_records=[],
    )


def _run_image_pipeline(
    input_dir: Path,
    output_dir: Path,
    config,
    tesseract_cmd: Optional[str],
    config_path: Optional[Path],
) -> PipelineResult:
    image_files = scan_image_files(input_dir)
    tesseract_version, available_languages = ensure_tesseract_available(tesseract_cmd=tesseract_cmd)

    records = []
    errors: List[ParseErrorRecord] = []
    ocr_text_records: List[OCRTextRecord] = []
    run_logs = [
        f"run_at={datetime.now().isoformat()}",
        "input_mode=image",
        f"input_dir={input_dir}",
        f"output_dir={output_dir}",
        f"config_path={config_path or 'default'}",
        f"scanned_files={len(image_files)}",
        "ocr_engine=tesseract",
        f"ocr_version={tesseract_version}",
        f"ocr_languages_available={','.join(available_languages)}",
        f"ocr_language_requested={DEFAULT_OCR_LANGUAGE}",
    ]

    for file_path in image_files:
        try:
            ocr_result = extract_image_ocr_result(file_path, language=DEFAULT_OCR_LANGUAGE)
            run_logs.append(
                f"ocr_file={file_path} layout_mode={ocr_result.layout_mode} "
                f"column_count={len(ocr_result.columns)} strategy={ocr_result.primary_strategy_name} "
                f"text_length={len(ocr_result.combined_text)}"
            )
        except RuntimeError as error:
            errors.append(
                ParseErrorRecord(
                    source_file=str(file_path),
                    line_no=1,
                    raw_text="",
                    reason=str(error),
                    record_format="image_block",
                    source_type="image",
                )
            )
            run_logs.append(f"ocr_failed={file_path} error={error}")
            continue

        for column in ocr_result.columns:
            ocr_text_records.append(
                OCRTextRecord(
                    source_file=str(file_path),
                    ocr_text=column.text,
                    ocr_engine="tesseract",
                    ocr_language=DEFAULT_OCR_LANGUAGE,
                    layout_mode=ocr_result.layout_mode,
                    column_name=column.column_name,
                    strategy_name=column.strategy_name,
                )
            )

        for column in ocr_result.columns:
            run_logs.append(
                f"ocr_column={file_path} column={column.column_name} "
                f"strategy={column.strategy_name} text_length={len(column.text)}"
            )

        image_records, image_errors = parse_ocr_columns(
            columns=ocr_result.columns,
            source_file=str(file_path),
            config=config,
        )
        records.extend(image_records)
        errors.extend(image_errors)
        run_logs.append(
            f"image_parse_stats={file_path} records={len(image_records)} errors={len(image_errors)}"
        )

    return _finalize_pipeline_output(
        output_dir=output_dir,
        scanned_files=len(image_files),
        records=records,
        errors=errors,
        run_logs=run_logs,
        ocr_text_records=ocr_text_records,
    )


def _finalize_pipeline_output(
    output_dir: Path,
    scanned_files: int,
    records,
    errors,
    run_logs: List[str],
    ocr_text_records: List[OCRTextRecord],
) -> PipelineResult:
    duplicates = mark_duplicate_candidates(records)
    summaries = build_daily_summary(records)
    run_logs.extend(
        [
            f"success_records={len(records)}",
            f"failed_records={len(errors)}",
            f"duplicate_records={len(duplicates)}",
            f"summary_days={len(summaries)}",
        ]
    )

    export_results(
        output_dir=output_dir,
        records=records,
        summaries=summaries,
        duplicates=duplicates,
        errors=errors,
        run_logs=run_logs,
        ocr_text_records=ocr_text_records,
    )

    return PipelineResult(
        output_dir=output_dir,
        scanned_files=scanned_files,
        success_records=len(records),
        failed_records=len(errors),
        duplicate_records=len(duplicates),
    )
