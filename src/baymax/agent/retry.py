"""실패한 코칭 초안을 실패 정보와 함께 한 번 다시 생성한다 (docs/decisions/2026-11-30-coaching-retry-with-feedback.md).

생성은 greedy라 같은 입력이면 같은 출력이 나온다. 그래서 그대로 다시 돌리지 않고, 무엇이 왜 실패했는지를
코칭 입력(user) 끝에 붙여 입력을 바꾼다. 다시 만든 초안도 파싱과 Grounding을 똑같이 거친다.

다시 생성하는 경우 (사용자에게 코칭이 거의 남지 않는 경우만):
- parse_failed: 출력을 JSON 초안으로 읽지 못했다.
- grounding_emptied: Grounding이 문장을 지워 summary가 비었거나 관찰이 하나도 남지 않았다.
문장 몇 개만 지워지고 summary와 관찰이 남으면(modified) 다시 생성하지 않는다. 지운 결과를 그대로 보여 준다.
"""

from __future__ import annotations

from typing import Any

MAX_RETRIES = 1  # 기기 생성 한 번이 수십 초라 한 번만 다시 만든다
MAX_LISTED = 6  # 피드백에 적는 지운 문장 수 상한 (입력 토큰을 늘리지 않으려고)
MAX_SENTENCE_CHARS = 160

PARSE_FAILED = "parse_failed"
GROUNDING_EMPTIED = "grounding_emptied"

_WHERE = {"period_label": "기간", "summary": "요약"}


def retry_reason(parse_error: str | None, draft: dict[str, Any] | None = None,
                 grounded: dict[str, Any] | None = None) -> str | None:
    """다시 생성할 이유. 다시 만들 필요가 없으면 None."""
    if parse_error is not None:
        return PARSE_FAILED
    if grounded is None:
        return None
    summary_gone = not (grounded.get("summary") or "").strip()
    observations_gone = bool((draft or {}).get("observations")) and not grounded.get("observations")
    if summary_gone or observations_gone:
        return GROUNDING_EMPTIED
    return None


def _where_label(where: str) -> str:
    if where in _WHERE:
        return _WHERE[where]
    kind, _, rest = where.partition(".")
    idx = rest.split(".")[0]
    name = {"observations": "관찰", "recommendations": "추천"}.get(kind, kind)
    return f"{name} {int(idx) + 1}" if idx.isdigit() else name


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_SENTENCE_CHARS else text[:MAX_SENTENCE_CHARS] + "…"


def feedback(reason: str, *, parse_error: str | None = None, removed: list[dict[str, Any]] | None = None) -> str:
    """코칭 입력(user) 끝에 붙일 다시 쓰기 지시. 시스템 프롬프트의 규칙은 되풀이하지 않고 실패한 점만 적는다."""
    if reason == PARSE_FAILED:
        return (
            "## 다시 쓰기\n\n"
            f"바로 전 출력은 코칭 JSON으로 읽지 못했다 ({_clip(parse_error or '알 수 없는 오류')}). "
            "같은 입력으로 다시 쓴다. 출력은 JSON 객체 하나다. "
            "키 period_label, summary, observations, recommendations, chart_refs를 모두 쓴다. "
            "문자열 안의 숫자·날짜·ref는 입력에 있는 그대로 한 번씩만 쓴다."
        )
    if reason == GROUNDING_EMPTIED:
        lines = []
        for r in (removed or [])[:MAX_LISTED]:
            values = str(r.get("reason", "")).removeprefix("unsupported_values:")
            lines.append(f"- [{_where_label(str(r.get('where', '')))}] {_clip(str(r.get('text', '')))} (근거 없는 값: {values})")
        more = len(removed or []) - MAX_LISTED
        if more > 0:
            lines.append(f"- 그 밖에 {more}문장")
        return (
            "## 다시 쓰기\n\n"
            "바로 전 출력에서 아래 문장은 evidence에 없는 수치를 써서 지웠다. 그래서 요약이나 관찰이 비었다.\n"
            + "\n".join(lines) + "\n\n"
            "같은 입력으로 다시 쓴다. 위 값은 쓰지 않는다. 수치는 evidence에 있는 값을 그대로만 쓰고, "
            "evidence에서 찾지 못한 수치는 숫자 없이 판정(meaning)만 문장으로 쓴다."
        )
    raise ValueError(f"unknown retry reason: {reason}")


def retry_user(user: str, feedback_text: str) -> str:
    return f"{user.rstrip()}\n\n{feedback_text}"
