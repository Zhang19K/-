from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Tuple

from financial_report_system.config_loader import RuleConfig
from financial_report_system.models import BillRecord, ParseErrorRecord
from financial_report_system.ocr_engine import OCRColumnResult
from financial_report_system.parser import parse_bill_block


STANDARD_KEYS = ("发票号码", "票据号码", "日期", "金额", "项目", "备注")
STANDARD_LABELS = ("发票号码", "日期", "金额", "项目", "备注")
KEY_ALIASES: Dict[str, Tuple[str, ...]] = {
    "发票号码": ("发票号码", "发票号", "票据号码", "票据号", "号码", "编号"),
    "日期": ("日期", "开票日期", "交易日期", "时间"),
    "金额": ("金额", "价税合计", "总额", "合计"),
    "项目": ("项目", "用途", "事项", "费用项目"),
    "备注": ("备注", "说明", "附注", "备注信息"),
}
INVOICE_PATTERN = re.compile(r"[A-Z]{2,}\d{6,}")
DATE_PATTERN = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")
AMOUNT_PATTERN = re.compile(r"(?<!\d)\d{2,}(?:\.\d{2})")
KEY_VALUE_PATTERN = re.compile(r"^(?P<key>[^:：]+)\s*[:：]\s*(?P<value>.*)$")
COLON_CHARS = ":：_- "
CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
ASCII_LABEL_PATTERN = re.compile(r"^[A-Za-z]{2,5}\s*[:：]\s*(?P<value>.+)$")


def parse_ocr_text(
    ocr_text: str,
    source_file: str,
    config: RuleConfig,
) -> Tuple[List[BillRecord], List[ParseErrorRecord]]:
    normalized_lines = normalize_ocr_lines(ocr_text)
    segments = split_ocr_segments(normalized_lines)
    if not segments:
        return [], [
            ParseErrorRecord(
                source_file=source_file,
                line_no=1,
                raw_text="",
                reason="OCR 未识别出有效文本",
                record_format="image_block",
                source_type="image",
                ocr_text=ocr_text,
            )
        ]

    records: List[BillRecord] = []
    errors: List[ParseErrorRecord] = []

    for start_line, segment_lines in segments:
        record, error = parse_image_segment(
            segment_lines=segment_lines,
            source_file=source_file,
            start_line=start_line,
            config=config,
            ocr_text=ocr_text,
        )
        if record:
            records.append(record)
        if error:
            errors.append(error)

    return records, errors


def parse_ocr_columns(
    columns: Sequence[OCRColumnResult],
    source_file: str,
    config: RuleConfig,
) -> Tuple[List[BillRecord], List[ParseErrorRecord]]:
    records: List[BillRecord] = []
    errors: List[ParseErrorRecord] = []

    for column in columns:
        column_records, column_errors = parse_ocr_text(
            ocr_text=column.text,
            source_file=source_file,
            config=config,
        )
        records.extend(column_records)
        errors.extend(column_errors)

    return records, errors


def parse_image_segment(
    segment_lines: Sequence[str],
    source_file: str,
    start_line: int,
    config: RuleConfig,
    ocr_text: str,
) -> Tuple[Optional[BillRecord], Optional[ParseErrorRecord]]:
    prepared_lines = apply_field_order_fallback(segment_lines)
    record, error = parse_bill_block(
        block_lines=prepared_lines,
        source_file=source_file,
        start_line=start_line,
        config=config,
    )

    if error:
        error.record_format = "image_block"
        error.source_type = "image"
        error.ocr_text = ocr_text
        error.reason = error.reason.replace("票据块", "图片 OCR 单段")
        return None, error

    if record is None:
        return None, None

    record.record_format = "image_block"
    record.source_type = "image"
    record.ocr_text = ocr_text
    record.description = record.project or record.remark or record.invoice_number or record.title or "未提取摘要"
    return record, None


