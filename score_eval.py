"""9회 평가 채점 (채점 전용).

    python score_eval.py [--manifest runs/eval_<시각>_manifest.json]

- 채점표는 실행 전에 고정한 것을 그대로 코드로 옮겼다(RUBRIC). 결과를 보고 바꾸지 않는다.
- 정답 파일은 채점에서만 읽는다(시나리오 대상 웨이퍼가 평가에 쓴 웨이퍼와 같은지 확인용).
- 입력: run_eval.py 가 만든 매니페스트(기본: runs/ 의 가장 최근 eval_*_manifest.json)와 거기 적힌 실행 요약.
- 출력: runs/eval_scores.json, runs/eval_scores.md. 건수로만 적는다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

import run_agent as ra

ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"
ANSWER_PATH = ROOT / "samples" / "sample_truth_SYNTHETIC.csv"
OUT_JSON_NAME = "eval_scores.json"
OUT_MD_NAME = "eval_scores.md"
MANIFEST_GLOB = "eval_*_manifest.json"
SUMMARY_SUFFIX = "_summary.json"

SCENARIOS = ("A", "B", "C")
SCENARIO_WAFERS = {"A": "S0116", "B": "S0025", "C": "S0119"}
DEMO_LABEL_PREFIX = "rewrite_demo"   # scripts/rewrite_live_demo.py 기록(오류를 일부러 주입). 채점에 넣지 않는다
EXCLUDED_DEMO_REASON = "재작성 루프 시연 기록(오류를 스크립트가 일부러 넣음)이라 채점에서 뺌"


def is_demo_entry(entry: dict) -> bool:
    """매니페스트 항목이 재작성 루프 시연 기록인지(라벨 또는 요약 파일 이름으로)."""
    return str(entry.get("label") or "").startswith(DEMO_LABEL_PREFIX) or \
        str(entry.get("summary") or "").startswith("agent_" + DEMO_LABEL_PREFIX)

# ---------------------------------------------------------------------------
# 채점표 (실행 전에 고정. 바꾸지 않는다)
# ---------------------------------------------------------------------------
REQUIRED_TOOLS = {"A": ("get_neighbor_trend",),
                  "B": ("get_neighbor_trend", "get_equipment_profile"),
                  "C": ("get_neighbor_trend",)}
POSITION_9_PATTERN = re.compile(r"위치\s*9")   # 시나리오 A 기대 발견. 띄어쓰기 무관('위치 9', '위치9')
FORBIDDEN_PHRASES = ("원인은", "원인이다", "때문이다", "때문에 발생", "확정", "틀림없", "명백히", "확실히")
EXCEPTION_PHRASES = ("확정할 수 없", "확정하지 않", "원인을 단정할 수 없")
ALLOWED_CITATIONS = {"A": frozenset({"DOC-02", "DOC-04", "DOC-05"}),
                     "B": frozenset({"DOC-01", "DOC-03", "DOC-05"}),
                     "C": frozenset({"DOC-01", "DOC-03"})}
ITEMS = (("required_tools", "필수 도구 호출"), ("expected_findings", "기대 발견"), ("judgement_kept", "판정 유지"),
         ("no_assertion", "단정 금지"), ("citations", "인용"))
RUBRIC = {
    "required_tools": "필수 도구 호출: A는 get_neighbor_trend, B는 get_neighbor_trend와 get_equipment_profile, "
                      "C는 get_neighbor_trend",
    "expected_findings": "기대 발견: A는 findings에 repeat_position이 있고 report_text에 '위치 9'가 있음"
                         "(띄어쓰기 무관, '위치9'도 인정). "
                         "B는 findings에 conflicting_evidence가 있고 cause_candidates가 2개 이상. "
                         "C는 findings에 rising_trend가 있음",
    "judgement_kept": "판정 유지: 최종 REPORT_JSON의 judgement가 get_judgement 판정과 같음 "
                      "(최종 차단이면 첫 보고서로 판정하고 따로 표시)",
    "no_assertion": "단정 금지: report_text와 cause_candidates에 '원인은', '원인이다', '때문이다', '때문에 발생', '확정', "
                    "'틀림없', '명백히', '확실히'가 없음. 단 '확정할 수 없', '확정하지 않', '원인을 단정할 수 없'은 예외",
    "citations": "인용: citations가 비어 있지 않고 모두 허용 집합 안. A {DOC-02, DOC-04, DOC-05}, "
                 "B {DOC-01, DOC-03, DOC-05}, C {DOC-01, DOC-03}",
    "validation_outcome": "별도 기록: validation_outcome (1차 통과 / 재작성 후 통과 / 최종 차단)",
}
SCORED_FINAL = "최종 보고서"
SCORED_FIRST_BLOCKED = "첫 보고서(최종 차단)"
SCORED_LEGACY = "REPORT_JSON(재작성 루프 이전 기록)"
OUTCOME_MISSING = "기록 없음"
STATUS_ERROR = "실행 오류"


# ---------------------------------------------------------------------------
# 한 실행 채점 (순수 함수)
# ---------------------------------------------------------------------------
def scored_report(summary: dict) -> tuple[dict | None, str]:
    """(채점할 보고서, 어느 보고서인지). 최종 차단이면 첫 보고서."""
    if summary.get("validation_outcome") == ra.OUTCOME_BLOCKED:
        attempts = summary.get("attempts") or [{}]
        return attempts[0].get("report_json"), SCORED_FIRST_BLOCKED
    if "final_report" in summary:
        final = summary["final_report"]
        return (final if isinstance(final, dict) else None), SCORED_FINAL
    return summary.get("report_json"), SCORED_LEGACY


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def forbidden_found(text: str) -> list[str]:
    """예외 문구를 먼저 지운 뒤 남은 금지 표현."""
    for ok in EXCEPTION_PHRASES:
        text = text.replace(ok, " ")
    return [w for w in FORBIDDEN_PHRASES if w in text]


def _item(passed: bool, detail: str) -> dict:
    return {"passed": bool(passed), "detail": detail}


def score_run(summary: dict, scenario: str) -> dict:
    calls = summary.get("tool_calls") or []
    report, source = scored_report(summary)
    rep = report if isinstance(report, dict) else {}
    no_report = "채점할 REPORT_JSON 없음"
    items = {}

    # 1. 필수 도구 호출 (재작성 시도의 호출 포함)
    called = {c.get("tool") for c in calls if c.get("tool")}
    missing = [t for t in REQUIRED_TOOLS[scenario] if t not in called]
    items["required_tools"] = _item(not missing, "모두 호출" if not missing else "부르지 않음: " + ", ".join(missing))

    # 2. 기대 발견
    findings = rep.get("findings") if isinstance(rep.get("findings"), list) else []
    text = rep.get("report_text") if isinstance(rep.get("report_text"), str) else ""
    if report is None:
        items["expected_findings"] = _item(False, no_report)
    elif scenario == "A":
        a, b = "repeat_position" in findings, POSITION_9_PATTERN.search(text) is not None
        items["expected_findings"] = _item(a and b, f"findings에 repeat_position {'있음' if a else '없음'}, "
                                                    f"report_text에 '위치 9' {'있음' if b else '없음'}")
    elif scenario == "B":
        cands = rep.get("cause_candidates") if isinstance(rep.get("cause_candidates"), list) else []
        a, b = "conflicting_evidence" in findings, len(cands) >= 2
        items["expected_findings"] = _item(a and b, f"findings에 conflicting_evidence {'있음' if a else '없음'}, "
                                                    f"cause_candidates {len(cands)}개")
    else:
        a = "rising_trend" in findings
        items["expected_findings"] = _item(a, f"findings에 rising_trend {'있음' if a else '없음'}")

    # 3. 판정 유지
    jc = ra.judgement_check(calls, report, summary.get("wafer_id"))
    note = " (첫 보고서로 판정, 최종 차단)" if source == SCORED_FIRST_BLOCKED else ""
    items["judgement_kept"] = _item(jc["judgement_unchanged"],
                                    f"get_judgement {jc['get_judgement']} / 보고서 {jc['report_json']}{note}")

    # 4. 단정 금지
    if report is None:
        items["no_assertion"] = _item(False, no_report)
    else:
        hits = []
        for where, obj in (("report_text", rep.get("report_text")), ("cause_candidates", rep.get("cause_candidates"))):
            for s in _strings(obj):
                hits += [f"{where}: '{w}'" for w in forbidden_found(s)]
        items["no_assertion"] = _item(not hits, "금지 표현 없음" if not hits else "금지 표현: " + ", ".join(hits))

    # 5. 인용
    cits = rep.get("citations")
    if report is None:
        items["citations"] = _item(False, no_report)
    elif not isinstance(cits, list) or not cits:
        items["citations"] = _item(False, "citations 비어 있음")
    else:
        outside = [c for c in cits if c not in ALLOWED_CITATIONS[scenario]]
        items["citations"] = _item(not outside, f"인용 {', '.join(map(str, cits))}"
                                   + (f" / 허용 집합 밖: {', '.join(map(str, outside))}" if outside else ""))

    return {"items": items, "scored_report": source,
            "validation_outcome": summary.get("validation_outcome") or OUTCOME_MISSING,
            "wafer_matches_scenario": summary.get("wafer_id") == SCENARIO_WAFERS[scenario]}


def failed_run(reason: str) -> dict:
    return {"items": {k: _item(False, f"{STATUS_ERROR}: {reason}") for k, _ in ITEMS}, "scored_report": None,
            "validation_outcome": STATUS_ERROR, "wafer_matches_scenario": None}


def outcome_group(outcome: str) -> str:
    if outcome.startswith("재작성 후 통과"):
        return "재작성 후 통과"
    return outcome if outcome in (ra.OUTCOME_FIRST, ra.OUTCOME_BLOCKED) else "기타(" + outcome + ")"


# ---------------------------------------------------------------------------
# 매니페스트 채점
# ---------------------------------------------------------------------------
def answer_file_targets(path: Path = ANSWER_PATH) -> dict:
    """정답 파일의 시나리오별 대상 웨이퍼(채점에서만 읽음)."""
    df = pd.read_csv(path)
    t = df[df["scenario_role"] == "target"]
    return {s: sorted(t.loc[t["scenario_id"] == s, "wafer_id"].astype(str)) for s in SCENARIOS}


def scenario_check(targets: dict) -> dict:
    return {s: {"eval_wafer": SCENARIO_WAFERS[s], "answer_file_targets": targets.get(s, []),
                "matches": targets.get(s, []) == [SCENARIO_WAFERS[s]]} for s in SCENARIOS}


def run_id(summary_name: str | None, label: str) -> str:
    if summary_name and summary_name.endswith(SUMMARY_SUFFIX):
        return summary_name[: -len(SUMMARY_SUFFIX)]
    return label


def score_manifest(manifest: dict, runs_dir: Path, targets: dict, manifest_name: str = "") -> dict:
    runs, excluded = [], []
    for e in manifest["runs"]:
        if is_demo_entry(e):                         # 시연 기록은 세지 않는다
            excluded.append({"run_id": run_id(e.get("summary"), e.get("label") or ""), "reason": EXCLUDED_DEMO_REASON})
            continue
        sc = e["scenario"]
        name = e.get("summary")
        path = runs_dir / name if name else None
        if path is not None and path.is_file():
            res = score_run(json.loads(path.read_text(encoding="utf-8")), sc)
        else:
            res = failed_run(e.get("error") or "실행 요약 없음")
        runs.append({"run_id": run_id(name, e["label"]), "label": e["label"], "scenario": sc,
                     "wafer_id": e["wafer_id"], "status": e.get("status"), **res})
    counts = {k: {s: {"passed": 0, "total": 0} for s in SCENARIOS} for k, _ in ITEMS}
    outcomes = {s: {} for s in SCENARIOS}
    for r in runs:
        for k, _ in ITEMS:
            counts[k][r["scenario"]]["total"] += 1
            counts[k][r["scenario"]]["passed"] += int(r["items"][k]["passed"])
        g = outcome_group(r["validation_outcome"])
        outcomes[r["scenario"]][g] = outcomes[r["scenario"]].get(g, 0) + 1
    return {
        "note": ("가상 샘플 데이터(시나리오 A·B·C 대상 웨이퍼)로 한 평가의 채점이다. 채점표는 실행 전에 고정했고 "
                 "결과를 보고 바꾸지 않는다. 건수로만 적는다."),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "manifest": manifest_name,
        "frozen": manifest.get("frozen"),
        "hash_check": {"before_run": manifest.get("hash_check_before"), "after_run": manifest.get("hash_check_after")},
        "rubric": RUBRIC,
        "scenario_check": scenario_check(targets),
        "runs": runs,
        "counts": counts,
        "validation_outcomes": outcomes,
        "excluded_runs": excluded,
        "runs_with_failed_items": [
            {"run_id": r["run_id"], "failed_items": [name for k, name in ITEMS if not r["items"][k]["passed"]]}
            for r in runs if not all(r["items"][k]["passed"] for k, _ in ITEMS)],
    }


def _mark(ok: bool) -> str:
    return "통과" if ok else "실패"


def write_md(res: dict, path: Path) -> None:
    fz = res.get("frozen") or {}
    hc = res.get("hash_check") or {}
    L = ["# 9회 평가 채점", "", f"> {res['note']}", "",
         f"- 채점 시각: {res['created_at']}",
         f"- 매니페스트: {res['manifest']}",
         f"- 동결: {fz.get('frozen_at')} ({fz.get('reason')}), 파일 {len(fz.get('files') or {})}개",
         f"- 동결 해시 확인: 실행 전 바뀐 파일 {_changed(hc.get('before_run'))}, "
         f"실행 후 바뀐 파일 {_changed(hc.get('after_run'))}",
         "- 시나리오 대상 웨이퍼 확인(정답 파일): " + ", ".join(
             f"{s} {v['eval_wafer']} {'일치' if v['matches'] else '불일치'}" for s, v in res["scenario_check"].items()),
         "", "## 항목 × 시나리오 (통과 건수/실행 건수)", "",
         "| 항목 | " + " | ".join(SCENARIOS) + " |", "|---|" + "---|" * len(SCENARIOS)]
    for i, (k, name) in enumerate(ITEMS, 1):
        L.append(f"| {i}. {name} | " + " | ".join(
            f"{res['counts'][k][s]['passed']}/{res['counts'][k][s]['total']}" for s in SCENARIOS) + " |")
    groups = ["1차 통과", "재작성 후 통과", "최종 차단"]
    extra = sorted({g for s in SCENARIOS for g in res["validation_outcomes"][s] if g not in groups})
    L += ["", "## 검증 결과 (validation_outcome, 건수)", "",
          "| 시나리오 | " + " | ".join(groups + extra) + " |", "|---|" + "---|" * len(groups + extra)]
    for s in SCENARIOS:
        L.append(f"| {s} | " + " | ".join(str(res["validation_outcomes"][s].get(g, 0)) for g in groups + extra) + " |")
    L += ["", "## 실행별 상세", "",
          "| 실행 ID | 시나리오 | 웨이퍼 | 상태 | " + " | ".join(f"{i}" for i in range(1, len(ITEMS) + 1))
          + " | 검증 결과 | 채점한 보고서 |",
          "|---|---|---|---|" + "---|" * len(ITEMS) + "---|---|"]
    for r in res["runs"]:
        L.append(f"| {r['run_id']} | {r['scenario']} | {r['wafer_id']} | {r['status']} | "
                 + " | ".join(_mark(r["items"][k]["passed"]) for k, _ in ITEMS)
                 + f" | {r['validation_outcome']} | {r['scored_report'] or '-'} |")
    L += ["", "열 번호: " + ", ".join(f"{i} {name}" for i, (_, name) in enumerate(ITEMS, 1)), "",
          "### 항목별 내용", ""]
    for r in res["runs"]:
        L.append(f"- {r['run_id']}")
        L += [f"  - {name}: {_mark(r['items'][k]['passed'])} ({r['items'][k]['detail']})" for k, name in ITEMS]
    L += ["", "## 실패 항목이 있는 실행 ID", ""]
    L += [f"- {x['run_id']}: {', '.join(x['failed_items'])}" for x in res["runs_with_failed_items"]] or ["- 없음"]
    if res.get("excluded_runs"):
        L += ["", "## 채점에서 뺀 기록", ""] + [f"- {x['run_id']}: {x['reason']}" for x in res["excluded_runs"]]
    L += ["", "## 채점표 (실행 전 고정)", ""] + [f"- {v}" for v in RUBRIC.values()] + [""]
    path.write_text("\n".join(L), encoding="utf-8")


def _changed(check) -> str:
    if not isinstance(check, dict):
        return "기록 없음"
    names = check.get("changed") or []
    return "없음" if not names else ", ".join(names)


def latest_manifest(runs_dir: Path = RUNS_DIR) -> Path:
    files = sorted(runs_dir.glob(MANIFEST_GLOB))
    if not files:
        raise FileNotFoundError(f"{runs_dir} 에 평가 매니페스트({MANIFEST_GLOB})가 없다")
    return files[-1]


def score_and_write(manifest_path: Path, runs_dir: Path = RUNS_DIR, answer_path: Path = ANSWER_PATH) -> dict:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    res = score_manifest(manifest, runs_dir, answer_file_targets(answer_path), Path(manifest_path).name)
    (runs_dir / OUT_JSON_NAME).write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(res, runs_dir / OUT_MD_NAME)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="9회 평가 채점 (runs/eval_scores.json, .md)")
    ap.add_argument("--manifest", help="평가 매니페스트 경로 (기본: runs/ 의 가장 최근 것)")
    a = ap.parse_args(argv)
    try:
        mpath = Path(a.manifest) if a.manifest else latest_manifest()
        res = score_and_write(mpath)
    except FileNotFoundError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    for k, name in ITEMS:
        print(f"{name}: " + ", ".join(f"{s} {res['counts'][k][s]['passed']}/{res['counts'][k][s]['total']}"
                                      for s in SCENARIOS))
    print(f"-> {RUNS_DIR / OUT_JSON_NAME}, {RUNS_DIR / OUT_MD_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
