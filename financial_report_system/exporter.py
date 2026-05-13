from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import List

import pandas as pd

from financial_report_system.models import BillRecord, DailySummary, OCRTextRecord, ParseErrorRecord


DETAIL_COLUMNS = [
    "source_file",
    "source_type",
    "line_no",
    "record_format",
    "bill_date",
    "amount",
    "direction",
    "category",
    "description",
    "title",
    "invoice_number",
    "project",
    "remark",
    "missing_fields",
    "ocr_text",
    "raw_text",
    "parse_status",
    "is_duplicate_suspected",
    "duplicate_fingerprint",
]
SUMMARY_COLUMNS = ["日期", "收入总额", "支出总额", "净额", "总笔数", "收入笔数", "支出笔数"]
ERROR_COLUMNS = [
    "source_file",
    "source_type",
    "line_no",
    "record_format",
    "ocr_text",
    "raw_text",
    "reason",
    "parse_status",
]
OCR_TEXT_COLUMNS = [
    "source_file",
    "source_type",
    "ocr_engine",
    "ocr_language",
    "layout_mode",
    "column_name",
    "strategy_name",
    "ocr_text",
]


def export_results(
    output_dir: Path,
    records: List[BillRecord],
    summaries: List[DailySummary],
    duplicates: List[BillRecord],
    errors: List[ParseErrorRecord],
    run_logs: List[str],
    ocr_text_records: List[OCRTextRecord] | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    details_df = pd.DataFrame([_bill_record_to_row(record) for record in records], columns=DETAIL_COLUMNS)
    summary_df = pd.DataFrame([_daily_summary_to_row(summary) for summary in summaries], columns=SUMMARY_COLUMNS)
    duplicate_df = pd.DataFrame([_bill_record_to_row(record) for record in duplicates], columns=DETAIL_COLUMNS)
    error_df = pd.DataFrame([_error_to_row(error) for error in errors], columns=ERROR_COLUMNS)
    details_csv_df = _prepare_csv_display_frame(details_df)
    duplicate_csv_df = _prepare_csv_display_frame(duplicate_df)
    error_csv_df = _prepare_csv_display_frame(error_df)

    _write_csv(details_csv_df, output_dir / "bill_details.csv")
    _write_excel(details_df, output_dir / "bill_details.xlsx", "bill_details")
    _write_csv(summary_df, output_dir / "daily_summary.csv")
    _write_excel(summary_df, output_dir / "daily_summary.xlsx", "daily_summary")
    _write_csv(duplicate_csv_df, output_dir / "duplicate_candidates.csv")
    _write_csv(error_csv_df, output_dir / "parse_errors.csv")

    if ocr_text_records:
        ocr_text_df = pd.DataFrame(
            [_ocr_text_record_to_row(record) for record in ocr_text_records],
            columns=OCR_TEXT_COLUMNS,
        )
        _write_csv(_prepare_csv_display_frame(ocr_text_df), output_dir / "ocr_texts.csv")

    (output_dir / "run_log.txt").write_text("\n".join(run_logs), encoding="utf-8")


def _write_csv(data_frame: pd.DataFrame, file_path: Path) -> None:
    data_frame.to_csv(file_path, index=False, encoding="utf-8-sig")


def _write_excel(data_frame: pd.DataFrame, file_path: Path, sheet_name: str) -> None:
    with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
        data_frame.to_excel(writer, sheet_name=sheet_name, index=False)


def _prepare_csv_display_frame(data_frame: pd.DataFrame) -> pd.DataFrame:
    csv_frame = data_frame.copy()
    for column in csv_frame.columns:
        if csv_frame[column].dtype == object:
            csv_frame[column] = csv_frame[column].map(_normalize_csv_cell)
    return csv_frame


def _normalize_csv_cell(value):
    if not isinstance(value, str):
        return value

    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\n\n", "\n")
    text = text.replace("\n", " | ")
    text = text.replace("\t", " ")
    text = " ".join(text.split())
    text = text.replace(" | | ", " | ")
    return text.strip()


def _bill_record_to_row(record: BillRecord) -> dict:
    return {
        "source_file": record.source_file,
        "source_type": record.source_type,
        "line_no": record.line_no,
        "record_format": record.record_format,
        "bill_date": record.bill_date.isoformat(),
        "amount": _decimal_to_float(record.amount),
        "direction": record.direction,
        "category": record.category,
        "description": record.description,
        "title": record.title,
        "invoice_number": record.invoice_number,
        "project": record.project,
        "remark": record.remark,
        "missing_fields": "、".join(record.missing_fields),
        "ocr_text": record.ocr_text,
        "raw_text": record.raw_text,
        "parse_status": record.parse_status,
        "is_duplicate_suspected": record.is_duplicate_suspected,
        "duplicate_fingerprint": record.duplicate_fingerprint,
    }


def _daily_summary_to_row(summary: DailySummary) -> dict:
    return {
        "日期": summary.bill_date.isoformat(),
        "收入总额": _decimal_to_float(summary.income_total),
        "支出总额": _decimal_to_float(summary.expense_total),
        "净额": _decimal_to_float(summary.net_amount),
        "总笔数": summary.total_count,
        "收入笔数": summary.income_count,
        "支出笔数": summary.expense_count,
    }


def _error_to_row(error: ParseErrorRecord) -> dict:
    return {
        "source_file": error.source_file,
        "source_type": error.source_type,
        "line_no": error.line_no,
        "record_format": error.record_format,
        "ocr_text": error.ocr_text,
        "raw_text": error.raw_text,
        "reason": error.reason,
        "parse_status": error.parse_status,
    }


def _ocr_text_record_to_row(record: OCRTextRecord) -> dict:
    return {
        "source_file": record.source_file,
        "source_type": record.source_type,
        "ocr_engine": record.ocr_engine,
        "ocr_language": record.ocr_language,
        "layout_mode": record.layout_mode,
        "column_name": record.column_name,
        "strategy_name": record.strategy_name,
        "ocr_text": record.ocr_text,
    }


def _decimal_to_float(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01")))