def normalize_ocr_lines(ocr_text: str) -> List[str]:
    normalized_lines: List[str] = []
    pending_keys: List[str] = []

    for raw_line in ocr_text.splitlines():
        line = raw_line.strip()
        if not line:
            normalized_lines.append("")
            continue

        line = re.sub(r"\s{2,}", " ", line)
        normalized_line = normalize_ocr_line(line)
        field_name = detect_field_name(normalized_line)
        standalone_key = detect_standalone_key(normalized_line)

        if standalone_key:
            pending_keys.append(standalone_key)
            continue

        if field_name and pending_keys and field_name == pending_keys[0]:
            pending_keys.pop(0)
            normalized_lines.append(normalized_line)
            continue

        if pending_keys:
            fallback_value = extract_unlabeled_value(normalized_line)
            if fallback_value:
                next_key = pending_keys.pop(0)
                normalized_lines.append(format_key_value(next_key, fallback_value))
                continue

        normalized_lines.append(normalized_line)

    return normalized_lines


def normalize_ocr_line(line: str) -> str:
    exact_match = KEY_VALUE_PATTERN.match(line)
    if exact_match:
        canonical_key = canonicalize_key(exact_match.group("key"))
        if canonical_key:
            return format_key_value(canonical_key, exact_match.group("value"))
        ascii_label_match = ASCII_LABEL_PATTERN.match(line)
        if ascii_label_match and CJK_PATTERN.search(ascii_label_match.group("value")):
            return clean_ocr_value(ascii_label_match.group("value"))

    for key in STANDARD_KEYS:
        if line.startswith(key):
            return format_key_value(key, line[len(key) :])

    invoice_match = INVOICE_PATTERN.search(line)
    if invoice_match:
        return format_key_value("发票号码", invoice_match.group(0))

    date_match = DATE_PATTERN.search(line)
    if date_match:
        return format_key_value("日期", date_match.group(0))

    amount_match = AMOUNT_PATTERN.search(line)
    if amount_match and not DATE_PATTERN.fullmatch(amount_match.group(0)):
        return format_key_value("金额", amount_match.group(0))

    return line


def split_ocr_segments(lines: Sequence[str]) -> List[Tuple[int, List[str]]]:
    segments: List[Tuple[int, List[str]]] = []
    current_lines: List[str] = []
    current_fields: set[str] = set()
    segment_start = 1

    for index, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            if current_lines:
                current_lines.append("")
            continue

        field_name = detect_field_name(line)
        should_split = False
        if field_name == "发票号码" and current_lines and current_fields:
            should_split = True
        elif field_name == "日期" and "日期" in current_fields and ("金额" in current_fields or "发票号码" in current_fields):
            should_split = True

        if should_split:
            retained_lines, carryover_lines = split_segment_tail(current_lines)
            segments.append((segment_start, trim_trailing_blank_lines(retained_lines)))
            current_lines = list(carryover_lines)
            current_fields = set()
            for carryover_line in current_lines:
                carryover_field = detect_field_name(carryover_line.strip())
                if carryover_field:
                    current_fields.add(carryover_field)
            segment_start = index - len(current_lines)

        if not current_lines:
            segment_start = index
        current_lines.append(line)
        if field_name:
            current_fields.add(field_name)

    if current_lines:
        segments.append((segment_start, trim_trailing_blank_lines(current_lines)))

    return [
        segment
        for segment in segments
        if any(item.strip() for item in segment[1]) and segment_has_structured_content(segment[1])
    ]


def apply_field_order_fallback(lines: Sequence[str]) -> List[str]:
    title = ""
    labeled_lines: Dict[str, str] = {}
    free_text_lines: List[str] = []
    structured_started = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        field_name = detect_field_name(stripped)
        if field_name:
            structured_started = True
            value = stripped.split("：", 1)[1].strip() if "：" in stripped else ""
            if value and field_name not in labeled_lines:
                labeled_lines[field_name] = value
            continue

        if not structured_started:
            cleaned_prefix = clean_ocr_value(stripped)
            if cleaned_prefix:
                title = f"{title} {cleaned_prefix}".strip() if title else cleaned_prefix
            continue

        if looks_like_title_line(stripped):
            cleaned_title = clean_ocr_value(stripped)
            title = f"{title} {cleaned_title}".strip() if title else cleaned_title
        else:
            cleaned = clean_ocr_value(stripped)
            if cleaned:
                free_text_lines.append(cleaned)

    result_lines: List[str] = []
    if title:
        result_lines.append(title)

    for key in STANDARD_LABELS[:3]:
        if key in labeled_lines:
            result_lines.append(f"{key}：{clean_ocr_value(labeled_lines[key])}")

    if "项目" not in labeled_lines and free_text_lines:
        labeled_lines["项目"] = free_text_lines.pop(0)
    if "备注" not in labeled_lines and free_text_lines:
        labeled_lines["备注"] = free_text_lines.pop(0)

    if "项目" in labeled_lines:
        result_lines.append(f"项目：{clean_ocr_value(labeled_lines['项目'])}")
    if "备注" in labeled_lines:
        result_lines.append(f"备注：{clean_ocr_value(labeled_lines['备注'])}")

    for leftover in free_text_lines:
        result_lines.append(leftover)

    return result_lines


