"""scripts/rewrite_live_demo.py 검증. claude 는 실행하지 않는다.

claude 실행부(Popen)만 가짜로 바꾸고 run_agent.run_once 의 재작성 루프는 그대로 쓴다. 기록과 동결 파일은 pytest 임시 폴더에 만든다.
"""
import io
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import app_logic as al  # noqa: E402
import rewrite_live_demo as rld  # noqa: E402
import run_agent as ra  # noqa: E402
import run_eval as rev  # noqa: E402
import score_eval as se  # noqa: E402
import validate_report as vr  # noqa: E402

WAFER = rld.WAFER
B_THICK = 0.397552873845818
JUDGEMENT_OUT = {"tool": "get_judgement", "wafer_id": WAFER, "wafer_decision": "hold_measurement",
                 "metrics": {"thickness": {"decision": "normal", "B": B_THICK}}}
REPORT = {"judgement": "hold_measurement", "findings": ["single_outlier"], "review_priority": "high",
          "cause_candidates": ["측정 과정 문제 후보", "장비 쪽 국부 변동 후보"], "citations": ["DOC-02"],
          "used_values": [{"value": B_THICK, "tool": "get_judgement"}],
          "report_text": "두께는 B 0.3976으로 평소 분포 대비 이탈이 없습니다. 확인 항목을 제안합니다."}
NO_FLOAT_REPORT = {**REPORT, "used_values": [], "report_text": "확인 항목을 제안합니다."}


# --- 가짜 claude (stream-json) -------------------------------------------------
def _assistant(blocks, mid):
    return {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": blocks}}


def _block(report):
    return "<REPORT_JSON>\n" + json.dumps(report, ensure_ascii=False) + "\n</REPORT_JSON>"


def _final(report):
    return {"type": "result", "subtype": "success", "is_error": False, "num_turns": 3, "duration_ms": 10,
            "result": "보고서다.\n" + _block(report)}


INIT = {"type": "system", "subtype": "init", "session_id": "sess-demo", "model": "test-model",
        "permissionMode": "dontAsk", "tools": ["Bash", "PowerShell"]}


def first_events(report=REPORT):
    cmd = f'python agent_tools.py get_judgement --wafer {WAFER} --reason "판정과 B 값 확인"'
    return [INIT,
            _assistant([{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": cmd}}], "m1"),
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": json.dumps(JUDGEMENT_OUT, ensure_ascii=False),
                 "is_error": False}]}},
            _assistant([{"type": "text", "text": "보고서다.\n" + _block(report)}], "m2"),
            _final(report)]


def resume_events(report=REPORT):
    return [INIT, _assistant([{"type": "text", "text": "고친 보고서다.\n" + _block(report)}], "m3"), _final(report)]


class SeqPopen:
    calls, payloads = [], []

    def __init__(self, cmd, **kw):
        SeqPopen.calls.append(cmd)
        self.stdout = io.BytesIO(SeqPopen.payloads.pop(0))
        self.stderr = io.BytesIO(b"")

    def wait(self):
        return 0

    def kill(self):
        pass


def fake_execute(tmp_path, event_lists, during=None):
    """run_agent.execute 대신: 실행 폴더를 임시로 만들고 진짜 run_once 를 가짜 claude 로 돌린다."""
    SeqPopen.calls = []
    SeqPopen.payloads = ["".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ev).encode("utf-8")
                         for ev in event_lists]
    calls = []

    def execute(wafer, label, timeout, runs_dir):
        calls.append((wafer, label))
        sandbox = tmp_path / "sandbox"
        _, settings = ra.prepare_sandbox(sandbox)
        if during:
            during()
        return ra.run_once(wafer, label, claude="FAKE", cwd=sandbox, settings_path=settings,
                           context_isolation={"cwd": str(sandbox), "claude_md_found": []}, runs_dir=runs_dir,
                           timeout=timeout, popen=SeqPopen, now=datetime(2026, 12, 9, 16, 0, 0).astimezone(),
                           isolation_check=lambda: {"claude_md_found": []})
    execute.calls = calls
    return execute


