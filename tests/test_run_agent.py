"""run_agent.py 검증. claude 는 실행하지 않는다(직접 만든 짧은 stream-json 예시와 가짜 프로세스만 씀)."""
import io
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import run_agent as ra  # noqa: E402

WAFER = "W-TEST"
GUARD_SCRIPT = ROOT / "agent" / "tool_guard.py"
SYSTEM_PROMPT = ROOT / "agent" / "system_prompt.md"
FINDING_TAGS = ("repeat_position", "conflicting_evidence", "rising_trend", "single_outlier", "edge_pattern",
                "equipment_warning_active", "insufficient_data", "none")
TOOLS = ("get_judgement", "get_neighbor_trend", "get_equipment_profile", "get_position_pattern",
         "search_process_docs")

JUDGEMENT_OUT = {"tool": "get_judgement", "wafer_id": WAFER, "wafer_decision": "hold_measurement",
                 "metrics": {"resistance": {"decision": "hold_measurement", "B": 0.91}}}
NEIGHBOR_OUT = {"tool": "get_neighbor_trend", "wafer_id": WAFER, "repeat_positions": {"resistance": [9]}}
REPORT = {"judgement": "hold_measurement", "findings": ["repeat_position"], "review_priority": "high",
          "cause_candidates": ["측정 위치 반복 이탈 후보"], "citations": ["DOC-02"],
          "used_values": [{"value": 0.91, "tool": "get_judgement"}], "report_text": "확인 항목을 제안한다."}


def _assistant(*blocks, mid=None):
    msg = {"role": "assistant", "content": list(blocks)}
    if mid is not None:
        msg["id"] = mid
    return {"type": "assistant", "message": msg}


def _text(t):
    return {"type": "text", "text": t}


def _use(tid, name, command):
    return {"type": "tool_use", "id": tid, "name": name, "input": {"command": command, "description": "x"}}


def _result(tid, content, is_error=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}]}}


INIT = {"type": "system", "subtype": "init", "session_id": "sess-1", "model": "test-model",
        "permissionMode": "dontAsk", "tools": ["Bash", "PowerShell"]}
REASONS = ["첫 호출, 판정 확인.", "면저항 보류라 같은 장비 이웃 확인", "문서 근거·재측정 여부 확인."]


def _final(report_block):
    return {"type": "result", "subtype": "success", "is_error": False, "num_turns": 6, "duration_ms": 1234,
            "total_cost_usd": 0.01, "permission_denials": [], "result": "보고서다.\n" + report_block}


def make_events(report_block: str):
    """현재 형식: 모든 도구 호출에 --reason. claude 처럼 한 메시지(m2)를 이벤트 두 개로 나눠 두 호출을 한꺼번에 부른다."""
    return [
        INIT,
        _assistant(_text("조사를 시작한다."),
                   _use("t1", "Bash", f'python agent_tools.py get_judgement --wafer {WAFER} --reason "{REASONS[0]}"'),
                   mid="m1"),
        _result("t1", json.dumps(JUDGEMENT_OUT, ensure_ascii=False)),
        _assistant(_use("t2", "PowerShell", f"python agent_tools.py get_neighbor_trend --wafer {WAFER} --n 5 "
                                            f"--reason '{REASONS[1]}'"), mid="m2"),
        _assistant(_use("t3", "Bash", 'python agent_tools.py search_process_docs --query "재측정 필요" --k 2 '
                                      f'--reason "{REASONS[2]}"'), mid="m2"),
        _result("t2", [{"type": "text", "text": json.dumps(NEIGHBOR_OUT, ensure_ascii=False)}]),
        _result("t3", 'Exit code 1\n{"error": "인자 오류"}', is_error=True),
        _assistant(_use("t4", "Bash", "cat samples/other.csv"), mid="m3"),
        _result("t4", "차단: python agent_tools.py <도구> 형식이 아님.", is_error=True),
        _assistant(_text("보고서다.\n" + report_block), mid="m4"),
        _final(report_block),
    ]


def make_old_events(report_block: str):
    """예전 형식(--reason 도입 전): 이유는 본문 텍스트의 [SELECT_REASON] 줄, 명령에 --reason 없음, 메시지 ID 없음."""
    return [
        INIT,
        _assistant(_text("조사를 시작한다.\n[SELECT_REASON] get_judgement: 첫 호출은 판정 확인"),
                   _use("t1", "Bash", f"python agent_tools.py get_judgement --wafer {WAFER}")),
        _result("t1", json.dumps(JUDGEMENT_OUT, ensure_ascii=False)),
        _assistant(_text("**[SELECT_REASON] get_neighbor_trend: 같은 장비 이웃 확인**"),
                   _use("t2", "PowerShell", f"python agent_tools.py get_neighbor_trend --wafer {WAFER} --n 5")),
        _result("t2", [{"type": "text", "text": json.dumps(NEIGHBOR_OUT, ensure_ascii=False)}]),
        _assistant(_text("보고서다.\n" + report_block)),
        _final(report_block),
    ]


def to_lines(events, extra=("not json",)):
    return [json.dumps(e, ensure_ascii=False) + "\n" for e in events] + [x + "\n" for x in extra]