def canonicalize_key(raw_key: str) -> Optional[str]:
    candidate = simplify_key(raw_key)
    if not candidate:
        return None

    best_key = None
    best_score = 0.0
    for canonical_key, aliases in KEY_ALIASES.items():
        for alias in aliases:
            alias_candidate = simplify_key(alias)
            if candidate == alias_candidate or candidate.startswith(alias_candidate) or alias_candidate.startswith(candidate):
                return canonical_key
            score = SequenceMatcher(None, candidate, alias_candidate).ratio()
            if score > best_score:
                best_score = score
                best_key = canonical_key

    return best_key if best_score >= 0.68 else None


def detect_field_name(line: str) -> Optional[str]:
    if "：" in line:
        return canonicalize_key(line.split("：", 1)[0])
    match = KEY_VALUE_PATTERN.match(line)
    if match:
        return canonicalize_key(match.group("key"))
    return None


def detect_standalone_key(line: str) -> Optional[str]:
    candidate = canonicalize_key(line)
    if candidate and "：" not in line and not KEY_VALUE_PATTERN.match(line):
        return candidate
    return None


def simplify_key(text: str) -> str:
    return re.sub(r"[\s:：_\-]", "", text).strip()


def format_key_value(key: str, value: str) -> str:
    normalized_value = clean_ocr_value(value)
    return f"{key}：{normalized_value}" if normalized_value else key


def trim_trailing_blank_lines(lines: Sequence[str]) -> List[str]:
    trimmed = list(lines)
    while trimmed and not trimmed[-1].strip():
        trimmed.pop()
    return trimmed


def split_segment_tail(lines: Sequence[str]) -> Tuple[List[str], List[str]]:
    retained = list(lines)
    carryover: List[str] = []

    while retained:
        candidate = retained[-1].strip()
        if not candidate or looks_like_title_line(candidate):
            carryover.insert(0, retained.pop())
            continue
        break

    return retained, carryover


def segment_has_structured_content(lines: Sequence[str]) -> bool:
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if detect_field_name(stripped):
            return True
        if INVOICE_PATTERN.search(stripped) or DATE_PATTERN.search(stripped) or AMOUNT_PATTERN.search(stripped):
            return True
    return False


def extract_unlabeled_value(line: str) -> str:
    cleaned = clean_ocr_value(line)
    if not cleaned:
        return ""
    if detect_field_name(cleaned):
        return ""
    if looks_like_title_line(cleaned):
        return ""
    return cleaned


def looks_like_title_line(line: str) -> bool:
    cleaned = clean_ocr_value(line)
    if not cleaned:
        return False
    if detect_field_name(cleaned):
        return False
    compact = cleaned.replace(" ", "")
    return compact.endswith("发票")


def clean_ocr_value(value: str) -> str:
    cleaned = value.strip().lstrip(COLON_CHARS)
    cleaned = re.sub(r"^[A-Za-z]{2,5}\s*[:：]\s*", "", cleaned)
    cleaned = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", cleaned)
    cleaned = re.sub(r"(?<=[\u4e00-\u9fff])\s*([+])\s*(?=[\u4e00-\u9fff])", r"\1", cleaned)
    cleaned = re.sub(r"\s*([、，。,.;；:：|])\s*", r"\1", cleaned)
    cleaned = re.sub(r"(?<=\d)\s+(?=人\b)", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.rstrip("：。.,，;；|、_-/")
    cleaned = cleaned.replace("签守笔", "签字笔")
    cleaned = cleaned.replace("联餐", "聚餐")
    cleaned = cleaned.replace("工", "1") if re.fullmatch(r"[A-Z]{2,}\d+工", cleaned) else cleaned
    cleaned = cleaned.replace("]TFP", "JTFP")
    return cleaned.strip()