@pytest.fixture
def frozen_root(tmp_path):
    """동결 대상과 같은 이름의 가짜 파일과 FROZEN.json 을 둔 임시 프로젝트."""
    root = tmp_path / "proj"
    for f in rev.FROZEN_FILES:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text(f"# {f}\n", encoding="utf-8")
    rev.freeze(root, root / "agent" / "FROZEN.json")
    return root


def _demo(tmp_path, frozen_root, event_lists, during=None):
    runs = tmp_path / "runs"
    execute = fake_execute(tmp_path, event_lists, during)
    path, doc = rld.run_demo(execute=execute, root=frozen_root, frozen_path=frozen_root / "agent" / "FROZEN.json",
                             runs_dir=runs, timeout=30)
    return path, doc, execute


# --- 주입 → 1차 차단 → 재작성 통과 ------------------------------------------------
def test_inject_then_blocked_then_rewrite_passes(tmp_path, frozen_root):
    path, doc, execute = _demo(tmp_path, frozen_root, [first_events(), resume_events()])
    assert execute.calls == [(WAFER, "rewrite_demo_A")]
    assert path.name == "agent_rewrite_demo_A_20261209-160000_summary.json"
    assert json.loads(path.read_text(encoding="utf-8")) == doc                 # 더한 필드까지 저장됨

    a1, a2 = doc["attempts"]
    assert a1["validation"]["passed"] is False
    assert [(m["kind"], m["text_value"]) for m in a1["validation"]["mismatches"]] == [("report_number", "0.4776")]
    assert "0.4776" in a1["report_json"]["report_text"] and "0.3976" not in a1["report_json"]["report_text"]
    lines = (path.parent / doc["raw_jsonl"]).read_text(encoding="utf-8").splitlines()
    first_raw = "\n".join(lines[a1["jsonl_lines"][0] - 1:a1["jsonl_lines"][1]])
    assert "0.3976" in first_raw and "0.4776" not in first_raw                   # 에이전트가 낸 원문(jsonl)은 그대로
    assert "보고서 값 0.4776" in a2["message"] and a2["message"].startswith("검증기가 보고서의 수치 불일치를 찾았습니다")
    assert "--resume" in SeqPopen.calls[1] and "sess-demo" in SeqPopen.calls[1]
    assert a2["validation"] == {"passed": True, "mismatches": []}
    assert doc["validation_outcome"] == "재작성 후 통과(1회)" and doc["final_report"] == REPORT

    inj = doc["injected"]
    assert inj == {"applied": True, "attempt": 1, "injected_text_value": "0.4776", "original_text_value": "0.3976",
                   "original_value": B_THICK, "tool": "get_judgement", "call_order": 1,
                   "field_path": "metrics.thickness.B", "report_text_offset": REPORT["report_text"].index("0.3976"),
                   "original_report_validation": {"passed": True, "mismatches": []}}
    assert doc["note"] == ("검증기 재작성 루프 시연. 첫 보고서의 오류는 스크립트가 일부러 넣은 것이며 에이전트가 만든 것이 "
                           "아님. 9회 평가에 포함하지 않음")
    assert doc["frozen_hash_check"]["before_run"] == {"changed": []}
    assert doc["frozen_hash_check"]["after_run"] == {"changed": []}
    assert ra.vr is vr                                                          # 끝나면 검증기 자리를 되돌림


def test_injection_happens_only_before_first_validation():
    injector = rld.FirstReportInjector()
    calls = [{"order": 1, "tool": "get_judgement", "result": JUDGEMENT_OUT}]
    r1, r2 = json.loads(json.dumps(REPORT)), json.loads(json.dumps(REPORT))
    assert injector.validate_report(r1, calls)["passed"] is False
    assert injector.validate_report(r2, calls)["passed"] is True and r2 == REPORT
    assert injector.FALLBACK_MESSAGE == vr.FALLBACK_MESSAGE                    # 나머지 속성은 그대로


def test_validator_slot_restored_on_error():
    with pytest.raises(RuntimeError):
        with rld.injecting() as inj:
            assert ra.vr is inj
            raise RuntimeError("x")
    assert ra.vr is vr