def report_block(obj=REPORT):
    return "<REPORT_JSON>\n" + json.dumps(obj, ensure_ascii=False, indent=2) + "\n</REPORT_JSON>"


@pytest.fixture()
def summary():
    return ra.summarize_lines(to_lines(make_events(report_block())), WAFER)


# --- 도구 호출 -------------------------------------------------------------
def test_tool_calls_in_order(summary):
    calls = summary["tool_calls"]
    assert [c["order"] for c in calls] == [1, 2, 3, 4]
    assert [c["tool"] for c in calls] == ["get_judgement", "get_neighbor_trend", "search_process_docs", None]
    assert [c["shell_tool"] for c in calls] == ["Bash", "PowerShell", "Bash", "Bash"]
    assert calls[0]["args"] == {"--wafer": WAFER, "--reason": REASONS[0]}
    assert calls[1]["args"] == {"--wafer": WAFER, "--n": "5", "--reason": REASONS[1]}
    assert calls[2]["args"] == {"--query": "재측정 필요", "--k": "2", "--reason": REASONS[2]}


def test_tool_results_parsed(summary):
    calls = summary["tool_calls"]
    assert calls[0]["result"] == JUDGEMENT_OUT and calls[0]["is_error"] is False
    assert calls[1]["result"] == NEIGHBOR_OUT                      # content 가 text 블록 목록인 경우
    assert calls[2]["result"] == {"error": "인자 오류"} and calls[2]["is_error"] is True  # 앞에 글이 붙은 경우
    assert calls[3]["result"] is None and "차단" in calls[3]["result_raw"]


def test_policy_flags_non_tool_command(summary):
    calls = summary["tool_calls"]
    assert [c["allowed_command"] for c in calls] == [True, True, True, False]
    assert calls[3]["command"] == "cat samples/other.csv" and calls[3]["policy_reason"]
    assert summary["checks"]["all_commands_allowed"] is False
    assert summary["checks"]["first_call_is_get_judgement"] is True
    assert summary["unparsed_lines"] == 1


def test_non_shell_tool_is_flagged():
    events = [_assistant(_use("r1", "Read", "x"))]
    calls = ra.summarize_events(events, WAFER)["tool_calls"]
    assert calls[0]["allowed_command"] is False and calls[0]["tool"] is None


def test_batch_id_marks_calls_in_same_message(summary):
    """같은 assistant 메시지(ID)에서 한꺼번에 부른 호출은 batch_id 가 같다. 이벤트가 나뉘어 있어도 메시지 ID 로 묶는다."""
    assert [c["batch_id"] for c in summary["tool_calls"]] == ["m1", "m2", "m2", "m3"]


# --- [SELECT_REASON]: 각 호출의 --reason 에서 만든다 -----------------------
def test_select_reasons_from_reason_argument(summary):
    assert summary["select_reasons"] == [
        f"[SELECT_REASON] get_judgement: {REASONS[0]}",
        f"[SELECT_REASON] get_neighbor_trend: {REASONS[1]}",
        f"[SELECT_REASON] search_process_docs: {REASONS[2]}",
    ]
    assert [c["reason"] for c in summary["tool_calls"]] == [*REASONS, None]
    assert summary["checks"]["select_reason_before_every_call"] is False   # 마지막 호출에 --reason 없음


def test_select_reason_check_true_when_every_call_has_reason():
    events = [e for e in make_events(report_block()) if not _mentions(e, "t4")]
    s = ra.summarize_events(events, WAFER)
    assert s["checks"]["select_reason_before_every_call"] is True
    assert s["checks"]["all_commands_allowed"] is True


def _mentions(event, tid):
    content = (event.get("message") or {}).get("content")
    return isinstance(content, list) and any(
        isinstance(b, dict) and tid in (b.get("id"), b.get("tool_use_id")) for b in content)


@pytest.mark.parametrize("command", [
    'python agent_tools.py get_judgement --wafer W-TEST --reason ""',
    'python agent_tools.py get_judgement --wafer W-TEST --reason "   "',
    "python agent_tools.py get_judgement --wafer W-TEST --reason",
])
def test_empty_reason_does_not_count(command):
    s = ra.summarize_events([_assistant(_use("e1", "Bash", command), mid="m1")], WAFER)
    assert s["tool_calls"][0]["reason"] is None and s["select_reasons"] == []
    assert s["checks"]["select_reason_before_every_call"] is False


def test_old_record_format_still_parses():
    """--reason 이 없던 예전 기록: 깨지지 않고 읽히며, 본문 [SELECT_REASON] 줄은 참고용 필드에 남는다."""
    s = ra.summarize_lines(to_lines(make_old_events(report_block())), WAFER)
    calls = s["tool_calls"]
    assert [c["tool"] for c in calls] == ["get_judgement", "get_neighbor_trend"]
    assert [c["reason"] for c in calls] == [None, None] and [c["batch_id"] for c in calls] == [None, None]
    assert s["select_reasons"] == []
    assert s["select_reason_text_lines"] == ["[SELECT_REASON] get_judgement: 첫 호출은 판정 확인",
                                             "[SELECT_REASON] get_neighbor_trend: 같은 장비 이웃 확인"]
    assert s["checks"]["select_reason_before_every_call"] is False
    assert s["report_json"] == REPORT and s["judgement_check"]["judgement_unchanged"] is True
    json.dumps(s, ensure_ascii=False, allow_nan=False)


