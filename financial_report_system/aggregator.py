from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Dict, List

from financial_report_system.models import BillRecord, DailySummary


def build_daily_summary(records: List[BillRecord]) -> List[DailySummary]:
    summary_map: Dict[str, Dict[str, Decimal | int]] = defaultdict(
        lambda: {
            "income_total": Decimal("0"),
            "expense_total": Decimal("0"),
            "net_amount": Decimal("0"),
            "total_count": 0,
            "income_count": 0,
            "expense_count": 0,
        }
    )

    date_lookup = {}
    for record in records:
        key = record.bill_date.isoformat()
        date_lookup[key] = record.bill_date
        entry = summary_map[key]
        entry["total_count"] += 1
        entry["net_amount"] += record.amount
        if record.direction == "收入":
            entry["income_total"] += abs(record.amount)
            entry["income_count"] += 1
        else:
            entry["expense_total"] += abs(record.amount)
            entry["expense_count"] += 1

    summaries: List[DailySummary] = []
    for key in sorted(summary_map.keys()):
        item = summary_map[key]
        summaries.append(
            DailySummary(
                bill_date=date_lookup[key],
                income_total=item["income_total"],
                expense_total=item["expense_total"],
                net_amount=item["net_amount"],
                total_count=int(item["total_count"]),
                income_count=int(item["income_count"]),
                expense_count=int(item["expense_count"]),
            )
        )
    return summaries
