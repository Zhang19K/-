from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Sequence, Tuple

from financial_report_system.classifier import classify_text
from financial_report_system.config_loader import RuleConfig
from financial_report_system.models import BillRecord, ParseErrorRecord


SEPARATOR_CLEANUP_PATTERN = re.compile(r"[\s,，;；|]+")
KEY_VALUE_PATTERN = re.compile(r"^(?P<key>[^:：]+)\s*[:：]\s*(?P<value>.*)$")
BLOCK_KEY_ALIASES = {
    "发票号码": "invoice_number",
    "票据号码": "invoice_number",
    "日期": "bill_date",
    "金额": "amount",
    "项目": "project",
    "备注": "remark",
}


def detect_file_format(lines: Sequence[str]) -> str:
    blocks = split_blocks(lines)
    block_candidates = 0

    for _, block_lines in blocks:
        keys = _collect_block_keys(block_lines)
        title = _extract_block_title(block_lines)
        if ("bill_date" in keys and "amount" in keys) or len(keys) >= 2 or title.endswith("发票"):
            block_candidates += 1

    if block_candidates > 0 and len(blocks) > 0:
        return "block"
    return "line"


def split_blocks(lines: Sequence[str]) -> List[Tuple[int, List[str]]]:
    blocks: List[Tuple[int, List[str]]] = []
    current_lines: List[str] = []
    start_line = 1

    for index, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped:
            if current_lines:
                blocks.append((start_line, current_lines))
                current_lines = []
            start_line = index + 1
            continue

        if not current_lines:
            start_line = index
        current_lines.append(line.rstrip("\r\n"))

    if current_lines:
        blocks.append((start_line, current_lines))

    return blocks


def parse_bill_blocks(
    lines: Sequence[str],
    source_file: str,
    config: RuleConfig,
) -> Tuple[List[BillRecord], List[ParseErrorRecord]]:
    records: List[BillRecord] = []
    errors: List[ParseErrorRecord] = []

    for start_line, block_lines in split_blocks(lines):
        record, error = parse_bill_block(
            block_lines=block_lines,
            source_file=source_file,
            start_line=start_line,
            config=config,
        )
        if record:
            records.append(record)
        if error:
            errors.append(error)

    return records, errors


def parse_bill_block(
    block_lines: Sequence[str],
    source_file: str,
    start_line: int,
    config: RuleConfig,
) -> Tuple[Optional[BillRecord], Optional[ParseErrorRecord]]:
    raw_text = "\n".join(block_lines)
    title = ""
    values: dict[str, str] = {}

    for line in block_lines:
        match = KEY_VALUE_PATTERN.match(line.strip())
        if match:
            alias = BLOCK_KEY_ALIASES.get(match.group("key").strip())
            if alias:
                values[alias] = match.group("value").strip()
            continue

        if not title:
            title = line.strip()

    missing_required_fields = [
        field_name for field_name in ("bill_date", "amount") if not values.get(field_name)
    ]
    if missing_required_fields:
        missing_labels = "、".join(_field_label(name) for name in missing_required_fields)
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=start_line,
            raw_text=raw_text,
            reason=f"票据块缺少关键字段: {missing_labels}",
            record_format="block",
        )

    parsed_date, _ = _parse_date(values["bill_date"], config)
    if parsed_date is None:
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=start_line,
            raw_text=raw_text,
            reason=f"票据块日期格式非法: {values['bill_date']}",
            record_format="block",
        )

    parsed_amount, _ = _parse_amount(values["amount"], config)
    if parsed_amount is None:
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=start_line,
            raw_text=raw_text,
            reason=f"票据块金额格式非法: {values['amount']}",
            record_format="block",
        )

    title = _normalize_block_title(title)
    project = values.get("project", "")
    remark = values.get("remark", "")
    invoice_number = _normalize_invoice_number(values.get("invoice_number", ""), title)
    description = project or title or remark or "未提取摘要"
    classify_target = " ".join(part for part in (title, project, remark) if part)
    category, _ = classify_text(classify_target or description, config)
    missing_fields = [
        field_name
        for field_name in ("title", "invoice_number", "project", "remark")
        if not _field_value(field_name, title, invoice_number, project, remark)
    ]

    record = BillRecord(
        source_file=source_file,
        line_no=start_line,
        bill_date=parsed_date,
        amount=-abs(parsed_amount),
        direction="支出",
        category=category,
        description=description,
        raw_text=raw_text,
        record_format="block",
        title=title,
        invoice_number=invoice_number,
        project=project,
        remark=remark,
        missing_fields=missing_fields,
    )
    return record, None


