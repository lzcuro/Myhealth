"""config/ 와 data/catalog/ 의 언어 중립 설정을 읽는다."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# 저장소 루트(config/, data/catalog/가 있는 곳). Android 앱(Chaquopy)에서는 패키지가 저장소 밖에 풀리므로
# 앱이 config/와 data/catalog/를 복사한 위치를 BAYMAX_ROOT로 알려 준다 (docs/decisions/2026-11-29-s25-demo-app.md).
ROOT = Path(os.environ["BAYMAX_ROOT"]) if os.environ.get("BAYMAX_ROOT") else Path(__file__).resolve().parents[2]


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass(frozen=True)
class DietConfig:
    limits: dict[str, dict[str, Any]]
    references: dict[str, dict[str, Any]]
    reference_assessment: dict[str, Any]
    rules: dict[str, dict[str, Any]]
    score: dict[str, Any]
    catalog: dict[str, Any]
    contributors: dict[str, Any] = field(default_factory=dict)

    def limit(self, limit_id: str) -> dict[str, Any]:
        return self.limits[limit_id]

    def reference(self, reference_id: str) -> dict[str, Any]:
        return self.references[reference_id]


def load_diet_config(root: Path = ROOT) -> DietConfig:
    config_dir = root / "config"
    limits = _load_yaml(config_dir / "consumption_limits.yaml")["limits"]
    nutrition_reference = _load_yaml(config_dir / "nutrition_reference.yaml")
    insight_rules = _load_yaml(config_dir / "insight_rules.yaml")
    rules = insight_rules["rules"]
    with (root / "data" / "catalog" / "stimulant_products.json").open(encoding="utf-8") as f:
        catalog = json.load(f)
    return DietConfig(
        limits={x["id"]: x for x in limits},
        references={x["id"]: x for x in nutrition_reference["references"]},
        reference_assessment=nutrition_reference["assessment"],
        rules={x["id"]: x for x in rules},
        score=_load_yaml(config_dir / "diet_score.yaml"),
        catalog=catalog,
        contributors=insight_rules["contributors"],
    )


def load_weekly_trend_config(root: Path = ROOT) -> dict[str, Any]:
    """config/weekly_trend.yaml. 비교할 주의 최소 eligible day는 diet_score.yaml에서 읽는다."""
    cfg = _load_yaml(root / "config" / "weekly_trend.yaml")
    cfg["min_eligible_days_per_7"] = _load_yaml(root / "config" / "diet_score.yaml")["min_eligible_days_per_7"]
    return cfg


def load_model_card(model_id: str, root: Path = ROOT) -> dict[str, Any]:
    """config/models/<model_id>.yaml."""
    card = _load_yaml(root / "config" / "models" / f"{model_id}.yaml")
    if card.get("id") != model_id:
        raise ValueError(f"model card id mismatch: {card.get('id')} != {model_id}")
    return card


def load_hydration_config(root: Path = ROOT) -> dict[str, Any]:
    """config/hydration.yaml (수분 알림 규칙)."""
    return _load_yaml(root / "config" / "hydration.yaml")


def load_energy_config(root: Path = ROOT) -> dict[str, Any]:
    """config/energy.yaml (기초대사량, 소모량 출처, 지방·음식 환산)."""
    return _load_yaml(root / "config" / "energy.yaml")


def load_menu_config(root: Path = ROOT) -> dict[str, Any]:
    """config/menu_recommend.yaml (메뉴 추천: 끼니, 참조 여유, 검색어 규칙, 점수)."""
    return _load_yaml(root / "config" / "menu_recommend.yaml")
