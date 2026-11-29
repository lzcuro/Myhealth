"""Evidence 용어집 (config/evidence_glossary.yaml).

코칭 컨텍스트에 실제로 나온 ref·rule_id·상태값의 정의만 골라 LLM judge 입력에 붙인다. 코칭 모델 입력에는 넣지 않는다.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from baymax.config import ROOT

GLOSSARY_PATH = ROOT / "config" / "evidence_glossary.yaml"
_SLOTS = {"<date>": r"\d{4}-\d{2}-\d{2}", "<n>": r"\d+", "<nutrient>": r"[a-z_]+", "<meal>": r"[a-z_]+",
          "<component>": r"[a-z_]+"}


def _regex(pattern: str) -> re.Pattern[str]:
    parts = re.split(r"(<[a-z]+>)", pattern)
    return re.compile("".join(_SLOTS[p] if p in _SLOTS else re.escape(p) for p in parts) + r"\Z")


@lru_cache(maxsize=4)
def load_glossary(path: Path = GLOSSARY_PATH) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["_ref_regex"] = [(e, _regex(e["pattern"])) for e in data["refs"]]
    return data


def ref_entry(ref: str, glossary: dict[str, Any] | None = None) -> dict[str, Any] | None:
    g = glossary or load_glossary()
    return next((e for e, rx in g["_ref_regex"] if rx.match(ref)), None)


def _context_refs(node: Any, out: list[str]) -> list[str]:
    if isinstance(node, dict):
        if isinstance(node.get("evidence"), dict):
            out += [r for r in node["evidence"] if r not in out]
        for v in node.values():
            _context_refs(v, out)
    elif isinstance(node, list):
        for v in node:
            _context_refs(v, out)
    return out


def has_unknown_caffeine(context: dict[str, Any]) -> bool:
    """카페인 함량을 확인하지 못한 제품이 있는 입력인가. when_unknown 설명은 이때만 붙인다."""
    return context.get("caffeine", {}).get("decision_status") == "partially_assessable" or \
        any(i["rule_id"] == "CAFFEINE_DATA_INCOMPLETE" for i in context.get("insights", []))


def _text(entry: str | dict[str, Any], key: str, unknown: bool) -> str:
    if isinstance(entry, str):
        return entry.strip()
    parts = [entry[key].strip()] + ([entry["when_unknown"].strip()] if unknown and entry.get("when_unknown") else [])
    return " ".join(parts)


def glossary_for(context: dict[str, Any], glossary: dict[str, Any] | None = None) -> dict[str, Any]:
    """컨텍스트에 나온 항목의 정의. 컨텍스트 순서를 지키고, 같은 pattern은 한 번만 넣는다.
    when_unknown 설명은 미확인 카페인 제품이 있는 입력에만 붙인다."""
    g = glossary or load_glossary()
    unknown = has_unknown_caffeine(context)
    refs: dict[str, dict[str, Any]] = {}
    for ref in _context_refs(context, []):
        e = ref_entry(ref, g)
        if e is None:
            raise KeyError(f"용어집에 없는 ref: {ref}")
        refs.setdefault(e["pattern"], {"pattern": e["pattern"], "meaning": _text(e, "meaning", unknown),
                                       **({"not": e["not"]} if e.get("not") else {})})
    rule_ids = list(dict.fromkeys(i["rule_id"] for i in context.get("insights", [])))
    score = context.get("diet_score", {})
    caf = context.get("caffeine", {}).get("decision_status")
    reasons = list(dict.fromkeys(score.get("not_assessed", {}).values()))
    return {
        "refs": list(refs.values()),
        "insights": {r: _text(g["insights"][r], "text", unknown) for r in rule_ids},
        "diet_score_status": {score["status"]: g["diet_score_status"][score["status"]]} if score.get("status") else {},
        "caffeine_decision_status": {caf: g["caffeine_decision_status"][caf]} if caf else {},
        "not_assessed_reasons": {r: g["not_assessed_reasons"][r] for r in reasons},
        "placeholders": g["placeholders"],
    }


def render_glossary(context: dict[str, Any], glossary: dict[str, Any] | None = None) -> str:
    """judge 입력에 붙이는 용어 설명 (마크다운 목록)."""
    sel = glossary_for(context, glossary)
    lines = ["evidence ref:"]
    for e in sel["refs"]:
        line = f"- `{e['pattern']}`: {e['meaning']}"
        if e.get("not"):
            line += f" (주의: {e['not']})"
        lines.append(line)
    if sel["insights"]:
        lines += ["", "insight rule_id:"] + [f"- `{k}`: {v}" for k, v in sel["insights"].items()]
    status = {**sel["diet_score_status"], **sel["caffeine_decision_status"], **sel["not_assessed_reasons"]}
    if status:
        lines += ["", "상태값:"] + [f"- `{k}`: {v.strip()}" for k, v in status.items()]
    slots = [k for k in ("nutrient", "meal", "component") if any(f"<{k}>" in e["pattern"] for e in sel["refs"])]
    if slots:
        lines += ["", "자리표시자:"] + [f"- `<{k}>`: {sel['placeholders'][k].strip()}" for k in slots]
    return "\n".join(lines)
