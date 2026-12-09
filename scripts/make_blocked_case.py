"""검증기 차단 사례 1건 만들기 (의도적으로 만든 시연 사례).

    python scripts/make_blocked_case.py

1. runs/ 의 시나리오 A(라벨 A) 실행 요약을 최근 것부터 validate_report 에 넣어, 원본 보고서가 검증을 통과한
   가장 최근 실행을 고른다. 통과한 실행이 없으면 오류로 멈춘다(파일을 만들지 않는다).
2. report_text 안에서 used_values 와 맞는 실수 하나를 골라 다른 값으로 바꾼 사본을 만든다.
3. 바꾼 사본을 validate_report 에 넣어 차단되는지 확인한다.
4. runs/validator_blocked_case_A.json 에 저장한다. base_run(바탕 실행 ID)과, 바꾼 값마다
   {보고서에 쓴 값, 원래 값, 도구, 필드 경로}를 changes 에 적는다.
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
SUMMARY_SUFFIX = "_summary.json"
NOTE = ("의도적으로 만든 시연 사례다. 실제 에이전트 실행에서 나온 보고서가 아니라, 원본 보고서가 검증을 통과한 "
        "가장 최근 시나리오 A 실행(base_run)의 report_text 숫자 하나를 일부러 바꿔 검증기가 차단하는지 보이려고 만들었다.")
STEP = Decimal("0.08")          # 바꿀 값 = 원래 쓴 값 + 0.08 x k (예: 0.73 -> 0.81)


class CaseError(RuntimeError):
    pass


def _summary_files(runs_dir: Path, label: str) -> list[Path]:
    files = sorted(runs_dir.glob(f"agent_{label}_*{SUMMARY_SUFFIX}"))
    if not files:
        raise CaseError(f"{runs_dir} 에 시나리오 {label} 실행 기록(agent_{label}_*{SUMMARY_SUFFIX})이 없다")
    return files


def _run_at_key(p: Path):
    try:
        run_at = json.loads(p.read_text(encoding="utf-8")).get("run_at") or ""
    except (OSError, json.JSONDecodeError):
        run_at = ""
    return run_at, p.name


def latest_summary(runs_dir: Path = RUNS_DIR, label: str = LABEL) -> Path:
    """가장 최근 실행 요약(검증 결과와 무관)."""
    return max(_summary_files(runs_dir, label), key=_run_at_key)


def run_id(path: Path) -> str:
    """실행 ID = 요약 파일 이름에서 '_summary.json' 을 뗀 것(예: agent_A_20261209-113355)."""
    name = path.name
    return name[: -len(SUMMARY_SUFFIX)] if name.endswith(SUMMARY_SUFFIX) else path.stem


def latest_passing_summary(runs_dir: Path = RUNS_DIR, label: str = LABEL) -> tuple[Path, dict]:
    """원본 보고서가 validate_report 를 통과한 가장 최근 실행. 없으면 CaseError."""
    checked = []
    for p in sorted(_summary_files(runs_dir, label), key=_run_at_key, reverse=True):
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            checked.append(f"{p.name}: 읽지 못함")
            continue
        res = vr.validate_report(s.get("report_json"), s.get("tool_calls"))
        if res["passed"]:
            return p, s
        checked.append(f"{p.name}: 불일치 {len(res['mismatches'])}건")
    raise CaseError(f"원본 보고서가 검증을 통과한 시나리오 {label} 실행이 없다 ({'; '.join(checked)})")


def _walk(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in vr.ECHO_FIELDS_ANY_DEPTH:              # 검증기가 대조하지 않는 필드는 찾지 않는다
                continue
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")
    else:
        yield path, obj


def locate_value(tool_calls: list, tool: str, value) -> dict | None:
    """value 가 들어 있는 도구 결과 필드: {call_order, path, in_string}. 숫자 필드를 먼저, 없으면 문자열 안의 숫자.
    검증기와 같게 에이전트가 넘긴 값이 다시 실린 필드는 빼고 찾는다."""
    target = vr._dec(value)
    for c in tool_calls:
        if c.get("tool") != tool or c.get("result") is None:
            continue
        leaves = list(_walk(vr.strip_echo_fields(c["result"], tool)))
        for path, v in leaves:
            if vr._is_number(v) and vr._dec(v) == target:
                return {"call_order": c.get("order"), "path": path, "in_string": False}
        for path, v in leaves:
            if isinstance(v, str) and target in vr.tool_numbers(v):
                return {"call_order": c.get("order"), "path": path, "in_string": True}
    return None


def find_field(tool_calls: list, tool: str, value) -> str | None:
    """locate_value 를 한 줄로(예: '호출 1번 get_judgement: metrics.thickness.B')."""
    loc = locate_value(tool_calls, tool, value)
    if loc is None:
        return None
    return f"호출 {loc['call_order']}번 {tool}: {loc['path']}" + (" (문자열 안)" if loc["in_string"] else "")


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
                "field": find_field(tool_calls, tool, value), "location": locate_value(tool_calls, tool, value)}
    raise CaseError("report_text 에 used_values 실수와 맞는 숫자가 없다")


def make_case(summary: dict, source_name: str, now: datetime | None = None, base_run: str | None = None) -> dict:
    report, calls = summary.get("report_json"), summary.get("tool_calls") or []
    if not isinstance(report, dict):
        raise CaseError(f"{source_name} 에 해석된 REPORT_JSON 이 없다")
    original = vr.validate_report(report, calls)
    if not original["passed"]:
        raise CaseError(f"{source_name} 의 원본 보고서가 검증을 통과하지 못했다(불일치 {len(original['mismatches'])}건)")
    inj = pick_injection(report, calls)
    text = report["report_text"]
    modified = copy.deepcopy(report)
    modified["report_text"] = text[:inj["start"]] + inj["injected_text_value"] + text[inj["end"]:]
    blocked = vr.validate_report(modified, calls)
    s, e = inj["start"], inj["end"]
    loc = inj["location"] or {}
    return {
        "note": NOTE,
        "created_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
        "base_run": base_run or run_id(Path(source_name)),
        "source_summary": source_name,
        "wafer_id": summary.get("wafer_id"),
        "original_result": original,
        "changes": [{
            "written_value": inj["injected_text_value"],        # 차단 사례 보고서에 쓴 값
            "original_text_value": inj["original_text_value"],  # 원본 보고서에 썼던 값
            "original_value": inj["tool_value"],                # 원래 값(도구가 돌려준 값, used_values 에 적힌 값)
            "tool": inj["tool"],
            "call_order": loc.get("call_order"),
            "field_path": loc.get("path"),
            "field_in_string": loc.get("in_string"),
        }],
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
        src, summary = latest_passing_summary()
        case = make_case(summary, src.name, base_run=run_id(src))
    except CaseError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    out = RUNS_DIR / OUT_NAME
    out.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"바탕 실행: {case['base_run']} -> 원본 통과 {case['original_result']['passed']}")
    for ch in case["changes"]:
        print(f"바꾼 값: {ch['original_text_value']} -> {ch['written_value']} "
              f"(원래 값 {ch['original_value']}, 호출 {ch['call_order']}번 {ch['tool']}: {ch['field_path']})")
    print(f"차단: {case['blocked']}, 불일치 {len(case['blocked_result']['mismatches'])}건 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
