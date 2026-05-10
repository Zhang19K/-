from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class CategoryRule:
    name: str
    direction: str
    keywords: List[str]


@dataclass
class RuleConfig:
    direction_keywords: Dict[str, List[str]]
    categories: List[CategoryRule]
    date_patterns: List[str]
    amount_patterns: List[str]


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "default_rules.json"


def load_config(config_path: Optional[Path] = None) -> RuleConfig:
    target_path = config_path or DEFAULT_CONFIG_PATH
    with target_path.open("r", encoding="utf-8") as handle:
        raw_config = json.load(handle)

    categories = [
        CategoryRule(
            name=category_name,
            direction=category_body["direction"],
            keywords=category_body["keywords"],
        )
        for category_name, category_body in raw_config["categories"].items()
    ]

    return RuleConfig(
        direction_keywords=raw_config["direction_keywords"],
        categories=categories,
        date_patterns=raw_config["date_patterns"],
        amount_patterns=raw_config["amount_patterns"],
    )
