from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import List


@dataclass
class BillRecord:
    source_file: str
    line_no: int
    bill_date: date
    amount: Decimal
    direction: str
    category: str
    description: str
    raw_text: str
    parse_status: str = "success"
    is_duplicate_suspected: bool = False
    duplicate_fingerprint: str = ""
    record_format: str = "line"
    source_type: str = "text"
    title: str = ""
    invoice_number: str = ""
    project: str = ""
    remark: str = ""
    missing_fields: List[str] = field(default_factory=list)
    ocr_text: str = ""


@dataclass
class ParseErrorRecord:
    source_file: str
    line_no: int
    raw_text: str
    reason: str
    parse_status: str = "failed"
    record_format: str = "line"
    source_type: str = "text"
    ocr_text: str = ""


@dataclass
class DailySummary:
    bill_date: date
    income_total: Decimal
    expense_total: Decimal
    net_amount: Decimal
    total_count: int
    income_count: int
    expense_count: int


@dataclass
class OCRTextRecord:
    source_file: str
    ocr_text: str
    ocr_engine: str
    ocr_language: str
    source_type: str = "image"
    layout_mode: str = "single_column"
    column_name: str = "full_image"
    strategy_name: str = ""


@dataclass
class PipelineResult:
    output_dir: Path
    scanned_files: int
    success_records: int
    failed_records: int
    duplicate_records: int