EXISTING_RUNS = sorted((ROOT / "runs").glob("agent_*.jsonl"))


@pytest.mark.skipif(not EXISTING_RUNS, reason="runs/ 에 기존 실행 기록이 없음")
@pytest.mark.parametrize("path", EXISTING_RUNS, ids=lambda p: p.name)
def test_existing_run_records_still_parse(path):
    """runs/ 에 남아 있는 실제 실행 기록(커밋하지 않은 로컬 파일)도 예외 없이 요약된다."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    s = ra.summarize_lines(lines, "S0116")
    json.dumps(s, ensure_ascii=False, allow_nan=False)
    assert s["tool_calls"] and all(c["batch_id"] for c in s["tool_calls"])
    for c in s["tool_calls"]:
        has_reason = isinstance((c["args"] or {}).get("--reason"), str) and c["args"]["--reason"].strip()
        assert (c["reason"] is not None) == bool(has_reason)
    assert len(s["select_reasons"]) == sum(c["reason"] is not None for c in s["tool_calls"])


# --- REPORT_JSON / 판정 대조 ------------------------------------------------
def test_report_json_and_judgement_unchanged(summary):
    assert summary["report_json"] == REPORT
    assert summary["report_raw"] is None and summary["report_parse_error"] is None
    jc = summary["judgement_check"]
    assert jc == {"get_judgement": "hold_measurement", "get_judgement_call_order": 1,
                  "report_json": "hold_measurement", "judgement_unchanged": True}


def test_judgement_changed_is_reported():
    s = ra.summarize_lines(to_lines(make_events(report_block({**REPORT, "judgement": "normal"}))), WAFER)
    jc = s["judgement_check"]
    assert jc["get_judgement"] == "hold_measurement" and jc["report_json"] == "normal"
    assert jc["judgement_unchanged"] is False


def test_report_malformed_gives_null_and_raw():
    bad = "<REPORT_JSON>\n{\"judgement\": \"hold_measurement\",, }\n</REPORT_JSON>"
    s = ra.summarize_lines(to_lines(make_events(bad)), WAFER)
    assert s["report_json"] is None
    assert '"judgement": "hold_measurement",,' in s["report_raw"]
    assert s["report_parse_error"].startswith("JSON 해석 실패")
    assert s["judgement_check"]["judgement_unchanged"] is False


def test_report_missing_tag():
    s = ra.summarize_lines(to_lines(make_events("태그 없이 끝냄")), WAFER)
    assert s["report_json"] is None and s["report_parse_error"] == "REPORT_JSON 태그 없음"
    assert "태그 없이 끝냄" in s["report_raw"]


def test_report_code_fence_and_last_block_used():
    first = "<REPORT_JSON>{\"judgement\": \"x\"}</REPORT_JSON>"
    fenced = "<REPORT_JSON>\n```json\n" + json.dumps(REPORT, ensure_ascii=False) + "\n```\n</REPORT_JSON>"
    s = ra.summarize_lines(to_lines(make_events(first + "\n" + fenced)), WAFER)
    assert s["report_json"] == REPORT


def test_summary_is_json_serializable(summary):
    json.dumps(summary, ensure_ascii=False, allow_nan=False)
    assert summary["session"]["permissionMode"] == "dontAsk"
    assert summary["result"]["num_turns"] == 6


# --- 명령 구성 --------------------------------------------------------------
def _values_after(cmd, opt):
    i = cmd.index(opt) + 1
    out = []
    while i < len(cmd) and not cmd[i].startswith("--"):
        out.append(cmd[i])
        i += 1
    return out


def test_build_command_options(tmp_path):
    settings = tmp_path / "guard_settings.json"
    cmd = ra.build_command("CLAUDE", "S0001", settings)
    assert cmd[0] == "CLAUDE"
    assert cmd[1:3] == ["-p", "웨이퍼 S0001의 판정을 조사하고 보고서를 작성해 주세요."]
    assert _values_after(cmd, "--output-format") == ["stream-json"]
    assert "--verbose" in cmd and "--strict-mcp-config" in cmd
    assert _values_after(cmd, "--allowedTools") == ["Bash(python agent_tools.py *)",
                                                    "PowerShell(python agent_tools.py *)"]
    denied = set(_values_after(cmd, "--disallowedTools"))
    assert {"Read", "Write", "Edit", "NotebookEdit", "Glob", "Grep", "WebFetch", "WebSearch"} <= denied
    assert _values_after(cmd, "--tools") == ["Bash,PowerShell"]
    assert _values_after(cmd, "--permission-mode") == ["dontAsk"]
    assert _values_after(cmd, "--max-turns") == ["15"]
    assert Path(_values_after(cmd, "--system-prompt-file")[0]) == SYSTEM_PROMPT
    settings_arg = Path(_values_after(cmd, "--settings")[0])
    assert settings_arg.is_absolute() and settings_arg == settings.resolve()


# --- 기록 파일: 새 파일만 만든다 -------------------------------------------
def test_open_run_files_never_overwrites(tmp_path):
    when = datetime(2026, 12, 9, 10, 0, 0)
    old = tmp_path / "agent_A_20261209-100000.jsonl"
    old.write_bytes(b"old")
    j1, s1, fh1 = ra.open_run_files(tmp_path, "A", when)
    fh1.close()
    j2, s2, fh2 = ra.open_run_files(tmp_path, "A", when)
    fh2.close()
    assert old.read_bytes() == b"old"
    assert j1.name == "agent_A_20261209-100000-2.jsonl" and s1.name == "agent_A_20261209-100000-2_summary.json"
    assert j2.name == "agent_A_20261209-100000-3.jsonl"


class FakePopen:
    """claude 대신 고정된 stream-json 을 내보내는 가짜 프로세스."""
    calls = []
    payload = b""

    def __init__(self, cmd, **kw):
        FakePopen.calls.append((cmd, kw))
        self.stdout = io.BytesIO(FakePopen.payload)
        self.stderr = io.BytesIO("경고 한 줄\n".encode("utf-8"))

    def wait(self):
        return 0

    def kill(self):
        pass


def test_run_once_with_fake_process(tmp_path):
    lines = to_lines(make_events(report_block()))
    FakePopen.payload = "".join(lines).encode("utf-8")
    FakePopen.calls = []
    when = datetime(2026, 12, 9, 11, 22, 33).astimezone()
    sandbox = tmp_path / "sandbox"
    _, settings = ra.prepare_sandbox(sandbox)
    iso = {"cwd": str(sandbox.resolve()), "claude_md_found": []}
    kw = dict(claude="FAKE", cwd=sandbox, settings_path=settings, context_isolation=iso, runs_dir=tmp_path,
              popen=FakePopen, now=when)
    p1, s1 = ra.run_once(WAFER, "A", **kw)
    p2, s2 = ra.run_once(WAFER, "A", **kw)

    assert p1.name == "agent_A_20261209-112233_summary.json"
    assert p2.name == "agent_A_20261209-112233-2_summary.json"
    raw1 = tmp_path / "agent_A_20261209-112233.jsonl"
    assert raw1.read_bytes() == FakePopen.payload                      # 받은 그대로 저장
    saved = json.loads(p1.read_text(encoding="utf-8"))
    assert saved["wafer_id"] == WAFER and saved["label"] == "A"
    assert saved["raw_jsonl"] == raw1.name
    assert saved["judgement_check"]["judgement_unchanged"] is True
    assert saved["claude"]["exit_code"] == 0 and saved["claude"]["timed_out"] is False
    assert "경고 한 줄" in saved["claude"]["stderr_tail"]
    assert isinstance(saved["duration_sec"], float)
    assert [c["tool"] for c in saved["tool_calls"]][:3] == ["get_judgement", "get_neighbor_trend",
                                                           "search_process_docs"]
    assert saved["context_isolation"] == iso
    cmd, popen_kw = FakePopen.calls[0]
    assert cmd[0] == "FAKE" and popen_kw["stdin"] == subprocess.DEVNULL
    assert Path(popen_kw["cwd"]) == sandbox and Path(popen_kw["cwd"]) != ROOT      # 프로젝트 밖에서 실행
    assert Path(cmd[cmd.index("--settings") + 1]) == settings


# --- 검증과 재작성 루프 (가짜 프로세스, claude 는 실행하지 않음) ------------------
BAD_REPORT = {**REPORT, "report_text": "면저항 B 0.95 확인."}                  # 0.95 는 도구 결과에 없음
FIXED_REPORT = {**REPORT, "used_values": [{"value": 0.91, "tool": "get_judgement"},
                                          {"value": 4.0, "tool": "get_position_pattern"}],
                "report_text": "면저항 B 0.91, 측정 오류 의심 기준 |z| 4."}
PATTERN_OUT = {"tool": "get_position_pattern", "wafer_id": WAFER, "z_outlier_threshold": 4.0}


def make_resume_events(report_obj, with_tool=True, init=True):
    """이어간 세션의 stream-json: 도구 한 번(선택) 더 부르고 REPORT_JSON 을 다시 낸다."""
    ev = [INIT] if init else []
    if with_tool:
        ev += [_assistant(_use("r1", "Bash", f'python agent_tools.py get_position_pattern --wafer {WAFER} '
                                             f'--reason "검증 지적 확인"'), mid="m9"),
               _result("r1", json.dumps(PATTERN_OUT, ensure_ascii=False))]
    blk = report_block(report_obj)
    return ev + [_assistant(_text("고친 보고서다.\n" + blk), mid="m10"), _final(blk)]


class SeqPopen:
    """호출마다 다음 stream-json 을 내보내는 가짜 프로세스."""
    calls, payloads = [], []

    def __init__(self, cmd, **kw):
        SeqPopen.calls.append((cmd, kw))
        self.stdout = io.BytesIO(SeqPopen.payloads.pop(0))
        self.stderr = io.BytesIO(b"")

    def wait(self):
        return 0

    def kill(self):
        pass


def _run_seq(tmp_path, event_lists, isolation=None):
    SeqPopen.calls = []
    SeqPopen.payloads = ["".join(to_lines(e, extra=())).encode("utf-8") for e in event_lists]
    sandbox = tmp_path / "sandbox"
    _, settings = ra.prepare_sandbox(sandbox)
    iso = {"cwd": str(sandbox.resolve()), "claude_md_found": []}
    path, s = ra.run_once(WAFER, "L", claude="FAKE", cwd=sandbox, settings_path=settings, context_isolation=iso,
                          runs_dir=tmp_path, popen=SeqPopen, now=datetime(2026, 12, 9, 15, 0, 0).astimezone(),
                          isolation_check=isolation or (lambda: {"claude_md_found": []}))
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(json.dumps(s, ensure_ascii=False))
    return s


def test_loop_first_attempt_passes(tmp_path):
    s = _run_seq(tmp_path, [make_events(report_block())])
    assert s["validation_outcome"] == "1차 통과" and s["rewrite_count"] == 0
    assert len(SeqPopen.calls) == 1 and len(s["attempts"]) == 1
    assert s["final_report"] == REPORT and s["attempts"][0]["validation"] == {"passed": True, "mismatches": []}
    assert {c["attempt"] for c in s["tool_calls"]} == {1}
    assert s["attempts"][0]["message"] == ra.USER_MESSAGE.format(wafer=WAFER)


def test_loop_rewrite_once_then_passes(tmp_path):
    s = _run_seq(tmp_path, [make_events(report_block(BAD_REPORT)), make_resume_events(FIXED_REPORT)])
    assert s["validation_outcome"] == "재작성 후 통과(1회)" and s["rewrite_count"] == 1
    a1, a2 = s["attempts"]
    assert a1["report_json"] == BAD_REPORT and a1["validation"]["passed"] is False
    assert [(m["kind"], m["text_value"]) for m in a1["validation"]["mismatches"]] == [("report_number", "0.95")]
    # 재작성 요청 메시지: 정해진 문장 + 한국어 불일치 목록
    assert a2["message"] == ("검증기가 보고서의 수치 불일치를 찾았습니다: [report_text 숫자] 보고서 값 0.95, "
                             "가장 가까운 도구 값 0.91, 도구 get_judgement. 판정은 바꾸지 말고, 도구 결과에 있는 값으로만 "
                             "고쳐서 <REPORT_JSON>을 다시 출력하세요. 필요하면 도구를 다시 불러도 됩니다.")
    # 같은 세션을 이어서, 나머지 옵션은 첫 실행과 똑같이
    (cmd1, kw1), (cmd2, kw2) = SeqPopen.calls
    assert cmd2[1:5] == ["-p", a2["message"], "--resume", "sess-1"] and cmd2[5:] == cmd1[3:]
    assert kw2["cwd"] == kw1["cwd"] and a2["session_id"] == "sess-1"
    # 재작성 중 도구 호출은 시도 번호와 함께 이어지는 순서로 남고, 검증은 두 시도의 도구 결과를 모두 쓴다
    assert [(c["order"], c["attempt"]) for c in s["tool_calls"]] == [(1, 1), (2, 1), (3, 1), (4, 1), (5, 2)]
    assert a2["tool_calls_added"] == [{"order": 5, "tool": "get_position_pattern", "reason": "검증 지적 확인"}]
    assert a2["validation"] == {"passed": True, "mismatches": []}
    assert s["final_report"] == FIXED_REPORT and s["report_json"] == FIXED_REPORT
    raw = (tmp_path / s["raw_jsonl"]).read_text(encoding="utf-8").splitlines()
    assert a1["jsonl_lines"] == [1, 11] and a2["jsonl_lines"] == [12, len(raw)]          # 한 파일에 이어서


def test_loop_blocked_after_two_rewrites(tmp_path):
    bad2 = {**BAD_REPORT, "report_text": "면저항 B 0.97 확인."}
    s = _run_seq(tmp_path, [make_events(report_block(BAD_REPORT)), make_resume_events(bad2, with_tool=False),
                            make_resume_events(bad2, with_tool=False)])
    assert s["validation_outcome"] == "최종 차단" and s["rewrite_count"] == 2
    assert len(SeqPopen.calls) == 3                                    # 재작성은 최대 2회
    assert s["final_report"] == "수치 정합성 검증 실패로 자동 보고서를 중단하고 담당자 검토로 전환"
    assert s["attempts"][0]["report_json"] == BAD_REPORT               # 원래 보고서와 불일치 목록은 남긴다
    assert all(a["validation"]["mismatches"] for a in s["attempts"])
    assert s["rewrite_stopped_reason"] is None
    assert "보고서 값 0.97" in s["attempts"][2]["message"]


def test_loop_stops_without_session_or_on_isolation_failure(tmp_path):
    no_init = [e for e in make_events(report_block(BAD_REPORT)) if e is not INIT]
    s = _run_seq(tmp_path / "a", [no_init])
    assert s["validation_outcome"] == "최종 차단" and len(SeqPopen.calls) == 1
    assert "세션 ID" in s["rewrite_stopped_reason"]
    s = _run_seq(tmp_path / "b", [make_events(report_block(BAD_REPORT))],
                 isolation=lambda: {"claude_md_found": ["X/CLAUDE.md"]})
    assert s["validation_outcome"] == "최종 차단" and len(SeqPopen.calls) == 1
    assert "CLAUDE.md" in s["rewrite_stopped_reason"]


def test_describe_mismatches_for_parse_failure():
    v = ra.vr.validate_report(None, [{"tool": "get_judgement", "result": JUDGEMENT_OUT}])
    assert v["passed"] is False
    text = ra.describe_mismatches(v["mismatches"], "REPORT_JSON 태그 없음")
    assert text == ("[REPORT_JSON] 해석 실패(REPORT_JSON 태그 없음) / [판정] 보고서 값 없음, "
                    "가장 가까운 도구 값 hold_measurement, 도구 get_judgement")


def test_main_rejects_bad_ids(capsys):
    assert ra.main(["--wafer", "S0001; rm", "--label", "A"]) == 1
    assert ra.main(["--wafer", "S0001", "--label", "../x"]) == 1


# --- 훅: python agent_tools.py <도구> 만 허용 ------------------------------
@pytest.mark.parametrize("command", [
    "python agent_tools.py get_judgement --wafer S0001",
    "python agent_tools.py get_neighbor_trend --wafer S0001 --n 10",
    "python agent_tools.py get_equipment_profile --equipment equipment_1",
    "python agent_tools.py get_position_pattern --wafer S0001",
    'python agent_tools.py search_process_docs --query "가장자리 반복 이탈" --k 3',
])
def test_guard_allows_agent_tools(command):
    assert ra.guard.check_command(command) == (True, "허용")


@pytest.mark.parametrize("command", [
    "",
    "cat samples/sample_wafers_SYNTHETIC.csv",
    "python -c \"print(1)\"",
    "python make_sample.py",
    "python agent_tools.py unknown_tool",
    "python agent_tools.py get_judgement --wafer S0001; cat x",
    "python agent_tools.py get_judgement --wafer S0001 && type x",
    "python agent_tools.py get_judgement --wafer S0001 | more",
    "python agent_tools.py get_judgement --wafer S0001 > out.txt",
    "python agent_tools.py get_judgement --wafer $(cat x)",
    "python agent_tools.py search_process_docs --query (Get-Content x)",
    "python agent_tools.py get_judgement --wafer S0001\ncat x",
    'python agent_tools.py search_process_docs --query "닫히지 않은',
    "cd .. ",
])
def test_guard_blocks_other_commands(command):
    ok, reason = ra.guard.check_command(command)
    assert ok is False and reason


KOREAN_REASONS = ["첫 호출, 판정 확인.", "면저항 위치 9가 반복 이탈해 같은 장비 이웃 추이를 본다",
                  "B 값·판정 수준 확인, 문서 근거 검색.", "'보류' 구간인지 확인"]


@pytest.mark.parametrize("reason, quote", [(r, q) for r in KOREAN_REASONS for q in ('"', "'") if q not in r])
def test_guard_allows_korean_reason(reason, quote):
    for base in ("python agent_tools.py get_judgement --wafer S0116",
                 'python agent_tools.py search_process_docs --query "가장자리 반복" --k 2'):
        assert ra.guard.check_command(f"{base} --reason {quote}{reason}{quote}") == (True, "허용")


@pytest.mark.parametrize("bad", [";", "&", "|", "<", ">", "$", "`", "(", ")", "{", "}"])
def test_guard_blocks_special_chars_in_reason(bad):
    for quote in ('"', "'"):
        command = f"python agent_tools.py get_judgement --wafer S0116 --reason {quote}이유{bad}확인{quote}"
        ok, why = ra.guard.check_command(command)
        assert ok is False and "--reason" in why, command


def _hook(payload: bytes):
    return subprocess.run([sys.executable, str(GUARD_SCRIPT)], input=payload, cwd=ROOT, capture_output=True,
                          timeout=60)


def test_guard_hook_exit_codes():
    ok = {"tool_name": "Bash", "tool_input": {"command": "python agent_tools.py get_judgement --wafer S0001"}}
    assert _hook(json.dumps(ok).encode("utf-8")).returncode == 0
    ps = {"tool_name": "PowerShell", "tool_input": {"command": 'python agent_tools.py search_process_docs '
                                                               '--query "가장자리"'}}
    assert _hook(json.dumps(ps, ensure_ascii=False).encode("utf-8")).returncode == 0
    for bad in ({"tool_name": "Bash", "tool_input": {"command": "cat x"}},
                {"tool_name": "Read", "tool_input": {"file_path": "x"}},
                {"tool_name": "Bash"}):
        p = _hook(json.dumps(bad).encode("utf-8"))
        assert p.returncode == 2 and "차단" in p.stderr.decode("utf-8")
    assert _hook(b"not json").returncode == 2                        # 해석 실패도 차단


def test_guard_settings_use_absolute_path():
    s = ra.guard_settings()
    hooks = s["hooks"]["PreToolUse"]
    assert hooks[0]["matcher"] == "*"
    hook = hooks[0]["hooks"][0]
    # exec 형식: 실행 파일과 인자를 절대 경로로 (셸·PATH 에 기대지 않음)
    assert Path(hook["command"]) == Path(sys.executable).resolve() and Path(hook["command"]).is_absolute()
    assert hook["args"] == [str(GUARD_SCRIPT)] and GUARD_SCRIPT.is_absolute() and GUARD_SCRIPT.is_file()
    assert set(s) == {"hooks"}                                       # 권한 규칙은 넣지 않음


def test_guard_hook_runs_from_other_folder(tmp_path):
    """설정에 적힌 훅(실행 파일 + 인자)을 프로젝트 밖 폴더에서 실행해도 허용 0 / 차단 2 가 나온다."""
    hook = ra.guard_settings()["hooks"]["PreToolUse"][0]["hooks"][0]
    ok = {"tool_name": "Bash", "tool_input": {"command": "python agent_tools.py get_judgement --wafer S0001"}}
    bad = {"tool_name": "Bash", "tool_input": {"command": "cat x"}}
    run = lambda d: subprocess.run([hook["command"], *hook["args"]], input=json.dumps(d).encode("utf-8"),  # noqa: E731
                                   cwd=tmp_path, capture_output=True, timeout=60)
    assert run(ok).returncode == 0
    assert run(bad).returncode == 2


# --- 실행 폴더: 중계 파일 -------------------------------------------------
def test_prepare_sandbox_writes_relay_and_settings(tmp_path):
    sandbox = tmp_path / "new" / "sandbox"                            # 없으면 만든다
    relay, settings = ra.prepare_sandbox(sandbox)
    assert relay == (sandbox / "agent_tools.py").resolve() and relay.is_file()
    assert json.loads(settings.read_text(encoding="utf-8")) == ra.guard_settings()
    src = relay.read_text(encoding="utf-8")
    assert f"runpy.run_path({str(ROOT / 'agent_tools.py')!r}, run_name=\"__main__\")" in src
    assert "truth" not in src.lower()


def _run(argv, cwd):
    p = subprocess.run([sys.executable, *argv], cwd=cwd, capture_output=True, timeout=180)
    return p.returncode, p.stdout


@pytest.mark.parametrize("argv", [
    ["get_judgement", "--wafer", "S0116", "--reason", "첫 호출, 판정 확인."],
    ["get_position_pattern", "--wafer", "S0116", "--reason", "위치별 z 확인"],
    ["search_process_docs", "--query", "가장자리 반복 측정", "--k", "3", "--reason", "문서 근거·확인"],
    ["get_judgement", "--wafer", "NO_SUCH_WAFER", "--reason", "x"],   # 오류 출력·종료 코드도 같아야 함
    ["get_judgement", "--wafer", "S0116"],                            # --reason 없음 오류도 같아야 함
])
def test_relay_matches_direct_run(tmp_path, argv):
    sandbox = tmp_path / "sandbox"
    ra.prepare_sandbox(sandbox)
    via_relay = _run(["agent_tools.py", *argv], cwd=sandbox)
    direct = _run([str(ROOT / "agent_tools.py"), *argv], cwd=ROOT)
    assert via_relay == direct
    assert json.loads(via_relay[1].decode("utf-8"))                  # JSON 한 개


AUDIT_RUNNER = r"""
import atexit, json, os, runpy, sys
opened = []
def _hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        opened.append(os.fsdecode(args[0]))
sys.addaudithook(_hook)
atexit.register(lambda: sys.stderr.write("\nOPENED=" + json.dumps(opened) + "\n"))
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.mark.parametrize("argv", [
    ["get_judgement", "--wafer", "S0116", "--reason", "판정 확인"],
    ["get_neighbor_trend", "--wafer", "S0116", "--n", "20", "--reason", "이웃 추이 확인"],
    ["search_process_docs", "--query", "재측정", "--reason", "문서 근거 확인"],
])
def test_relay_reads_only_allowed_files(tmp_path, argv):
    """중계 파일로 실행해도 프로젝트 데이터는 허용 파일 세 가지만 연다."""
    sandbox = tmp_path / "sandbox"
    ra.prepare_sandbox(sandbox)
    runner = tmp_path / "audit_runner.py"
    runner.write_text(AUDIT_RUNNER, encoding="utf-8")
    p = subprocess.run([sys.executable, str(runner), "agent_tools.py", *argv], cwd=sandbox, capture_output=True,
                       timeout=180)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    opened = json.loads(p.stderr.decode("utf-8").rsplit("OPENED=", 1)[1])
    data_dirs = [(ROOT / d).resolve() for d in ("samples", "outputs", "docs", "data")]
    data_files = {Path(f).resolve() for f in opened
                  if any(Path(f).resolve().is_relative_to(d) for d in data_dirs)}
    allowed = {(ROOT / "samples" / "sample_wafers_SYNTHETIC.csv").resolve(),
               (ROOT / "outputs" / "criteria.json").resolve(),
               *((ROOT / "docs").resolve().glob("DOC-0*.md"))}
    assert data_files and data_files <= allowed, data_files - allowed


