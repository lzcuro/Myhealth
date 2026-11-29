"""validate_evidence: 지어낸 수치를 찾아 지운다 (docs/decisions/2026-11-23-grounding-numbers-only.md).

하는 일은 세 가지뿐이다.
1. 출력 문장에서 숫자와 단위를 뽑는다.
2. Analysis JSON evidence 가운데 같은 영양소·단위의 값과 비교한다.
3. 일치하는 값이 없으면 지어낸 수치로 보고 그 문장을 지운다.

문장의 뜻(판정 방향, 식품·날짜·끼니의 짝, 의료 표현, 미확인 카페인 단정, 수면 언급, 어조)은 보지 않는다. LLM judge가 본다.
evidence_refs도 고치지 않는다. 모델이 쓴 그대로 둔다.

검사하는 숫자 (단위가 붙은 숫자만):
- mg, g, kcal, %, 점: 언제나.
- 일: 영양소를 말한 절에서만 ("나트륨이 기준을 넘은 날은 3일"). "7일 중 5일은 기록이 부족"은 영양 수치가 아니다.
- 그 밖의 숫자("3끼", "2잔", "355ml", 단위 없는 숫자)와 날짜는 검사하지 않는다. 날짜와 이름 속 숫자는 먼저 가린다.
  날짜는 띄어 쓴 형태("2026 년 10 월 21 일")와 같은 달 날짜 목록("10월 21일, 22일과 24일")까지 날짜로 본다.

같은 영양소·단위:
- 숫자의 영양소는 같은 절에서 숫자 앞의 영양소 단어다. 없으면 앞 절, 같은 절의 숫자 뒤, 문장, 필드(관찰 제목+본문) 순으로 찾는다.
  영양소를 찾지 못하면 같은 단위의 evidence 전체와 비교한다.
- evidence의 영양소는 ref 이름에서 읽는다 (ev-avg-sodium_mg → sodium). 지방과 포화지방은 서로 다른 영양소다.
- kcal과 점은 단위만 맞으면 된다 (열량·점수는 영양소 단어와 함께 말해도 그 영양소의 값이 아니다).
- "N일 중"의 N은 기간·판정 일수라 영양소 없는 일수 evidence(ev-days-in-period 등)도 근거로 본다.
- 값은 그대로, 소수 첫째 자리 반올림, 정수 반올림까지 같은 값으로 본다 (3760.2 → 3760.2, 3760).
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

# 날짜 뒤에 이어지는 같은 달의 날: 목록("…, 22일과 24일"), 범위("…부터 27일까지", "… ~ 27일", "…에서 26일까지").
# 뒤에 동안·간·중·연속·째·이상·모두가 오면 날이 아니라 일수다("10월 9일, 4일 동안").
_MORE = r"(?P<more>(?:\s*(?:[,，·~∼～–]|와|과|및|부터|에서)\s*\d{1,2}\s*일(?:\s*까지)?(?!\s*(?:동안|간|중|연속|째|이상|모두)))*)"
_ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})" + _MORE)
# "10월 21일", "2026 년 10 월 21 일"(토크나이저가 띄어 쓴 형태), "10-23일"
_KO_DATE = re.compile(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*(?:월\s*|-)(\d{1,2})\s*일" + _MORE)
_MORE_DAY = re.compile(r"(\d{1,2})\s*일")
# 날짜가 이미 나온 문장에서 끼니·조사와 함께 쓴 날("…과 26 일 저녁", "24 일에는")
_BARE_DAY = re.compile(r"(?<![\d.])(\d{1,2})\s*일(?=\s*(?:아침|점심|저녁|간식|식사|에는))")
_SLASH_DATE = re.compile(r"(?<![\d.])(\d{1,2})/(\d{1,2})(?![\d/])")
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# 한글에 붙은 숫자("나트륨2300mg")도 잡도록 앞 글자는 숫자·영문·구두점만 막는다. "15~30%"의 15는 뒤 단위를 쓴다.
_VALUE = re.compile(rf"(?<![\d.,A-Za-z])(?P<num>{_NUMBER})(?:\s*[~∼～–-]\s*(?P<num2>{_NUMBER}))?")
_UNIT = re.compile(r"\s*(?:(?P<mg>mg|밀리그램)|(?P<kcal>kcal|킬로칼로리|칼로리)|(?P<g>g(?![a-zA-Z])|그램)|(?P<pct>%|퍼센트)"
                   r"|(?P<points>점(?![심검차]))|(?P<days>(?:일|days?)(?!\s*(?:기준|권장|평균|섭취|상한|한도|최대|최소))))")
_EVIDENCE_UNITS = {"mg": "mg", "g": "g", "kcal": "kcal", "%": "pct", "points": "points", "days": "days"}
_UNIT_ONLY = ("kcal", "points")  # 영양소와 상관없이 단위만 맞으면 되는 단위
_SENTENCE = re.compile(r"(?<=[.!?。])\s+|(?<=[가-힣][.!?])(?=[A-Za-z가-힣])")  # "…었습니다.odium"처럼 붙은 문장도 가른다
_CLAUSE = re.compile(r"[,，](?!\d)|(?<!\d)[,，]|하며|이며|으며|었고|았고|였고|했고|지만|으나|면서|그리고")  # "3,000"은 가르지 않는다
_BRAND = re.compile(r"\s*\([^()]*\)\s*$")
# 영양소 단어. 식품명 안의 단어("단백질 쉐이크")는 식품명을 가린 뒤 찾는다.
_NUTRIENT_WORDS = {
    "sodium": re.compile(r"나트륨|염분"), "caffeine": re.compile(r"카페인"), "taurine": re.compile(r"타우린"),
    "saturated_fat": re.compile(r"(?<!불)포화\s*지방"), "fat": re.compile(r"지방"),  # fat은 포화·불포화·트랜스지방을 지운 뒤 찾는다
    "protein": re.compile(r"단백질"), "carbohydrate": re.compile(r"탄수화물"),
    "sugar": re.compile(r"당류|설탕|(?<![가-힣])당(?=분|이|을|은|의|과|도|\s)"), "fiber": re.compile(r"식이\s*섬유|섬유질"),
    "potassium": re.compile(r"칼륨"),
}
_OTHER_FATS = re.compile(r"(?:불\s*)?포화\s*지방|트랜스\s*지방")
_JUDGED = re.compile(r"초과|넘|미달|미치|낮|높|많|적")  # 영양소 없는 절의 일수가 앞 절의 판정을 잇는가
_POSSESSIVE = re.compile(r"\s*의\s*")  # "10.3g의 식이섬유": 숫자 뒤 "의"는 뒤의 영양소에 붙는다
_REF_NUTRIENT = re.compile(r"saturated_fat|carbohydrate|protein|sugar|fiber|potassium|sodium|caffeine|taurine|fat")


@dataclass
class GroundingReport:
    status: str = "passed"  # passed | modified | rejected
    removed: list[dict[str, Any]] = field(default_factory=list)  # {"where", "text", "reason": "unsupported_values:..."}
    modified: list[dict[str, Any]] = field(default_factory=list)  # 이전 형식과 맞추려고 둔다. 지금은 비어 있다
    numbers_checked: int = 0  # 검사한 수치 토큰 수 (Grounding 전 초안 기준)
    numbers_unsupported: int = 0  # 그 가운데 근거가 없는 토큰 수


def food_name(title: str) -> str:
    """원본 식품명에서 끝의 "(브랜드)"를 뗀 이름."""
    return _BRAND.sub("", title).strip() or title


def extract_dates(text: str, year: int, period: tuple[str, str] | None = None) -> tuple[list[str], str]:
    """(문장의 날짜 목록, 날짜를 공백으로 바꾼 문장). 잘못된 날짜는 "invalid"로 낸다.
    period(시작, 끝)를 주면 달이 없는 문장의 "24 일 점심"도 기간 안의 그 날로 본다(달은 앞 문장에 있었던 경우)."""
    found: list[str] = []

    def to_iso(y: int, m: int, d: int) -> str:
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return "invalid"

    def iso(m: re.Match[str]) -> str:
        y, mo = int(m.group(1)), int(m.group(2))
        found.append(to_iso(y, mo, int(m.group(3))))
        found.extend(to_iso(y, mo, int(d)) for d in _MORE_DAY.findall(m.group("more")))
        return " "

    def ko(m: re.Match[str]) -> str:
        y = int(m.group(1)) if m.group(1) else year
        found.append(to_iso(y, int(m.group(2)), int(m.group(3))))
        found.extend(to_iso(y, int(m.group(2)), int(d)) for d in _MORE_DAY.findall(m.group("more")))
        return " "

    def slash(m: re.Match[str]) -> str:
        found.append(to_iso(year, int(m.group(1)), int(m.group(2))))
        return " "

    text = _ISO_DATE.sub(iso, text)
    text = _KO_DATE.sub(ko, text)
    text = _SLASH_DATE.sub(slash, text)
    known = [d for d in found if d != "invalid"]

    days = _period_days(period) if period else []

    def bare(m: re.Match[str]) -> str:
        day = int(m.group(1))
        if known:  # 같은 문장의 달
            iso_day = to_iso(int(known[-1][:4]), int(known[-1][5:7]), day)
            if not days or iso_day in days:  # 기간 밖이면 날짜가 아니라 일수다 ("7일 중 4일에는")
                found.append(iso_day)
                return " "
            return m.group(0)
        in_period = [d for d in days if int(d[8:]) == day]
        if len(in_period) == 1:
            found.append(in_period[0])
            return " "
        return m.group(0)

    text = _BARE_DAY.sub(bare, text)
    return found, text


def _period_days(period: tuple[str, str]) -> list[str]:
    start, end = date.fromisoformat(period[0]), date.fromisoformat(period[1])
    return [date.fromordinal(o).isoformat() for o in range(start.toordinal(), end.toordinal() + 1)]


def _flatten(value: Any) -> list[Any]:
    return [x for v in value for x in _flatten(v)] if isinstance(value, list) else [value]


def _ref_nutrient(ref: str) -> str | None:
    m = _REF_NUTRIENT.search(ref)
    return m.group(0) if m else None


def _same_value(value: float, allowed: set[float]) -> bool:
    return any(value in (a, round(a, 1), float(round(a))) for a in allowed)


class _Evidence:
    """evidence 값을 단위별로 모은 것과, 숫자 검사 전에 가릴 식품명."""

    def __init__(self, analysis: dict[str, Any]):
        self.year = int(analysis["period"]["end_date"][:4])
        self.period = (analysis["period"]["start_date"], analysis["period"]["end_date"])
        # 단위 → [(영양소 또는 None, 값 집합)]
        self.values: dict[str, list[tuple[str | None, set[float]]]] = {}
        for item in analysis.get("evidence", []):
            unit = _EVIDENCE_UNITS.get(item["unit"].split("/")[0])
            numbers = {float(v) for v in _flatten(item["value"]) if isinstance(v, (int, float)) and not isinstance(v, bool)}
            if unit and numbers:
                self.values.setdefault(unit, []).append((_ref_nutrient(item["ref"]), numbers))
        # 식품·제품 이름. 이름 속 숫자("닭가슴살 100g", "몬스터 355ml")는 영양 수치가 아니고, 이름 속 영양소 단어는 영양소가 아니다.
        titles = {r["title"] for r in analysis.get("food_log", []) if r.get("title")}
        titles |= {e["food"] for e in analysis.get("evidence", []) if e.get("food")}
        titles |= {i["title"] for i in analysis.get("stimulants", {}).get("items", []) if i.get("title")}
        names = sorted({n for t in titles for n in (t, food_name(t)) if n.strip()}, key=lambda n: -len(n))
        self.name_patterns = [re.compile(r"\s*".join(map(re.escape, re.sub(r"\s+", "", n)))) for n in names]
        # 식품명에 든 수치("삼겹살 구이 200g")는 analysis에 있는 값이다. 이름을 줄여 써도("삼겹살 200g") 그 수치는 근거가 있다.
        self.title_values: set[tuple[float, str]] = set()
        for t in titles:
            for m in _VALUE.finditer(t):
                u = _UNIT.match(t, m.end())
                if u and u.lastgroup != "days":
                    self.title_values.add((float(m.group("num").replace(",", "")), u.lastgroup))

    def mask_names(self, text: str) -> str:
        for pattern in self.name_patterns:
            text = pattern.sub(" ", text)
        return text

    def nutrients_in(self, masked: str) -> list[str]:
        return [n for n, _ in self.nutrient_spans(masked)]

    def nutrient_spans(self, masked: str) -> list[tuple[str, tuple[int, int]]]:
        """(영양소, 단어 위치) 목록. 지방은 포화·불포화·트랜스지방을 뺀 자리에서 찾는다."""
        out = []
        for n, rx in _NUTRIENT_WORDS.items():
            text = _OTHER_FATS.sub(lambda m: " " * len(m.group(0)), masked) if n == "fat" else masked
            out += [(n, m.span()) for m in rx.finditer(text)]
        return sorted(out, key=lambda x: x[1])

    def supported(self, value: float, unit: str, nutrients: list[str], denominator: bool) -> bool:
        if (value, unit) in self.title_values:
            return True
        for nutrient, numbers in self.values.get(unit, []):
            if not _same_value(value, numbers):
                continue
            if not nutrients or unit in _UNIT_ONLY or nutrient in nutrients or (denominator and nutrient is None):
                return True
        return False


def _bind(clause: str, start: int, end: int, ev: _Evidence) -> list[str]:
    """숫자(clause[start:end], 단위 포함)에 붙는 영양소. 숫자 뒤 "의 + 영양소"("10.3g의 식이섬유")가 먼저이고,
    아니면 같은 절에서 숫자 앞에 나온 영양소 전부와 숫자 바로 뒤에 붙은 영양소다. 나란히 쓴 문장("지방과 포화지방을 30% 이하,
    10% 이하로", "각각 41.6%와 13.5%")은 앞의 영양소 중 하나와 맞으면 된다. 없으면 빈 목록."""
    spans = ev.nutrient_spans(clause)
    poss = _POSSESSIVE.match(clause, end)
    if poss:
        after = [n for n, (s, _) in spans if s == poss.end()]
        if after:
            return after
    out = [n for n, (s, e) in spans if e <= start or 0 <= s - end <= 1]
    return list(dict.fromkeys(out))


def _tokens(sentence: str, ev: _Evidence, field_nutrients: list[str]) -> list[tuple[str, str, list[str], bool]]:
    """검사할 (숫자, 단위, 영양소, 기간 일수 자리인가). 날짜와 이름을 가린 문장에서 뽑는다.

    숫자의 영양소: 숫자 바로 뒤 "의 + 영양소" → 같은 절에서 숫자 앞의 영양소들 → 앞 절의 영양소 → 같은 절의 영양소 → 문장 → 필드.
    일수는 같은 절의 영양소에 묶고, 앞 절·문장·필드의 영양소는 그 절이 판정(초과·미달 등)을 말할 때만 잇는다
    ("기록 누락이 있는 3일"은 영양 수치가 아니다).
    """
    masked = extract_dates(ev.mask_names(sentence), ev.year, ev.period)[1]
    sentence_nutrients = ev.nutrients_in(masked) or field_nutrients
    # "단백질, 섬유질, 칼륨이 각각 참조 기준(65g/day, 25g/day, 3500mg/day)": 쉼표로 나뉜 절마다 앞 절의 영양소에 묶으면
    # 65g이 칼륨에 붙는다. "각각"이 있는 문장의 영양 수치는 문장 안의 영양소 중 하나와 맞으면 된다.
    respectively = "각각" in masked
    out: list[tuple[str, str, list[str], bool]] = []
    carried: list[str] = []
    for clause in _CLAUSE.split(masked):
        own = ev.nutrients_in(clause)
        for m in _VALUE.finditer(clause):
            unit_m = _UNIT.match(clause, m.end())
            if not unit_m:
                continue
            unit = unit_m.lastgroup
            near = _bind(clause, m.start(), unit_m.end(), ev)
            if unit == "days":
                nutrients = near or own or ((carried or sentence_nutrients) if _JUDGED.search(clause) else [])
                if not nutrients:
                    continue
            elif respectively:
                nutrients = list(dict.fromkeys(near + sentence_nutrients))
            else:
                nutrients = near or carried or own or sentence_nutrients
            # "7일 중", "7일간", "7일 동안"의 7은 기간·판정 일수일 수 있다
            denominator = unit == "days" and bool(re.match(r"\s*(?:중|간|동안)", clause[unit_m.end():]))
            out += [(n, unit, nutrients, denominator) for n in (m.group("num"), m.group("num2")) if n]
        carried = own or carried
    return out


def _check_text(text: str, ev: _Evidence, field_nutrients: list[str]) -> tuple[list[tuple[str, list[str]]], int]:
    """([(문장, 근거 없는 숫자들)], 검사한 숫자 수)."""
    out, checked = [], 0
    for sentence in _SENTENCE.split((text or "").strip()):
        if not sentence:
            continue
        tokens = _tokens(sentence, ev, field_nutrients)
        checked += len(tokens)
        bad = [t for t, unit, nutrients, den in tokens if not ev.supported(float(t.replace(",", "")), unit, nutrients, den)]
        out.append((sentence, bad))
    return out, checked


def _fields(draft: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(위치, 문장, 영양소를 찾을 필드 문맥). 관찰은 제목과 본문을 한 문맥으로 본다."""
    out = [("period_label", draft.get("period_label", ""), ""), ("summary", draft.get("summary", ""), "")]
    for i, o in enumerate(draft.get("observations", [])):
        ctx = f"{o.get('title', '')} {o.get('claim', '')}"
        out += [(f"observations.{i}.title", o.get("title", ""), ctx), (f"observations.{i}.claim", o.get("claim", ""), ctx)]
    out += [(f"recommendations.{i}.action", r.get("action", ""), "") for i, r in enumerate(draft.get("recommendations", []))]
    return out


def _run(draft: dict[str, Any], ev: _Evidence) -> dict[str, tuple[str, list[dict[str, Any]], int, int]]:
    """위치 → (남은 문장, 지운 문장 기록, 검사한 수, 근거 없는 수)."""
    results = {}
    for where, text, ctx in _fields(draft):
        field_nutrients = ev.nutrients_in(extract_dates(ev.mask_names(ctx), ev.year)[1]) if ctx else []
        sentences, checked = _check_text(text, ev, field_nutrients)
        kept = [s for s, bad in sentences if not bad]
        removed = [{"where": where, "text": s, "reason": "unsupported_values:" + ",".join(bad)} for s, bad in sentences if bad]
        results[where] = (" ".join(kept), removed, checked, sum(len(bad) for _, bad in sentences))
    return results


def validate_evidence(draft: dict[str, Any], analysis: dict[str, Any]) -> tuple[dict[str, Any], GroundingReport]:
    """근거 없는 수치가 있는 문장을 지운 draft와 보고서. 입력 draft는 바꾸지 않는다."""
    ev = _Evidence(analysis)
    report = GroundingReport()
    results = _run(draft, ev)
    for _, removed, checked, bad in results.values():
        report.removed += removed
        report.numbers_checked += checked
        report.numbers_unsupported += bad

    out = copy.deepcopy(draft)
    out["period_label"] = results["period_label"][0]
    out["summary"] = results["summary"][0]
    out["observations"] = [{**o, "title": results[f"observations.{i}.title"][0], "claim": results[f"observations.{i}.claim"][0]}
                           for i, o in enumerate(draft.get("observations", [])) if results[f"observations.{i}.claim"][0]]
    out["recommendations"] = [{**r, "action": results[f"recommendations.{i}.action"][0]}
                              for i, r in enumerate(draft.get("recommendations", [])) if results[f"recommendations.{i}.action"][0]]
    # 출력 조립: 한계는 엔진이 만든 문장을 쓰고(2026-11-04-rule-based-limitations), 없는 차트 id는 뺀다. 문장 검사는 아니다.
    out["limitations"] = [x["text"] for x in analysis.get("limitations", [])]
    charts = analysis.get("charts", {})
    out["chart_refs"] = [c for c in draft.get("chart_refs", []) if c in charts]

    if not out["summary"] and not out["observations"]:
        report.status = "rejected"
    elif report.removed:
        report.status = "modified"
    return out, report


def count_unsupported_numbers(draft: dict[str, Any], analysis: dict[str, Any]) -> int:
    """Eval-B 지표용. draft 전체에서 근거 없는 수치 토큰 수. validate_evidence가 문장을 지우는 기준과 같다."""
    return sum(bad for *_, bad in _run(draft, _Evidence(analysis)).values())


def number_stats(draft: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """환각 지표. {"checked": 검사한 수치 수, "unsupported": 근거 없는 수, "rate": unsupported/checked 또는 None}."""
    results = _run(draft, _Evidence(analysis))
    checked = sum(c for _, _, c, _ in results.values())
    bad = sum(b for *_, b in results.values())
    return {"checked": checked, "unsupported": bad, "rate": round(bad / checked, 4) if checked else None}
