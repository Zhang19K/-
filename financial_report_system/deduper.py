from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Dict, List

from financial_report_system.models import BillRecord


def mark_duplicate_candidates(records: List[BillRecord]) -> List[BillRecord]:
    groups: Dict[str, List[BillRecord]] = defaultdict(list)
    for record in records:
        fingerprint = build_fingerprint(record.bill_date.isoformat(), record.amount, record.description)
        record.duplicate_fingerprint = fingerprint
        groups[fingerprint].append(record)

    duplicates: List[BillRecord] = []
    for group in groups.values():
        if len(group) < 2:
            continue
        for record in group:
            record.is_duplicate_suspected = True
            duplicates.append(record)
    return duplicates


def build_fingerprint(bill_date: str, amount: Decimal, description: str) -> str:
    normalized_description = " ".join(description.lower().split())
    normalized_amount = f"{amount:.2f}"
    return f"{bill_date}|{normalized_amount}|{normalized_description}"