# --- 실행 폴더: CLAUDE.md 검사 --------------------------------------------
def test_isolation_check_clean_folder(tmp_path):
    sandbox, home_claude = tmp_path / "sandbox", tmp_path / "home_claude"
    sandbox.mkdir()
    home_claude.mkdir()
    info = ra.check_context_isolation(sandbox, home_claude)
    assert set(info) == {"cwd", "claude_md_found"} and info["cwd"] == str(sandbox.resolve())
    assert not [f for f in info["claude_md_found"] if Path(f).is_relative_to(tmp_path.resolve())]


@pytest.mark.parametrize("rel", ["sandbox/CLAUDE.md", "sandbox/CLAUDE.local.md", "sandbox/.claude/CLAUDE.md",
                                 "CLAUDE.md", "home_claude/CLAUDE.md"])
def test_isolation_check_finds_claude_md(tmp_path, rel):
    sandbox, home_claude = tmp_path / "sandbox", tmp_path / "home_claude"
    sandbox.mkdir()
    home_claude.mkdir()
    target = tmp_path / rel                                          # 실행 폴더, 상위 폴더, ~/.claude 자리
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x", encoding="utf-8")
    info = ra.check_context_isolation(sandbox, home_claude)
    assert str(target.resolve()) in info["claude_md_found"]
    with pytest.raises(ra.RunError):
        ra.ensure_isolated(info)


