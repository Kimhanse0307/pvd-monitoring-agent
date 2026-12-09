"""검증기 차단 사례 1건 만들기 (의도적으로 만든 시연 사례).

    python scripts/make_blocked_case.py

1. runs/ 에서 가장 최근 시나리오 A(라벨 A) 실행의 summary.json 을 읽는다. 없으면 오류로 멈춘다.
2. 원본 보고서를 validate_report 에 넣은 결과를 기록한다.
3. report_text 안에서 used_values 와 맞는 실수 하나를 골라 다른 값으로 바꾼 사본을 만든다.
4. 바꾼 사본을 validate_report 에 넣어 차단되는지 확인한다.
5. runs/validator_blocked_case_A.json 에 저장한다.
읽는 파일은 runs/ 의 실행 요약뿐이다.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import validate_report as vr  # noqa: E402

RUNS_DIR = ROOT / "runs"
LABEL = "A"
OUT_NAME = f"validator_blocked_case_{LABEL}.json"
NOTE = ("의도적으로 만든 시연 사례다. 실제 에이전트 실행에서 나온 보고서가 아니라, 원본 보고서의 report_text 숫자 "
        "하나를 일부러 바꿔 검증기가 차단하는지 보이려고 만들었다.")
STEP = Decimal("0.08")          # 바꿀 값 = 원래 쓴 값 + 0.08 x k (예: 0.73 -> 0.81)


class CaseError(RuntimeError):
    pass


def latest_summary(runs_dir: Path = RUNS_DIR, label: str = LABEL) -> Path:
    files = sorted(runs_dir.glob(f"agent_{label}_*_summary.json"))
    if not files:
        raise CaseError(f"{runs_dir} 에 시나리오 {label} 실행 기록(agent_{label}_*_summary.json)이 없다")

    def key(p):
        try:
            run_at = json.loads(p.read_text(encoding="utf-8")).get("run_at") or ""
        except (OSError, json.JSONDecodeError):
            run_at = ""
        return run_at, p.name

    return max(files, key=key)


def _walk(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def find_field(tool_calls: list, tool: str, value) -> str | None:
    """value 가 들어 있는 도구 결과의 필드 경로(호출 순서 포함). 숫자 필드를 먼저, 없으면 문자열 안의 숫자."""
    target = vr._dec(value)
    for c in tool_calls:
        if c.get("tool") != tool or c.get("result") is None:
            continue
        leaves = list(_walk(c["result"]))
        for path, v in leaves:
            if vr._is_number(v) and vr._dec(v) == target:
                return f"호출 {c.get('order')}번 {tool}: {path}"
        for path, v in leaves:
            if isinstance(v, str) and target in vr.tool_numbers(v):
                return f"호출 {c.get('order')}번 {tool}: {path} (문자열 안)"
    return None


def pick_injection(report: dict, tool_calls: list) -> dict:
    """report_text 에서 used_values 의 실수(정수가 아닌 값)와 맞는 첫 숫자를 골라, 어떤 used_values 와도 맞지 않는 값을 정한다."""
    text = report.get("report_text") or ""
    used = [(u["value"], u.get("tool")) for u in report.get("used_values") or []
            if isinstance(u, dict) and vr._is_number(u.get("value"))]
    for tok in vr.report_number_tokens(text):
        if not tok["is_float"] or tok["pct"]:
            continue
        hit = next(((v, t) for v, t in used if isinstance(v, float) and v != int(v) and vr.matches_written(tok, v)),
                   None)
        if hit is None:
            continue
        places = len(tok["text"].split(".")[1])
        for k in range(1, 50):
            new_value = tok["value"] + STEP * k
            new_text = f"{new_value:.{places}f}"
            new_tok = {**tok, "text": new_text, "value": Decimal(new_text)}
            clash = new_tok["value"] in {Decimal(c) for c in vr.ALLOWED_CONSTANTS} or any(
                vr.matches_written(new_tok, v) for v, _ in used)
            if not clash:
                break
        else:
            raise CaseError("겹치지 않는 바꿀 값을 찾지 못했다")
        value, tool = hit
        return {"start": tok["start"], "end": tok["end"], "original_text_value": tok["text"],
                "injected_text_value": new_text, "tool_value": value, "tool": tool,
                "field": find_field(tool_calls, tool, value)}
    raise CaseError("report_text 에 used_values 실수와 맞는 숫자가 없다")


def make_case(summary: dict, source_name: str, now: datetime | None = None) -> dict:
    report, calls = summary.get("report_json"), summary.get("tool_calls") or []
    if not isinstance(report, dict):
        raise CaseError(f"{source_name} 에 해석된 REPORT_JSON 이 없다")
    original = vr.validate_report(report, calls)
    inj = pick_injection(report, calls)
    text = report["report_text"]
    modified = copy.deepcopy(report)
    modified["report_text"] = text[:inj["start"]] + inj["injected_text_value"] + text[inj["end"]:]
    blocked = vr.validate_report(modified, calls)
    s, e = inj["start"], inj["end"]
    return {
        "note": NOTE,
        "created_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
        "source_summary": source_name,
        "wafer_id": summary.get("wafer_id"),
        "original_result": original,
        "injected_change": {
            "original_text_value": inj["original_text_value"],
            "injected_text_value": inj["injected_text_value"],
            "tool": inj["tool"],
            "tool_value": inj["tool_value"],
            "field": inj["field"],
            "report_text_offset": s,
            "excerpt_before": text[max(0, s - 30):e + 20],
            "excerpt_after": modified["report_text"][max(0, s - 30):s + len(inj["injected_text_value"]) + 20],
        },
        "blocked_result": blocked,
        "blocked": not blocked["passed"],
        "fallback_message": vr.FALLBACK_MESSAGE,
    }


def main() -> int:
    try:
        src = latest_summary()
        case = make_case(json.loads(src.read_text(encoding="utf-8")), src.name)
    except CaseError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    out = RUNS_DIR / OUT_NAME
    out.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ch = case["injected_change"]
    print(f"원본: {src.name} -> 통과 {case['original_result']['passed']}, 불일치 {len(case['original_result']['mismatches'])}건")
    print(f"주입: {ch['original_text_value']} -> {ch['injected_text_value']} ({ch['field']})")
    print(f"차단: {case['blocked']}, 불일치 {len(case['blocked_result']['mismatches'])}건 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
