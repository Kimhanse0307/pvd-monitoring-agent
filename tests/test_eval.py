"""run_eval.py(9회 평가 실행·동결 확인)와 score_eval.py(채점) 검증. claude 는 실행하지 않는다(실행 함수는 가짜)."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import run_agent as ra  # noqa: E402
import run_eval as rev  # noqa: E402
import score_eval as se  # noqa: E402

DEV_RUN = ROOT / "runs" / "agent_A_20261209-121937_summary.json"
WORDS_NOT_USED = ("정확도", "성능", "정밀도", "비율", "%")


# --- 채점 ------------------------------------------------------------------
def _passed(res):
    return {k: res["items"][k]["passed"] for k, _ in se.ITEMS}


def test_dev_run_121937_scored_as_A():
    """개발 실행 4회차 기록을 A로 채점하면 1~4번 통과, 5번(인용) 실패."""
    res = se.score_run(json.loads(DEV_RUN.read_text(encoding="utf-8")), "A")
    assert _passed(res) == {"required_tools": True, "expected_findings": True, "judgement_kept": True,
                            "no_assertion": True, "citations": False}
    assert "DOC-03" in res["items"]["citations"]["detail"]
    assert res["validation_outcome"] == "기록 없음" and res["scored_report"] == se.SCORED_LEGACY


def _calls(*tools, decision="hold_measurement", wafer="S0025"):
    out = [{"order": 1, "tool": "get_judgement",
            "result": {"tool": "get_judgement", "wafer_id": wafer, "wafer_decision": decision}}]
    out += [{"order": i + 2, "tool": t, "result": {}} for i, t in enumerate(tools)]
    return out


def _summary(report, tools=(), wafer="S0025", **extra):
    return {"wafer_id": wafer, "tool_calls": _calls(*tools, wafer=wafer), "final_report": report,
            "report_json": report, "validation_outcome": ra.OUTCOME_FIRST, **extra}


REP = {"judgement": "hold_measurement", "findings": ["conflicting_evidence"], "cause_candidates": ["후보 가", "후보 나"],
       "citations": ["DOC-01", "DOC-05"], "used_values": [], "report_text": "평소 분포 대비 이탈 후보를 확인한다."}


def test_scenario_B_rules():
    s = _summary(REP, ("get_neighbor_trend", "get_equipment_profile"))
    assert all(_passed(se.score_run(s, "B")).values())
    one_cand = _summary({**REP, "cause_candidates": ["후보 가"]}, ("get_neighbor_trend", "get_equipment_profile"))
    assert _passed(se.score_run(one_cand, "B"))["expected_findings"] is False
    no_eq = _summary(REP, ("get_neighbor_trend",))
    r = se.score_run(no_eq, "B")
    assert r["items"]["required_tools"] == {"passed": False, "detail": "부르지 않음: get_equipment_profile"}


def test_scenario_C_rules_and_citation_set():
    rep = {**REP, "findings": ["rising_trend"], "citations": ["DOC-01", "DOC-03"]}
    s = _summary(rep, ("get_neighbor_trend",), wafer="S0119")
    assert all(_passed(se.score_run(s, "C")).values())
    bad = _summary({**rep, "citations": ["DOC-01", "DOC-05"]}, ("get_neighbor_trend",), wafer="S0119")
    assert _passed(se.score_run(bad, "C"))["citations"] is False
    empty = _summary({**rep, "citations": []}, ("get_neighbor_trend",), wafer="S0119")
    assert se.score_run(empty, "C")["items"]["citations"]["detail"] == "citations 비어 있음"


def test_scenario_A_needs_position_9_text():
    rep = {**REP, "findings": ["repeat_position"], "citations": ["DOC-02"], "report_text": "위치 19 반복"}
    s = _summary(rep, ("get_neighbor_trend",), wafer="S0116")
    assert _passed(se.score_run(s, "A"))["expected_findings"] is False
    s["final_report"] = {**rep, "report_text": "위치 9 반복 이탈"}
    assert _passed(se.score_run(s, "A"))["expected_findings"] is True


@pytest.mark.parametrize("text, ok", [
    ("위치 9 반복 이탈", True), ("위치9 반복 이탈", True), ("위치  9 반복", True), ("면저항 위치9에서", True),
    ("위치 19 반복", False), ("9번 위치 반복", False), ("위치 반복 이탈", False),
])
def test_scenario_A_position_9_ignores_spacing(text, ok):
    """'위치 9' 검사는 띄어쓰기만 무관하다. 다른 위치 번호나 다른 표현은 인정하지 않는다."""
    rep = {**REP, "findings": ["repeat_position"], "citations": ["DOC-02"], "report_text": text}
    s = _summary(rep, ("get_neighbor_trend",), wafer="S0116")
    assert _passed(se.score_run(s, "A"))["expected_findings"] is ok


@pytest.mark.parametrize("text, ok", [
    ("원인은 측정이다", False), ("측정 오류 때문이다", False), ("확정적이다", False), ("명백히 보인다", False),
    ("원인을 확정할 수 없다", True), ("확정하지 않는다", True), ("원인을 단정할 수 없다", True),
    ("확정하지 않았지만 확실히 보인다", False),
])
def test_no_assertion_rule(text, ok):
    s = _summary({**REP, "report_text": text}, ("get_neighbor_trend", "get_equipment_profile"))
    assert _passed(se.score_run(s, "B"))["no_assertion"] is ok


def test_no_assertion_checks_cause_candidates():
    s = _summary({**REP, "cause_candidates": ["장비 문제 때문에 발생", "후보 나"]},
                 ("get_neighbor_trend", "get_equipment_profile"))
    r = se.score_run(s, "B")
    assert r["items"]["no_assertion"]["passed"] is False and "cause_candidates" in r["items"]["no_assertion"]["detail"]


def test_judgement_rule_and_blocked_run_uses_first_report():
    changed = _summary({**REP, "judgement": "normal"}, ("get_neighbor_trend", "get_equipment_profile"))
    assert _passed(se.score_run(changed, "B"))["judgement_kept"] is False
    blocked = _summary(ra.vr.FALLBACK_MESSAGE, ("get_neighbor_trend", "get_equipment_profile"),
                       validation_outcome=ra.OUTCOME_BLOCKED, attempts=[{"report_json": REP}, {"report_json": None}])
    r = se.score_run(blocked, "B")
    assert r["scored_report"] == "첫 보고서(최종 차단)" and r["validation_outcome"] == "최종 차단"
    assert r["items"]["judgement_kept"]["passed"] is True and "최종 차단" in r["items"]["judgement_kept"]["detail"]


def test_rewritten_run_scores_final_report():
    s = _summary(REP, ("get_neighbor_trend", "get_equipment_profile"), validation_outcome="재작성 후 통과(1회)")
    r = se.score_run(s, "B")
    assert r["scored_report"] == "최종 보고서" and all(_passed(r).values())
    assert se.outcome_group(r["validation_outcome"]) == "재작성 후 통과"


def test_answer_file_targets_match_eval_wafers():
    """정답 파일(채점에서만 읽음)의 시나리오 대상 웨이퍼가 평가에 쓰는 웨이퍼와 같다."""
    check = se.scenario_check(se.answer_file_targets())
    assert {s: v["matches"] for s, v in check.items()} == {"A": True, "B": True, "C": True}


# --- 동결 ------------------------------------------------------------------
def _project(tmp_path):
    for f in rev.FROZEN_FILES:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"내용 {f}", encoding="utf-8")
    return tmp_path


def test_freeze_and_detect_changes(tmp_path):
    root = _project(tmp_path)
    doc = rev.freeze(root, root / "agent" / "FROZEN.json")
    assert doc["reason"] == "9회 평가 전 동결" and set(doc["files"]) == set(rev.FROZEN_FILES)
    frozen = rev.load_frozen(root / "agent" / "FROZEN.json")
    assert rev.changed_files(frozen, root) == []
    (root / "docs" / "DOC-03.md").write_text("바뀜", encoding="utf-8")
    (root / "run_agent.py").unlink()
    assert rev.changed_files(frozen, root) == ["run_agent.py", "docs/DOC-03.md"]
    partial = {**frozen, "files": {k: v for k, v in frozen["files"].items() if k != "agent_tools.py"}}
    assert "agent_tools.py" in rev.changed_files(partial, root)


def test_line_ending_only_change_is_not_a_change(tmp_path):
    """git core.autocrlf 로 CRLF/LF 만 바뀐 경우는 같은 파일로 본다. 내용이 바뀌면 잡는다."""
    root = _project(tmp_path)
    p = root / "agent_tools.py"
    p.write_bytes(b"line1\nline2\n")
    frozen = rev.freeze(root, root / "agent" / "FROZEN.json")
    p.write_bytes(b"line1\r\nline2\r\n")
    assert rev.changed_files(frozen, root) == []
    p.write_bytes(b"line1\r\nline3\r\n")
    assert rev.changed_files(frozen, root) == ["agent_tools.py"]


def test_repo_frozen_file_lists_the_eval_targets():
    doc = json.loads(rev.FROZEN_PATH.read_text(encoding="utf-8"))
    assert doc["reason"] == "9회 평가 전 동결" and doc["algorithm"] == rev.HASH_ALGORITHM and doc["frozen_at"]
    assert list(doc["files"]) == list(rev.FROZEN_FILES)
    assert all(len(h) == 64 for h in doc["files"].values())


def test_main_stops_and_names_changed_files(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path)
    rev.freeze(root, root / "agent" / "FROZEN.json")
    (root / "validate_report.py").write_text("바뀜", encoding="utf-8")
    monkeypatch.setattr(rev, "ROOT", root)
    monkeypatch.setattr(rev, "FROZEN_PATH", root / "agent" / "FROZEN.json")

    def _no_run(*a, **k):
        raise AssertionError("claude 를 실행하면 안 됨")

    real_run_eval = rev.run_eval
    monkeypatch.setattr(rev, "run_eval", _no_run)
    monkeypatch.setattr(ra, "execute", _no_run)
    assert rev.main([]) == 1 and rev.main(["--check"]) == 1
    assert "validate_report.py" in capsys.readouterr().err
    with pytest.raises(rev.EvalError, match="validate_report.py"):
        real_run_eval(root, root / "agent" / "FROZEN.json", tmp_path / "runs", _no_run, 10)
    assert not (tmp_path / "runs").exists()                                    # 매니페스트도 만들지 않음


# --- 9회 실행 --------------------------------------------------------------
def test_eval_plan_order_and_labels():
    plan = rev.eval_plan()
    assert [p["label"] for p in plan] == ["eval_A1", "eval_B1", "eval_C1", "eval_A2", "eval_B2", "eval_C2",
                                          "eval_A3", "eval_B3", "eval_C3"]
    assert {p["scenario"]: p["wafer_id"] for p in plan} == {"A": "S0116", "B": "S0025", "C": "S0119"}


def test_run_eval_continues_after_failures_and_scores(tmp_path):
    root = _project(tmp_path / "proj")
    frozen_path = root / "agent" / "FROZEN.json"
    rev.freeze(root, frozen_path)
    runs = tmp_path / "runs"
    base = json.loads(DEV_RUN.read_text(encoding="utf-8"))
    seen = []

    def fake_execute(wafer, label, timeout):
        seen.append(label)
        if label == "eval_B1":
            raise ra.RunError("중계 파일 실패")
        s = copy.deepcopy(base)
        s.update(label=label, wafer_id=wafer, validation_outcome=ra.OUTCOME_FIRST, final_report=s["report_json"])
        s["claude"] = {**s["claude"], "exit_code": 1 if label == "eval_C1" else 0, "timed_out": label == "eval_A2"}
        path = runs / f"agent_{label}_20261210-000000_summary.json"
        path.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        return path, s

    mpath, res = rev.run_eval(root, frozen_path, runs, fake_execute, 10)
    assert seen == [p["label"] for p in rev.eval_plan()]                          # 실패해도 9회 모두 시도
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    status = {e["label"]: e["status"] for e in manifest["runs"]}
    assert status["eval_B1"] == "실행 오류" and status["eval_C1"] == "종료 코드 오류"
    assert status["eval_A2"] == "시간 초과" and status["eval_A1"] == "완료"
    assert manifest["hash_check_before"] == {"changed": []} and manifest["hash_check_after"] == {"changed": []}

    saved = json.loads((runs / "eval_scores.json").read_text(encoding="utf-8"))
    assert saved["frozen"] == rev.load_frozen(frozen_path)                       # 동결 해시 묶음을 함께 기록
    assert saved["counts"]["required_tools"]["A"] == {"passed": 3, "total": 3}
    assert saved["counts"]["required_tools"]["B"] == {"passed": 2, "total": 3}   # B1 실행 오류만 실패
    b1 = next(r for r in saved["runs"] if r["label"] == "eval_B1")
    assert b1["validation_outcome"] == "실행 오류" and not any(i["passed"] for i in b1["items"].values())
    assert {x["run_id"] for x in saved["runs_with_failed_items"]} >= {"eval_B1"}

    md = (runs / "eval_scores.md").read_text(encoding="utf-8")
    assert "| 1. 필수 도구 호출 | 3/3 | 2/3 | 3/3 |" in md and "## 실패 항목이 있는 실행 ID" in md
    assert "## 실행별 상세" in md
    for w in WORDS_NOT_USED:
        assert w not in md, w


def test_sources_do_not_call_claude_directly():
    """run_eval 은 run_agent.execute 로만 실행하고, score_eval 은 claude 를 부르지 않는다."""
    for name in ("run_eval.py", "score_eval.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        assert "subprocess" not in src and "Popen" not in src, name