def parse_bill_line(
    line: str,
    source_file: str,
    line_no: int,
    config: RuleConfig,
) -> Tuple[Optional[BillRecord], Optional[ParseErrorRecord]]:
    raw_text = line.rstrip("\r\n")
    stripped = raw_text.strip()

    if not stripped:
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=line_no,
            raw_text=raw_text,
            reason="空行，未发现可解析内容",
            record_format="line",
        )

    parsed_date, date_match = _parse_date(stripped, config)
    if parsed_date is None or date_match is None:
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=line_no,
            raw_text=raw_text,
            reason="未识别到账单日期",
            record_format="line",
        )

    text_without_date = _remove_match(stripped, date_match)

    parsed_amount, amount_match = _parse_amount(text_without_date, config)
    if parsed_amount is None or amount_match is None:
        return None, ParseErrorRecord(
            source_file=source_file,
            line_no=line_no,
            raw_text=raw_text,
            reason="未识别到账单金额",
            record_format="line",
        )

    description = _clean_description(_remove_match(text_without_date, amount_match))
    classification_source = description or stripped
    category, category_direction = classify_text(classification_source, config)
    direction = _infer_line_direction(
        text=stripped,
        amount=parsed_amount,
        category_direction=category_direction,
        config=config,
    )

    normalized_amount = abs(parsed_amount) if direction == "收入" else -abs(parsed_amount)
    if not description:
        description = "未提取摘要"

    return (
        BillRecord(
            source_file=source_file,
            line_no=line_no,
            bill_date=parsed_date,
            amount=normalized_amount,
            direction=direction,
            category=category,
            description=description,
            raw_text=raw_text,
            record_format="line",
        ),
        None,
    )


def _collect_block_keys(block_lines: Sequence[str]) -> set[str]:
    keys: set[str] = set()
    for line in block_lines:
        match = KEY_VALUE_PATTERN.match(line.strip())
        if not match:
            continue
        alias = BLOCK_KEY_ALIASES.get(match.group("key").strip())
        if alias:
            keys.add(alias)
    return keys


def _extract_block_title(block_lines: Sequence[str]) -> str:
    for line in block_lines:
        stripped = line.strip()
        if stripped and not KEY_VALUE_PATTERN.match(stripped):
            return stripped
    return ""


def _parse_date(text: str, config: RuleConfig) -> Tuple[Optional[date], Optional[re.Match[str]]]:
    for pattern in config.date_patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        try:
            return (
                date(
                    int(match.group("year")),
                    int(match.group("month")),
                    int(match.group("day")),
                ),
                match,
            )
        except ValueError:
            continue
    return None, None


def _parse_amount(text: str, config: RuleConfig) -> Tuple[Optional[Decimal], Optional[re.Match[str]]]:
    matches: list[re.Match[str]] = []
    for pattern in config.amount_patterns:
        matches.extend(re.finditer(pattern, text))

    if not matches:
        return None, None

    selected = matches[-1]
    amount_text = selected.group("amount")
    normalized = amount_text.replace("￥", "").replace("¥", "").replace(",", "").replace(" ", "")

    try:
        return Decimal(normalized), selected
    except InvalidOperation:
        return None, None


def _remove_match(text: str, match: re.Match[str]) -> str:
    return f"{text[:match.start()]} {text[match.end():]}"


def _clean_description(text: str) -> str:
    text = re.sub(r"[:：\-_/]+", " ", text)
    text = SEPARATOR_CLEANUP_PATTERN.sub(" ", text)
    return text.strip()


def _infer_line_direction(
    text: str,
    amount: Decimal,
    category_direction: Optional[str],
    config: RuleConfig,
) -> str:
    lowered = text.lower()
    income_keywords = [keyword.lower() for keyword in config.direction_keywords["income"]]
    expense_keywords = [keyword.lower() for keyword in config.direction_keywords["expense"]]

    if any(keyword in lowered for keyword in income_keywords):
        return "收入"
    if any(keyword in lowered for keyword in expense_keywords):
        return "支出"
    if amount < 0:
        return "支出"
    if category_direction in {"收入", "支出"}:
        return category_direction
    return "支出"


def _field_label(field_name: str) -> str:
    labels = {
        "title": "标题",
        "invoice_number": "发票号码",
        "bill_date": "日期",
        "amount": "金额",
        "project": "项目",
        "remark": "备注",
    }
    return labels[field_name]


def _field_value(
    field_name: str,
    title: str,
    invoice_number: str,
    project: str,
    remark: str,
) -> str:
    values = {
        "title": title,
        "invoice_number": invoice_number,
        "project": project,
        "remark": remark,
    }
    return values[field_name]


def _normalize_block_title(title: str) -> str:
    normalized = re.sub(r"\s+", "", title).strip("-.。、，, ")
    if normalized == "费发票":
        return "差旅费发票"
    return normalized


def _normalize_invoice_number(invoice_number: str, title: str) -> str:
    normalized = invoice_number.strip().replace("]TFP", "JTFP")
    if "交通发票" in title:
        if normalized.startswith("ITFP"):
            return "JTFP" + normalized[4:]
        if normalized.startswith("TFP"):
            return "JTFP" + normalized[3:]
    return normalized
