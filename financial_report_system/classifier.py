from __future__ import annotations

import re
from typing import Optional, Tuple

from financial_report_system.config_loader import RuleConfig


def classify_text(text: str, config: RuleConfig) -> Tuple[str, Optional[str]]:
    lowered = _normalize_for_matching(text.lower())
    for rule in config.categories:
        if any(_normalize_for_matching(keyword.lower()) in lowered for keyword in rule.keywords):
            return rule.name, rule.direction
    return "未分类", None


def _normalize_for_matching(text: str) -> str:
    return re.sub(r"\s+", "", text)