def test_records_when_nothing_to_inject(tmp_path, frozen_root):
    _, doc, _ = _demo(tmp_path, frozen_root, [first_events(NO_FLOAT_REPORT)])
    assert doc["injected"]["applied"] is False and "used_values" in doc["injected"]["reason"]
    assert doc["validation_outcome"] == "1차 통과" and len(doc["attempts"]) == 1


# --- 동결 해시 ----------------------------------------------------------------
def test_refuses_when_frozen_hash_differs(tmp_path, frozen_root):
    (frozen_root / "run_agent.py").write_text("# 바뀜\n", encoding="utf-8")
    execute = fake_execute(tmp_path, [first_events()])
    with pytest.raises(rld.DemoError, match="run_agent.py"):
        rld.run_demo(execute=execute, root=frozen_root, frozen_path=frozen_root / "agent" / "FROZEN.json",
                     runs_dir=tmp_path / "runs")
    assert execute.calls == [] and not (tmp_path / "runs").exists()


def test_records_hash_change_after_run(tmp_path, frozen_root):
    def touch():
        (frozen_root / "docs" / "DOC-01.md").write_text("바뀜\n", encoding="utf-8")
    _, doc, _ = _demo(tmp_path, frozen_root, [first_events(), resume_events()], during=touch)
    assert doc["frozen_hash_check"]["before_run"] == {"changed": []}
    assert doc["frozen_hash_check"]["after_run"] == {"changed": ["docs/DOC-01.md"]}


# --- 9회 평가·화면에서 분리 -------------------------------------------------------
def test_label_prefixes_agree():
    assert rld.LABEL.startswith(se.DEMO_LABEL_PREFIX)
    assert f"agent_{rld.LABEL}_x".startswith(al.DEMO_RUN_PREFIX)
    assert all(not p["label"].startswith(se.DEMO_LABEL_PREFIX) for p in rev.eval_plan())


def test_score_eval_does_not_count_demo_runs(tmp_path, frozen_root):
    path, _, _ = _demo(tmp_path, frozen_root, [first_events(), resume_events()])
    entry = {"scenario": "A", "label": rld.LABEL, "wafer_id": WAFER, "summary": path.name, "status": "완료"}
    targets = {"A": ["S0116"], "B": ["S0025"], "C": ["S0119"]}
    res = se.score_manifest({"runs": [entry]}, path.parent, targets)
    assert res["runs"] == [] and all(c["total"] == 0 for k in res["counts"] for c in res["counts"][k].values())
    assert res["excluded_runs"] == [{"run_id": path.name[:-len("_summary.json")], "reason": se.EXCLUDED_DEMO_REASON}]
    assert al.eval_scorecard(res)["n_runs"] == 0                               # 화면 1 영역 C 도 세지 않음
    se.write_md(res, tmp_path / "scores.md")
    assert "채점에서 뺀 기록" in (tmp_path / "scores.md").read_text(encoding="utf-8")


def test_demo_run_listed_separately_on_screen_3(tmp_path, frozen_root):
    path, _, _ = _demo(tmp_path, frozen_root, [first_events(), resume_events()])
    for name in ("agent_A_20000101-000000", "agent_eval_A1_20000101-000000"):
        (path.parent / f"{name}_summary.json").write_text("{}", encoding="utf-8")
    runs = al.list_runs(path.parent)
    assert [r["kind"] for r in runs] == [al.RUN_KIND_DEV, al.RUN_KIND_EVAL, al.RUN_KIND_DEMO]
    assert al.run_option_label(runs[-1]).startswith("시연(주입) · agent_rewrite_demo_A_")
    h = al.run_header(al.load_run(path), runs[-1]["run_id"])
    assert h["kind"] == al.RUN_KIND_DEMO and h["demo"]["note"] == rld.NOTE
    assert h["demo"]["change"] == "0.3976 → 0.4776 (도구 get_judgement, 시도 1)"
    assert al.run_header({"wafer_id": WAFER}, "agent_A_x")["demo"] is None


def test_script_does_not_start_processes_itself():
    src = (ROOT / "scripts" / "rewrite_live_demo.py").read_text(encoding="utf-8")
    assert "subprocess" not in src and "sample_truth" not in src
