import glob
import json
import re
from pathlib import Path

import pytest
import yaml

from baymax.agent.coaching import build_coaching_context
from baymax.agent.glossary import _context_refs, glossary_for, load_glossary, ref_entry, render_glossary
from baymax.config import ROOT
from baymax.skills.diet import weekly_diet_analysis
from tests.conftest import ADULT, TODAY, full_day, rec, week_args

# 고정 표에서 뺀 ref. 해당하는 입력에만 있고, 설명을 늘 붙이면 없는 문제를 한계로 옮겨 쓴다. 뜻은 프롬프트의 notes와 규칙 5가 다룬다.
UNLISTED = {"ev-caffeine-unknown-days", "ev-caffeine-unknown-days-count", "ev-missing-macro-records", "ev-stimulant-unknown-items", "ev-unmatched-foods"}
FIXTURES = sorted(glob.glob(str(ROOT / "eval" / "eval_b" / "*" / "*" / "analysis.json")))


@pytest.fixture
def analysis(cfg):
    from datetime import date, timedelta
    days = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]
    recs = [r for d in days[1:] for r in full_day(d, na=1000)]
    recs.append(rec(days[1], "afternoon_snack", "몬스터 에너지(몬스터)", na=0))
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def test_every_engine_ref_has_definition(analysis):
    refs = [e["ref"] for e in analysis["evidence"]]
    for path in FIXTURES:
        refs += [e["ref"] for e in json.loads(Path(path).read_text(encoding="utf-8"))["evidence"]]
    assert [r for r in refs if ref_entry(r) is None] == []


def test_patterns_do_not_overlap():
    g = load_glossary()
    samples = {"ev-share-ref-fat-max": "ev-share-ref-<nutrient>-max", "ev-share-fat": "ev-share-<nutrient>",
               "ev-meal-energy-share-lunch": "ev-meal-energy-share-<meal>", "ev-meal-energy-lunch": "ev-meal-energy-<meal>",
               "ev-sodium-days-above-count": "ev-sodium-days-above-count",
               "ev-caffeine-2026-10-09-over_by": "ev-caffeine-<date>-over_by"}
    assert {r: ref_entry(r, g)["pattern"] for r in samples} == samples


def test_rules_and_statuses_have_definitions():
    g = load_glossary()
    rules = yaml.safe_load((ROOT / "config" / "insight_rules.yaml").read_text(encoding="utf-8"))["rules"]
    active = [r["id"] for r in rules if r.get("when")]
    assert [r for r in active if r not in g["insights"] and r != "NUTRIENT_BELOW_TARGET"] == []
    assert set(g["caffeine_decision_status"]) >= {"over_limit", "partially_assessable", "below_limit",
                                                    "no_stimulant_items", "no_limit_configured"}


def test_glossary_only_for_context_items(analysis):
    ctx = build_coaching_context(analysis)
    sel = glossary_for(ctx)
    assert set(sel["insights"]) == {i["rule_id"] for i in ctx["insights"]}
    assert "ev-taurine-<date>-known_subtotal" not in {e["pattern"] for e in sel["refs"]}  # 컨텍스트에 없는 ref
    text = render_glossary(ctx)
    assert "`ev-avg-<nutrient>`" in text and "주의:" in text


def test_unknown_product_wording_only_with_unknown_items():
    def text(path):
        ctx = build_coaching_context(json.loads(Path(path).read_text(encoding="utf-8")))
        return render_glossary(ctx)
    fx = ROOT / "eval" / "eval_b" / "fixtures"
    assert "확인하지 못한" not in text(fx / "s02_caffeine_repeat_over" / "analysis.json")  # 확인된 음료만 초과
    assert "확인하지 못한" not in text(fx / "ratio_high_protein" / "analysis.json")  # 카페인 음료 없음
    assert "is_lower_bound가 true인 날" in text(fx / "caf_over_with_unknown" / "analysis.json")


def test_prompt_ref_table_covers_context_refs(analysis):
    prompt = (ROOT / "src" / "baymax" / "agent" / "prompts" / "diet_coaching_v1.md").read_text(encoding="utf-8")
    section = prompt.split("## ref 뜻")[1].split("## 규칙")[0]
    assert "확인하지 못한" not in section  # 고정 설명에 미확인 제품을 넣으면 없는 제품을 한계로 옮겨 쓴다
    rows = [re.compile(re.escape(p).replace(r"\*", ".*").replace("<날짜>", r"\d{4}-\d{2}-\d{2}"))
            for p in re.findall(r"`(ev-[^`]+)`", section)]
    contexts = [build_coaching_context(analysis)]
    contexts += [build_coaching_context(json.loads(Path(p).read_text(encoding="utf-8"))) for p in FIXTURES]
    refs = {r for c in contexts for r in _context_refs(c, [])} - UNLISTED
    assert sorted(r for r in refs if not any(rx.fullmatch(r) for rx in rows)) == []