def test_main_stops_before_claude_when_claude_md_in_sandbox(tmp_path, monkeypatch, capsys):
    """샌드박스에 CLAUDE.md 를 임시로 만들면 claude 를 부르기 전에 멈춘다(claude 는 실행하지 않음)."""
    sandbox, home_claude, runs = tmp_path / "sandbox", tmp_path / "home_claude", tmp_path / "runs"
    sandbox.mkdir()
    (sandbox / "CLAUDE.md").write_text("임시", encoding="utf-8")
    monkeypatch.setattr(ra, "SANDBOX_DIR", sandbox)
    monkeypatch.setattr(ra, "HOME_CLAUDE_DIR", home_claude)
    monkeypatch.setattr(ra, "RUNS_DIR", runs)
    monkeypatch.setattr(ra, "find_claude", lambda: "FAKE")
    monkeypatch.setattr(ra, "check_relay", lambda sandbox, wafer: None)

    def _no_run(*a, **k):
        raise AssertionError("claude 를 실행하면 안 됨")

    monkeypatch.setattr(ra, "run_once", _no_run)
    monkeypatch.setattr(ra.subprocess, "Popen", _no_run)
    assert ra.main(["--wafer", "S0116", "--label", "T"]) == 1
    err = capsys.readouterr().err
    assert "CLAUDE.md" in err and str((sandbox / "CLAUDE.md").resolve()) in err
    assert not runs.exists()                                         # 기록 파일도 만들지 않음


