"""에이전트 보고서(REPORT_JSON)의 판정·수치 정합성 검증.

    validate_report(report, tool_calls) -> {"passed": bool, "mismatches": [...]}

report 는 REPORT_JSON(dict), tool_calls 는 run_agent 요약의 tool_calls(각 항목의 tool, args, result 를 씀)다.
규칙은 고정된 명세다(넓히거나 좁히지 않는다).
  1) judgement 가 get_judgement 결과의 판정 값(wafer_decision)과 같은지.
  2) used_values 의 각 {value, tool} 이 같은 도구의 실제 결과 JSON 안 숫자와 일치하는지.
     대조 대상: 중첩 포함 모든 숫자 값 + 문자열 값 안에 적힌 숫자(웨이퍼 ID, equipment_번호, DOC-0x, 날짜,
     H1~H4, 16진수 해시(rule_fingerprint 등)는 먼저 가림).
     에이전트가 넘긴 값이 다시 실린 필드는 대조 대상에서 뺀다: 최상위 reason(--reason), query·k·query_bigrams,
     matched_bigrams(어느 깊이든), 인자를 되돌려 주는 wafer_id·equipment·n_requested.
     (n 은 아래 '도구에 넘긴 n' 허용 규칙으로만 따로 처리한다.)
  3) report_text 의 숫자:
     - 식별자를 먼저 가림: H1~H4, [DOC-0x]·DOC-0x, equipment_숫자, 웨이퍼 ID(S숫자, V숫자), 날짜(YYYY-MM-DD 등).
     - '위치 N'(N 은 1~17)은 위치 번호로 허용. '위치' 없이 나온 1~17 은 위치 번호로 보지 않는다.
     - 허용 상수: 17, 95, 에이전트가 도구에 넘긴 n 값. (판정 규칙 상수 3, 4 는 허용 상수가 아니다.
       get_judgement 의 rules 등 도구 결과에서 used_values 로 가져와야 통과한다.)
     - 나머지는 used_values 중 하나와 일치해야 한다. 정수는 정확히, 실수는 보고서에 쓴 자릿수로 도구 값을
       반올림해 비교, % 가 붙은 값은 도구 값 x100 을 같은 방식으로 비교.
재작성 루프와 폴백 처리는 여기서 하지 않는다(폴백 문구 상수만 둔다).
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

FALLBACK_MESSAGE = "수치 정합성 검증 실패로 자동 보고서를 중단하고 담당자 검토로 전환"

ALLOWED_CONSTANTS = (17, 95)             # 점 개수, 신뢰수준. 판정 규칙 상수(3, 4)는 get_judgement 의 rules 로 대조
POSITION_RANGE = (1, 17)

# 날짜: YYYY-MM-DD, YYYY/MM/DD, YYYY.MM.DD (뒤에 붙은 시각·시간대까지 날짜의 일부로 가림)
_DATE = re.compile(r"(?<!\d)\d{4}([-./])\d{1,2}\1\d{1,2}"
                   r"(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?(?!\d)")
_DOC = re.compile(r"\[?DOC-0\d(?!\d)\]?")
_EQUIPMENT = re.compile(r"equipment_\d+")
_WAFER = re.compile(r"(?<![A-Za-z0-9_])[SV]\d+")
_CHECKPOINT = re.compile(r"(?<![A-Za-z0-9_])H[1-4](?![0-9])")
# 16진수 해시(예: rule_fingerprint '5367eb1e5370'): 8자 이상, a-f 글자와 숫자를 함께 가진 토큰
_HEX = re.compile(r"(?<![0-9A-Za-z])(?=[0-9a-fA-F]*[a-fA-F])(?=[0-9a-fA-F]*[0-9])[0-9a-fA-F]{8,}(?![0-9A-Za-z])")

# 규칙 2(도구 결과의 문자열)와 규칙 3(report_text)이 가리는 식별자. 도구 결과 쪽은 H1~H4 와 16진수 해시도 가린다
# (대조 대상을 줄이는 방향). report_text 쪽은 명세 목록 그대로다.
TOOL_STRING_IDS = (_DATE, _HEX, _CHECKPOINT, _WAFER, _EQUIPMENT, _DOC)
REPORT_TEXT_IDS = (_DATE, _CHECKPOINT, _DOC, _EQUIPMENT, _WAFER)

# 에이전트가 넘긴 값이 도구 결과에 다시 실린 필드. 대조 대상에서 뺀다(도구가 계산한 값이 아니므로).
ECHO_FIELDS_COMMON = ("reason",)                       # 최상위 reason = --reason (중첩된 사유 문장은 도구 값이라 남김)
ECHO_FIELDS_BY_TOOL = {                                # 인자를 그대로 되돌려 주는 최상위 필드
    "get_judgement": ("wafer_id",),
    "get_neighbor_trend": ("wafer_id", "n_requested"),  # n 은 '도구에 넘긴 n' 허용 규칙으로 따로 처리
    "get_equipment_profile": ("equipment",),
    "get_position_pattern": ("wafer_id",),
    "search_process_docs": ("query", "k", "query_bigrams"),
}
ECHO_FIELDS_ANY_DEPTH = ("query_bigrams", "matched_bigrams")   # 검색어에서 만든 값

_NUMBER = re.compile(r"(?<![0-9.])(?P<sign>-?)(?P<num>\d+(?:\.\d+)?)(?P<pct>%?)")
_POSITION = re.compile(r"위치\s*(?P<n>\d+)(?![0-9.])")


# ---------------------------------------------------------------------------
# 숫자 추출
# ---------------------------------------------------------------------------
def mask(text: str, patterns) -> str:
    """식별자를 같은 길이의 공백으로 가린다(원문 위치가 그대로 유지됨)."""
    for pat in patterns:
        text = pat.sub(lambda m: " " * len(m.group(0)), text)
    return text


def number_tokens(masked: str) -> list[dict]:
    """가린 문자열에서 숫자를 찾는다. 각 항목: start, end, text, value(Decimal), pct, is_float."""
    out = []
    for m in _NUMBER.finditer(masked):
        sign = m.group("sign")
        start = m.start()
        if sign and start > 0 and masked[start - 1].isalnum():
            sign, start = "", m.start("num")          # 'A-3' 의 '-' 는 부호가 아님
        num = m.group("num")
        out.append({"start": start, "end": m.end(), "text": masked[start:m.end()],
                    "value": Decimal(sign + num), "pct": bool(m.group("pct")), "is_float": "." in num})
    return out


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _dec(v) -> Decimal:
    if isinstance(v, Decimal):
        return v
    return Decimal(repr(float(v))) if isinstance(v, float) else Decimal(int(v))


def strip_echo_fields(result, tool: str | None):
    """도구 결과에서 에이전트가 넘긴 값이 다시 실린 최상위 필드를 뺀 사본(어느 깊이든 빼는 필드는 tool_numbers 가 처리)."""
    if not isinstance(result, dict):
        return result
    skip = set(ECHO_FIELDS_COMMON) | set(ECHO_FIELDS_BY_TOOL.get(tool, ()))
    return {k: v for k, v in result.items() if k not in skip}


def tool_result_numbers(result, tool: str | None) -> list[Decimal]:
    """도구 결과 하나의 대조 대상 숫자. 에이전트가 넘긴 값이 다시 실린 필드를 빼고 모은다."""
    return tool_numbers(strip_echo_fields(result, tool))


def tool_numbers(obj) -> list[Decimal]:
    """JSON 의 모든 숫자: 중첩 숫자 값 + 문자열 값 안의 숫자(식별자는 가림). 딕셔너리 키는 값이 아니라 빼고,
    검색어에서 만든 필드(ECHO_FIELDS_ANY_DEPTH)는 어느 깊이에 있든 뺀다."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ECHO_FIELDS_ANY_DEPTH:
                out.extend(tool_numbers(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(tool_numbers(v))
    elif _is_number(obj):
        out.append(_dec(obj))
    elif isinstance(obj, str):
        out.extend(t["value"] for t in number_tokens(mask(obj, TOOL_STRING_IDS)))
    return out


def report_number_tokens(text: str) -> list[dict]:
    """report_text 에서 검사할 숫자: 식별자와 '위치 N'(1~17)을 가린 뒤 남은 숫자."""
    masked = mask(text, REPORT_TEXT_IDS)
    lo, hi = POSITION_RANGE

    def _pos(m):
        n = int(m.group("n"))
        if lo <= n <= hi:
            s, e = m.span("n")
            return m.group(0)[: s - m.start()] + " " * (e - s)
        return m.group(0)

    masked = _POSITION.sub(_pos, masked)
    return number_tokens(masked)


# ---------------------------------------------------------------------------
# 비교
# ---------------------------------------------------------------------------
def matches_written(token: dict, value) -> bool:
    """보고서에 쓴 숫자(token)가 도구 값(value)과 맞는지. 정수는 정확히, 실수는 쓴 자릿수로 반올림, % 는 x100."""
    v = _dec(value)
    if token["pct"]:
        v = v * 100
    if token["is_float"]:
        places = len(token["text"].split(".")[1].rstrip("%"))
        return v.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP) == token["value"]
    return v == token["value"]


def _nearest(target: Decimal, values, scale=1):
    best = None
    for v in values:
        d = abs(_dec(v) * scale - target)
        if best is None or d < best[0]:
            best = (d, v)
    return None if best is None else best[1]


def _tool_judgement(tool_calls):
    for c in tool_calls:
        r = c.get("result")
        if c.get("tool") == "get_judgement" and isinstance(r, dict) and "wafer_decision" in r:
            return r["wafer_decision"]
    return None


def _passed_n_values(tool_calls) -> set[int]:
    out = set()
    for c in tool_calls:
        n = (c.get("args") or {}).get("--n")
        try:
            out.add(int(str(n)))
        except (TypeError, ValueError):
            continue
    return out


def _mismatch(kind, text_value, nearest, tool, detail) -> dict:
    return {"kind": kind, "text_value": text_value, "nearest_tool_value": nearest, "tool": tool, "detail": detail}


def validate_report(report: dict, tool_calls: list) -> dict:
    mismatches = []
    report = report if isinstance(report, dict) else {}
    tool_calls = [c for c in (tool_calls or []) if isinstance(c, dict)]

    # 1) 판정
    tool_j, rep_j = _tool_judgement(tool_calls), report.get("judgement")
    if tool_j is None:
        mismatches.append(_mismatch("judgement", rep_j, None, "get_judgement",
                                    "get_judgement 결과가 없어 판정을 대조할 수 없다"))
    elif rep_j != tool_j:
        mismatches.append(_mismatch("judgement", rep_j, tool_j, "get_judgement",
                                    f"보고서 판정 '{rep_j}'이 get_judgement 판정 '{tool_j}'과 다르다"))

    # 2) used_values
    by_tool: dict[str, list[Decimal]] = {}
    called: set[str] = set()
    for c in tool_calls:
        if c.get("tool") and c.get("result") is not None:
            called.add(c["tool"])
            by_tool.setdefault(c["tool"], []).extend(tool_result_numbers(c["result"], c["tool"]))
    used = report.get("used_values")
    used = used if isinstance(used, list) else []
    used_numbers = []                                  # (value, tool) — report_text 대조용
    for i, item in enumerate(used, 1):
        value = item.get("value") if isinstance(item, dict) else None
        tool = item.get("tool") if isinstance(item, dict) else None
        if not _is_number(value):
            mismatches.append(_mismatch("used_value", value, None, tool,
                                        f"used_values {i}번째 값이 숫자가 아니다"))
            continue
        used_numbers.append((value, tool))
        if tool not in called:
            mismatches.append(_mismatch("used_value", value, None, tool,
                                        f"{tool} 결과가 없다(호출하지 않았거나 결과를 받지 못함)"))
            continue
        cands = by_tool[tool]
        if not any(_dec(value) == c for c in cands):
            mismatches.append(_mismatch("used_value", value, _num_out(_nearest(_dec(value), cands)), tool,
                                        f"{tool} 결과 JSON 안에 {value}와 같은 숫자가 없다"))

    # 3) report_text 숫자
    text = report.get("report_text")
    text = text if isinstance(text, str) else ""
    allowed = {Decimal(c) for c in ALLOWED_CONSTANTS} | {Decimal(n) for n in _passed_n_values(tool_calls)}
    for tok in report_number_tokens(text):
        if tok["value"] in allowed:                    # 허용 상수(% 표기 여부와 무관)
            continue
        if any(matches_written(tok, v) for v, _ in used_numbers):
            continue
        near = _nearest(tok["value"], [v for v, _ in used_numbers], scale=100 if tok["pct"] else 1)
        near_tool = next((t for v, t in used_numbers if v is near), None) if near is not None else None
        mismatches.append(_mismatch(
            "report_number", tok["text"], near, near_tool,
            f"report_text 의 '{tok['text']}'가 used_values 의 어떤 값과도 맞지 않는다"
            + (f"(가장 가까운 값 {near}, {near_tool})" if near is not None else "(used_values 없음)")))

    return {"passed": not mismatches, "mismatches": mismatches}


def _num_out(d):
    """Decimal 을 JSON 에 넣을 수 있는 숫자로."""
    if d is None:
        return None
    return int(d) if d == d.to_integral_value() and "." not in str(d) else float(d)


__all__ = ["FALLBACK_MESSAGE", "validate_report", "report_number_tokens", "tool_numbers", "tool_result_numbers",
           "strip_echo_fields", "matches_written", "mask", "REPORT_TEXT_IDS", "TOOL_STRING_IDS",
           "ECHO_FIELDS_ANY_DEPTH"]
