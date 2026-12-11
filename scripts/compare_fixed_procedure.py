"""고정 절차 비교(평가 보강, 제출 본체 기능 아님). 절차·지표·제외 기준은 README '평가 보강: 고정 절차 비교' 절에
미리 적은 그대로다(사전 고정 커밋이 이 스크립트보다 먼저).

    python scripts/compare_fixed_procedure.py [--manifest runs/eval_20261209-144628_manifest.json]

- 입력: 매니페스트의 eval_A1~C3 9회(다른 라벨은 뺀다). 웨이퍼 번호는 매니페스트 runs 에서 시나리오별로 읽고
  score_eval.SCENARIO_WAFERS 와 같은지 확인한다(다르면 멈춤). 허용 문서는 score_eval.ALLOWED_CITATIONS.
- 고정 절차: agent_tools.run(argv)로 도구 5개를 정해진 순서·인자로 한 번씩 부른다(--reason "고정 절차 N단계").
  오류가 나면 재시도하지 않고 "오류"로 적는다. AI 를 쓰지 않는다.
- 에이전트 쪽: 각 요약 파일 tool_calls[].result 에서 같은 방법으로 뽑는다. 같은 도구를 여러 번 불렀으면 가장 넓은
  범위(get_neighbor_trend 는 n_previous_found 가 가장 큰 호출)를 쓰고, 검색 문서는 합집합이다.
- 정답 파일은 열지 않는다. runs/, samples/, outputs/criteria.json 은 읽기만 한다.
- 출력: outputs/compare_fixed_procedure.json, .md. 해석 문장 없이 숫자와 사실만 적는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent_tools as at  # noqa: E402
import pvd_core as pc  # noqa: E402
import run_eval as rev  # noqa: E402
import score_eval as se  # noqa: E402

MANIFEST_PATH = ROOT / "runs" / "eval_20261209-144628_manifest.json"
RUNS_DIR = ROOT / "runs"
OUT_JSON = ROOT / "outputs" / "compare_fixed_procedure.json"
OUT_MD = ROOT / "outputs" / "compare_fixed_procedure.md"
SCENARIOS = ("A", "B", "C")
LABEL_RE = re.compile(r"^eval_([ABC])([123])$")
PRECOMMIT_SUBJECT = "docs: 고정 절차 비교의 절차·지표·제외 기준 사전 고정"
NEIGHBOR_N = 5
SEARCH_QUERY = "균일도 이탈 원인 확인 항목"
SEARCH_K = 3
METRICS = ("thickness", "resistance")
OUT_OF_RANGE = "범위 밖에서 시작했을 수 있음"
ERROR = "오류"
NOT_CALLED = "호출 없음"
NOTE = ("평가 보강용 비교(제출 본체 기능 아님). 가상 샘플 데이터 기준이며 실데이터 결과가 아니다. "
        "채점표 5항목은 고정 절차에 매기지 않는다.")


class CheckError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 입력
# ---------------------------------------------------------------------------
def scenario_runs(manifest: dict) -> dict:
    """{시나리오: [매니페스트 항목(eval_X1~X3)]}. 웨이퍼 번호가 SCENARIO_WAFERS 와 다르면 CheckError."""
    out = {s: [] for s in SCENARIOS}
    for e in manifest.get("runs") or []:
        m = LABEL_RE.match(str(e.get("label", "")))
        if not m or se.is_demo_entry(e):
            continue
        if e.get("scenario") != m.group(1):
            raise CheckError(f"라벨과 시나리오가 다르다: {e.get('label')} / {e.get('scenario')}")
        out[m.group(1)].append(e)
    for s in SCENARIOS:
        out[s].sort(key=lambda e: e["label"])
        wafers = sorted({e.get("wafer_id") for e in out[s]})
        if wafers != [se.SCENARIO_WAFERS[s]]:
            raise CheckError(f"시나리오 {s}의 매니페스트 웨이퍼 {wafers}가 SCENARIO_WAFERS {se.SCENARIO_WAFERS[s]}와 다르다")
        if [e["label"] for e in out[s]] != [f"eval_{s}{i}" for i in (1, 2, 3)]:
            raise CheckError(f"시나리오 {s}의 실행 라벨이 eval_{s}1~{s}3 세 개가 아니다: {[e['label'] for e in out[s]]}")
    return out


def raw_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def precommit_hash(root: Path = ROOT, subject: str = PRECOMMIT_SUBJECT) -> str | None:
    """사전 고정 커밋의 해시(제목으로 찾음). 못 찾으면 None."""
    try:
        out = subprocess.run(["git", "log", "-n", "200", "--format=%H%x09%s"], cwd=root, capture_output=True,
                             check=True).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.CalledProcessError):
        return None
    for line in out.splitlines():
        h, _, s = line.partition("\t")
        if s.strip() == subject:
            return h
    return None


# ---------------------------------------------------------------------------
# 고정 절차
# ---------------------------------------------------------------------------
def fixed_steps(wafer: str) -> list[tuple[str, list[str]]]:
    """(도구, 인자) 순서. 4단계 장비는 1단계 결과로 채운다(자리 표시 None)."""
    return [
        ("get_judgement", ["--wafer", wafer]),
        ("get_position_pattern", ["--wafer", wafer]),
        ("get_neighbor_trend", ["--wafer", wafer, "--n", str(NEIGHBOR_N)]),
        ("get_equipment_profile", ["--equipment", None]),
        ("search_process_docs", ["--query", SEARCH_QUERY, "--k", str(SEARCH_K)]),
    ]


def run_fixed(wafer: str, runner=at.run) -> list[dict]:
    """고정 절차 5단계를 한 번씩 실행. 항목: order, tool, argv, exit_code, is_error, result."""
    calls, equipment = [], None
    for i, (tool, args) in enumerate(fixed_steps(wafer), start=1):
        if tool == "get_equipment_profile":
            if equipment is None:
                calls.append({"order": i, "tool": tool, "argv": None, "exit_code": None, "is_error": True,
                              "result": {"error": "1단계 결과에 장비가 없어 부르지 않음"}})
                continue
            args = ["--equipment", equipment]
        argv = [tool, *args, "--reason", f"고정 절차 {i}단계"]
        text, code = runner(argv)
        res = json.loads(text)
        err = code != 0 or "error" in res
        calls.append({"order": i, "tool": tool, "argv": argv, "exit_code": code, "is_error": err, "result": res})
        if tool == "get_judgement" and not err:
            equipment = res.get("equipment")
    return calls


# ---------------------------------------------------------------------------
# 지표 뽑기(고정 절차와 에이전트에 같은 함수)
# ---------------------------------------------------------------------------
def _ok(call: dict) -> bool:
    res = call.get("result")
    return isinstance(res, dict) and not call.get("is_error") and "error" not in res


def _status(calls: list[dict], tool: str) -> str:
    return ERROR if any(c.get("tool") == tool for c in calls) else NOT_CALLED


def rise_start(wafers: list[dict], count: int, metric: str) -> dict:
    """연속 상승 2장 이상이면 그 구간의 첫 장. 첫 장이 조회 범위의 첫 장이면 OUT_OF_RANGE 표시."""
    if count is None or count < 2:
        return {"count": count, "start_wafer": None, "start_is_first_in_range": None, "note": None}
    idx = len(wafers) - count
    if idx < 0:
        raise CheckError(f"연속 상승 장수 {count}가 조회 목록 {len(wafers)}장보다 많다({metric})")
    first = idx == 0
    return {"count": count, "start_wafer": wafers[idx]["wafer_id"], "start_is_first_in_range": first,
            "note": OUT_OF_RANGE if first else None}


def extract(calls: list[dict], scenario: str) -> dict:
    """도구 결과에서 비교 지표 ①~④를 뽑는다. 도구가 없으면 그 칸은 상태 문자열(오류/호출 없음)."""
    ok = [c for c in calls if _ok(c)]
    out: dict = {}

    trends = [c for c in ok if c.get("tool") == "get_neighbor_trend"]
    if trends:
        # 가장 넓은 범위: n_previous_found 가 가장 큰 호출(같으면 n_requested 가 큰 쪽, 그래도 같으면 먼저 부른 쪽)
        best = max(trends, key=lambda c: (c["result"]["n_previous_found"], c["result"]["n_requested"],
                                          -trends.index(c)))
        r = best["result"]
        out["neighbor"] = {
            "status": "ok", "used_call_order": best.get("order"), "n_trend_calls": len(trends),
            "n_requested": r["n_requested"], "n_previous_found": r["n_previous_found"],
            "range_wafers": [w["wafer_id"] for w in r["wafers"]],
            "repeat_positions": {m: r["repeat_positions"].get(m, []) for m in METRICS},
            "consecutive_rise_count": {m: r["consecutive_rise_count"].get(m) for m in METRICS},
            "rise_start": {m: rise_start(r["wafers"], r["consecutive_rise_count"].get(m), m) for m in METRICS},
        }
    else:
        out["neighbor"] = {"status": _status(calls, "get_neighbor_trend")}

    judg = [c for c in ok if c.get("tool") == "get_judgement"]
    if judg:
        r = judg[0]["result"]
        out["judgement"] = {"status": "ok", "equipment": r.get("equipment"),
                            "equipment_warning": r.get("equipment_warning")}
    else:
        out["judgement"] = {"status": _status(calls, "get_judgement")}

    allowed = sorted(se.ALLOWED_CITATIONS[scenario])
    searches = [c for c in ok if c.get("tool") == "search_process_docs"]
    if searches:
        docs = sorted({h["doc_id"] for c in searches for h in c["result"].get("results", [])})
        out["docs"] = {"status": "ok", "n_search_calls": len(searches), "retrieved": docs, "allowed": allowed,
                       "overlap": sorted(set(docs) & set(allowed)), "not_allowed": sorted(set(docs) - set(allowed))}
    else:
        out["docs"] = {"status": _status(calls, "search_process_docs"), "allowed": allowed}
    return out


def agent_calls(summary: dict) -> list[dict]:
    return [{"order": c.get("order"), "attempt": c.get("attempt"), "tool": c.get("tool"),
             "is_error": bool(c.get("is_error")), "result": c.get("result")} for c in summary.get("tool_calls") or []]


# ---------------------------------------------------------------------------
# 전체
# ---------------------------------------------------------------------------
def build(manifest_path: Path = MANIFEST_PATH, runs_dir: Path = RUNS_DIR, runner=at.run,
          commit_hash=precommit_hash) -> dict:
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_s = scenario_runs(manifest)
    changed = rev.changed_files(rev.load_frozen(rev.FROZEN_PATH), rev.ROOT)
    if changed:
        raise CheckError("동결 해시 불일치: " + ", ".join(changed))
    at.clear_cache()
    scenarios = {}
    for s in SCENARIOS:
        wafer = se.SCENARIO_WAFERS[s]
        fixed_calls = run_fixed(wafer, runner)
        agents = []
        for e in by_s[s]:
            summary = json.loads((Path(runs_dir) / e["summary"]).read_text(encoding="utf-8"))
            if summary.get("wafer_id") != wafer:
                raise CheckError(f"{e['label']} 요약 파일의 웨이퍼 {summary.get('wafer_id')}가 {wafer}와 다르다")
            calls = agent_calls(summary)
            agents.append({"label": e["label"], "summary": e["summary"], "wafer_id": summary["wafer_id"],
                           "n_tool_calls": len(calls),
                           "tools_called": [c["tool"] for c in calls],
                           "metrics": extract(calls, s)})
        scenarios[s] = {
            "wafer_id": wafer,
            "fixed": {"steps": [{k: c[k] for k in ("order", "tool", "argv", "exit_code", "is_error")}
                                | ({"error": c["result"].get("error")} if c["is_error"] else {})
                                for c in fixed_calls],
                      "metrics": extract(fixed_calls, s)},
            "agents": agents,
        }
    return {
        "note": NOTE,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "procedure": {"steps": [f"{i}. {t} " + " ".join("<1단계 장비>" if a is None else (f'"{a}"' if " " in a else a)
                                                         for a in args)
                                for i, (t, args) in enumerate(fixed_steps("<웨이퍼>"), start=1)],
                      "reason": "고정 절차 N단계", "runs_per_scenario": 1, "retry_on_error": False},
        "input_evidence": {
            "manifest": manifest_path.resolve().relative_to(ROOT).as_posix()
            if manifest_path.resolve().is_relative_to(ROOT) else str(manifest_path),
            "scenario_wafers_manifest": {s: by_s[s][0]["wafer_id"] for s in SCENARIOS},
            "scenario_wafers_score_eval": dict(se.SCENARIO_WAFERS),
            "runs_compared": {s: [e["label"] for e in by_s[s]] for s in SCENARIOS},
            "sample_csv": {"path": at.SAMPLE_PATH.relative_to(ROOT).as_posix(), "sha256": raw_sha256(at.SAMPLE_PATH)},
            "criteria_json": {"path": at.CRITERIA_PATH.relative_to(ROOT).as_posix(),
                              "sha256": raw_sha256(at.CRITERIA_PATH)},
            "sha256_note": "파일 바이트 그대로의 sha256",
            "frozen_check": {"frozen_file": rev.FROZEN_PATH.relative_to(ROOT).as_posix(),
                             "n_files": len(rev.FROZEN_FILES), "changed": changed,
                             "text": f"동결 해시 일치: {len(rev.FROZEN_FILES)}개 파일"},
            "precommit": {"subject": PRECOMMIT_SUBJECT, "hash": commit_hash()},
        },
        "scenarios": scenarios,
    }


# ---------------------------------------------------------------------------
# 출력
# ---------------------------------------------------------------------------
def _repeat(rp: list) -> str:
    return ", ".join(f"위치 {x['position']}({x['count']}장)" for x in rp) if rp else "없음"


def _start(rs: dict) -> str:
    if rs["start_wafer"] is None:
        return "2장 미만"
    return rs["start_wafer"] + (f"({rs['note']})" if rs["note"] else "")


def table_row(name: str, m: dict) -> str:
    nb, jd, dc = m["neighbor"], m["judgement"], m["docs"]
    if nb["status"] == "ok":
        cells = [f"{nb['n_previous_found']} (n={nb['n_requested']})",
                 " / ".join(_repeat(nb["repeat_positions"][k]) for k in METRICS),
                 " / ".join(str(nb["consecutive_rise_count"][k]) for k in METRICS),
                 " / ".join(_start(nb["rise_start"][k]) for k in METRICS)]
    else:
        cells = [nb["status"]] * 4
    cells.insert(3, str(jd["equipment_warning"]) if jd["status"] == "ok" else jd["status"])
    if dc["status"] == "ok":
        cells += [", ".join(dc["retrieved"]) or "없음",
                  f"{len(dc['overlap'])}/{len(dc['allowed'])} ({', '.join(dc['overlap']) or '없음'})"]
    else:
        cells += [dc["status"]] * 2
    return f"| {name} | " + " | ".join(cells) + " |"


HEADER = ("| 구분 | ① 조회한 직전 웨이퍼 수 | ② 반복 이탈 위치(두께 / 면저항) | ② 연속 상승 장수(두께 / 면저항) | "
          "② 장비 경고 | ③ 연속 상승 시작 웨이퍼(두께 / 면저항) | ④ 검색된 문서 | ④ 허용 문서와 겹침 |")


def write_md(res: dict, path: Path) -> None:
    ev = res["input_evidence"]
    L = ["# 고정 절차 비교(평가 보강)", "", f"> {res['note']}", "",
         f"- 생성 시각: {res['created_at']}", "- 절차·지표·제외 기준: README '평가 보강: 고정 절차 비교(사전 고정, 2026-12-11)' 절",
         "", "## 입력 동일성", "",
         f"- 매니페스트: {ev['manifest']}",
         "- 시나리오별 웨이퍼(매니페스트 / score_eval.SCENARIO_WAFERS): "
         + ", ".join(f"{s} {ev['scenario_wafers_manifest'][s]} / {ev['scenario_wafers_score_eval'][s]}" for s in SCENARIOS),
         "- 비교한 실행: " + ", ".join(", ".join(v) for v in ev["runs_compared"].values()),
         f"- 가상 샘플 CSV {ev['sample_csv']['path']} sha256: {ev['sample_csv']['sha256']}",
         f"- 기준 파일 {ev['criteria_json']['path']} sha256: {ev['criteria_json']['sha256']}",
         f"- 동결 해시 확인({ev['frozen_check']['frozen_file']}): {ev['frozen_check']['text']}",
         f"- 사전 고정 커밋: {ev['precommit']['hash'] or '확인하지 않음'} \"{ev['precommit']['subject']}\"",
         "", "## 고정 절차", ""]
    L += [f"- {s}" for s in res["procedure"]["steps"]]
    L += ["- --reason \"고정 절차 N단계\", 시나리오마다 1회, 오류 시 재시도 없음", "",
          "## 표 읽는 법", "",
          "- ①: get_neighbor_trend 결과 n_previous_found. 괄호는 그 호출의 n",
          "- ②: 같은 결과의 repeat_positions, consecutive_rise_count, get_judgement 결과 equipment_warning",
          f"- ③: 연속 상승 2장 이상일 때 그 구간의 첫 장. 그 장이 조회 범위의 첫 장이면 \"{OUT_OF_RANGE}\"",
          "- ④: search_process_docs 결과 문서 번호(여러 번 검색했으면 합집합)와 score_eval.ALLOWED_CITATIONS 의 겹침(겹친 수/허용 수)",
          "- 에이전트가 get_neighbor_trend 를 여러 번 불렀으면 n_previous_found 가 가장 큰 호출을 썼다", ""]
    for s in SCENARIOS:
        sc = res["scenarios"][s]
        L += [f"## 시나리오 {s} ({sc['wafer_id']})", "", HEADER, "|---" * 8 + "|",
              table_row("고정 절차", sc["fixed"]["metrics"])]
        L += [table_row(a["label"], a["metrics"]) for a in sc["agents"]]
        L.append("")
        errs = [f"{x['order']}단계 {x['tool']}: {x.get('error')}" for x in sc["fixed"]["steps"] if x["is_error"]]
        L.append("- 고정 절차 도구 오류: " + ("; ".join(errs) if errs else "없음"))
        L.append(f"- 고정 절차 도구 호출 {len(sc['fixed']['steps'])}회")
        for a in sc["agents"]:
            nb = a["metrics"]["neighbor"]
            extra = (f", get_neighbor_trend {nb['n_trend_calls']}회(표에 쓴 호출: 전체 호출 순서 {nb['used_call_order']}번)"
                     if nb["status"] == "ok" else "")
            L.append(f"- {a['label']}: 도구 호출 {a['n_tool_calls']}회{extra}, "
                     f"검색 {a['metrics']['docs'].get('n_search_calls', 0)}회")
        fx = sc["fixed"]["metrics"]["neighbor"]
        if fx["status"] == "ok":
            L.append(f"- 고정 절차 조회 범위(시간순, 마지막이 대상): {', '.join(fx['range_wafers'])}")
        L.append("")
    path.write_text("\n".join(L), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="고정 절차 비교 (outputs/compare_fixed_procedure.json, .md)")
    ap.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    a = ap.parse_args(argv)
    try:
        res = build(a.manifest)
    except (CheckError, rev.EvalError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    OUT_JSON.write_text(json.dumps(pc.jsonable(res), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(res, OUT_MD)
    print(res["input_evidence"]["frozen_check"]["text"])
    for s in SCENARIOS:
        sc = res["scenarios"][s]
        print(f"{s} {sc['wafer_id']}: 고정 절차 {sc['fixed']['metrics']['neighbor'].get('n_previous_found')}장 조회, "
              f"에이전트 " + ", ".join(f"{x['label']} {x['metrics']['neighbor'].get('n_previous_found')}장"
                                     for x in sc["agents"]))
    print(f"-> {OUT_JSON}, {OUT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