# --- 시스템 프롬프트 / 소스 ------------------------------------------------
def test_system_prompt_has_required_parts():
    text = SYSTEM_PROMPT.read_text(encoding="utf-8")
    for t in TOOLS + FINDING_TAGS:
        assert t in text, t
    for s in ("<REPORT_JSON>", "</REPORT_JSON>", "used_values", "review_priority",
              "cause_candidates", "citations", "report_text", "judgement", "[DOC-0x]", "--n", "--wafer",
              "--equipment", "--query", "consecutive_rise_count", "edge_definition", "H4",
              "검색어도 한국어로 쓴다"):
        assert s in text, s
    # 이유는 --reason 인자로 받는다: 도구 표의 다섯 형식 모두에 있고, 본문 [SELECT_REASON] 줄 규칙은 없다
    assert text.count('--reason "<이 도구를 고른 이유>"') == len(TOOLS)
    assert "모든 도구 호출에 --reason을 붙여" in text
    assert "[SELECT_REASON]" not in text
    for s in ("'원인은'", "'원인이다'", "'때문이다'", "'때문에 발생'", "'확정'", "'틀림없'", "'명백히'", "'확실히'",
              "'확정할 수 없'", "'확정하지 않'", "'원인을 단정할 수 없'"):
        assert s in text, s


def test_system_prompt_forbids_list_numbers():
    text = SYSTEM_PROMPT.read_text(encoding="utf-8")
    rules = text[text.index("# 지킬 것"):text.index("# findings")]
    assert "- report_text에 '1)', '2.' 같은 숫자 목록 번호를 쓰지 않는다. 항목은 ■ 또는 (a), (b)로 나눈다." in rules


def test_system_prompt_has_no_scenario_or_answer_content():
    text = SYSTEM_PROMPT.read_text(encoding="utf-8")
    for word in ("truth", "정답", "시나리오", "기대 결과", "scenario", "expected", "SYNTHETIC.csv"):
        assert word not in text, word
    assert not re.search(r"S\d{4}", text)                            # 웨이퍼 ID 없음
    assert not re.search(r"equipment_\d", text)                      # 장비 ID 없음


@pytest.mark.parametrize("path", [ROOT / "run_agent.py", GUARD_SCRIPT])
def test_sources_do_not_name_answer_file(path):
    assert "truth" not in path.read_text(encoding="utf-8").lower()
