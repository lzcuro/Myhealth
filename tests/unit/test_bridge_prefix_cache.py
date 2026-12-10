"""앱이 미리 처리해 두는 시스템 프롬프트가 실제 코칭 입력과 같아야 접두 캐시가 먹는다
(docs/decisions/2026-12-08-llm-prefix-cache.md).

- baymax_bridge.coaching_system()은 prepare()가 넘기는 "system"과 바이트 단위로 같다.
- 재생성 입력(retry_user)은 원래 입력으로 시작한다. 그래야 엔진이 앞부분을 다시 처리하지 않는다.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from baymax.agent.coaching import build_messages
from baymax.skills.diet import weekly_diet_analysis
from tests.conftest import ADULT, TODAY, full_day, week_args

BRIDGE_DIR = Path(__file__).resolve().parents[2] / "android/baymax-demo/app/src/main/python"
DAYS = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]


@pytest.fixture
def bridge():
    sys.path.insert(0, str(BRIDGE_DIR))
    try:
        import baymax_bridge

        yield baymax_bridge
    finally:
        sys.path.remove(str(BRIDGE_DIR))


@pytest.fixture
def analysis(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=1000)]
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def test_coaching_system_matches_prepare_system(bridge, analysis):
    messages = build_messages(analysis, bridge.PROMPT_VERSION)
    assert bridge.coaching_system() == messages[0]["content"]


def test_retry_input_starts_with_original_input(bridge, analysis):
    user = build_messages(analysis, bridge.PROMPT_VERSION)[1]["content"]
    retried = bridge.retry_user(user, "요약 문장이 근거 검사에서 지워졌습니다.")
    assert retried.startswith(user.rstrip())
    assert len(retried) > len(user.rstrip())
