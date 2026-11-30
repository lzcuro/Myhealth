"""실패한 초안을 실패 정보와 함께 다시 생성한다 (docs/decisions/2026-11-30-coaching-retry-with-feedback.md).

다시 만드는 경우(파싱 실패, Grounding으로 요약·관찰이 빔)와 만들지 않는 경우(문장 일부만 지움)를 고정하고,
피드백이 입력을 바꾸는지(greedy라 입력이 같으면 출력도 같다) 확인한다. 앱 다리(baymax_bridge.finish)도 함께 본다.
"""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from baymax.agent import retry
from baymax.agent.parse import ParseError, parse_coaching_draft
from baymax.grounding import validate_evidence
from baymax.skills.diet import weekly_diet_analysis
from tests.conftest import ADULT, TODAY, full_day, week_args

DAYS = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]
BRIDGE_DIR = Path(__file__).resolve().parents[2] / "android/baymax-demo/app/src/main/python"

# S25 GPU가 낸 깨진 출력의 앞부분(trend_032). JSON 키가 깨져 계약 키를 찾지 못한다
GPU_BROKEN = '```json\n{\n  "period_label": "202026-10-21-21 20026-10-2-7",\n  "summary": "점수 92점",\n' \
             '  "recommendations": [{"priority": 1", "action": "달걀"}]\n}\n```'


@pytest.fixture
def analysis(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=1000)]  # 하루 3000 mg
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def draft(**kw):
    base = {"period_label": "최근 7일", "summary": "", "observations": [], "recommendations": [], "chart_refs": []}
    return {**base, **kw}


def obs(claim):
    return {"title": "나트륨", "claim": claim, "evidence_refs": []}


# ---------- 다시 만들지 정하기 ----------

def test_parse_failure_retries():
    with pytest.raises(ParseError) as e:
        parse_coaching_draft(GPU_BROKEN)
    assert retry.retry_reason(str(e.value)) == retry.PARSE_FAILED


def test_summary_emptied_by_grounding_retries(analysis):
    d = draft(summary="나트륨 하루 평균이 9999mg이었습니다.", observations=[obs("나트륨이 기준을 넘은 날이 많았습니다.")])
    grounded, report = validate_evidence(d, analysis)
    assert grounded["summary"] == "" and report.removed
    assert retry.retry_reason(None, d, grounded) == retry.GROUNDING_EMPTIED


def test_all_observations_removed_retries(analysis):
    d = draft(summary="나트륨을 살펴봤습니다.", observations=[obs("나트륨 하루 평균이 9999mg이었습니다.")])
    grounded, _ = validate_evidence(d, analysis)
    assert grounded["summary"] and not grounded["observations"]
    assert retry.retry_reason(None, d, grounded) == retry.GROUNDING_EMPTIED


def test_partial_removal_does_not_retry(analysis):
    """요약과 관찰이 남으면 지운 결과를 그대로 보여 준다."""
    d = draft(summary="나트륨을 살펴봤습니다. 하루 평균이 9999mg이었습니다.",
              observations=[obs("나트륨이 기준을 넘은 날이 많았습니다."), obs("나트륨 9999mg을 기록했습니다.")])
    grounded, report = validate_evidence(d, analysis)
    assert report.status == "modified" and grounded["summary"] and grounded["observations"]
    assert retry.retry_reason(None, d, grounded) is None


def test_no_observations_in_draft_is_not_a_failure(analysis):
    """insight·trend가 없어 관찰이 원래 []인 초안은 관찰이 '비었다'고 보지 않는다."""
    d = draft(summary="이번 주 기록을 잘 남겼습니다.")
    grounded, _ = validate_evidence(d, analysis)
    assert retry.retry_reason(None, d, grounded) is None


# ---------- 피드백 ----------

def test_grounding_feedback_lists_removed_sentences_and_values(analysis):
    d = draft(summary="나트륨 하루 평균이 9999mg이었습니다.")
    _, report = validate_evidence(d, analysis)
    fb = retry.feedback(retry.GROUNDING_EMPTIED, removed=report.removed)
    assert "[요약] 나트륨 하루 평균이 9999mg이었습니다." in fb
    assert "근거 없는 값: 9999" in fb


def test_feedback_is_bounded():
    removed = [{"where": f"observations.{i}.claim", "text": "가" * 500, "reason": "unsupported_values:1"} for i in range(10)]
    fb = retry.feedback(retry.GROUNDING_EMPTIED, removed=removed)
    assert fb.count("- [관찰") == retry.MAX_LISTED
    assert "그 밖에 4문장" in fb
    assert "가" * (retry.MAX_SENTENCE_CHARS + 1) not in fb


def test_parse_feedback_names_contract_keys():
    fb = retry.feedback(retry.PARSE_FAILED, parse_error="missing keys: ['summary']")
    assert "missing keys" in fb
    for k in ("period_label", "summary", "observations", "recommendations", "chart_refs"):
        assert k in fb


def test_retry_user_changes_input():
    user = '{"records": {}}'
    out = retry.retry_user(user, "## 다시 쓰기\n\n...")
    assert out.startswith(user) and out != user and out.endswith("...")


# ---------- 앱 다리 ----------

@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.syspath_prepend(str(BRIDGE_DIR))
    sys.modules.pop("baymax_bridge", None)
    import baymax_bridge

    return baymax_bridge


@pytest.fixture
def work_dir(tmp_path, analysis):
    (tmp_path / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, default=str), encoding="utf-8")
    return str(tmp_path)


def test_bridge_offers_retry_once_on_parse_failure(bridge, work_dir):
    first = json.loads(bridge.finish(work_dir, GPU_BROKEN))
    assert not first["ok"] and first["retry"]["reason"] == retry.PARSE_FAILED and first["fallback"]["lines"]
    second = json.loads(bridge.finish(work_dir, GPU_BROKEN, 2))
    assert not second["ok"] and "retry" not in second  # 한 번만 다시 만든다


def test_bridge_no_retry_without_output(bridge, work_dir):
    """LLM 단계가 실패해 출력이 없으면 다시 만들 입력이 없다 (앱은 엔진 판정을 보여 준다)."""
    assert "retry" not in json.loads(bridge.finish(work_dir, ""))


def test_bridge_offers_retry_when_summary_emptied(bridge, work_dir):
    text = json.dumps(draft(summary="나트륨 하루 평균이 9999mg이었습니다."), ensure_ascii=False)
    f = json.loads(bridge.finish(work_dir, text))
    assert f["ok"] and f["retry"]["reason"] == retry.GROUNDING_EMPTIED and "9999" in f["retry"]["feedback"]
    assert bridge.retry_user("U", f["retry"]["feedback"]).startswith("U\n\n## 다시 쓰기")


def test_bridge_good_draft_has_no_retry(bridge, work_dir):
    f = json.loads(bridge.finish(work_dir, json.dumps(draft(summary="이번 주 기록을 잘 남겼습니다."), ensure_ascii=False)))
    assert f["ok"] and "retry" not in f
