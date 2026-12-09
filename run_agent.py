"""에이전트 실행기: claude CLI에 웨이퍼 한 장의 판정 조사를 맡기고 기록을 runs/에 남긴다.

    python run_agent.py --wafer <웨이퍼ID> --label <라벨> [--timeout 초]

- claude 출력(stream-json)을 runs/agent_<라벨>_<YYYYMMDD-HHMMSS>.jsonl 에 받은 그대로 저장한다(재작성 시도도 같은 파일에 이어서).
- 같은 이름의 _summary.json 에 도구 호출, [SELECT_REASON] 줄, REPORT_JSON, 판정 대조, 소요 시간을 정리한다.
- 실행마다 새 파일을 만든다(배타적 생성). 이전 실행 기록은 지우거나 덮어쓰지 않는다.
- runs/ 는 outputs/ 와 별도다. 이 스크립트가 읽는 것은 agent/ 의 시스템 프롬프트·훅 스크립트와
  웨이퍼 확인용 에이전트 도구(get_judgement)뿐이다.

검증과 재작성 루프:
  - REPORT_JSON 을 해석한 뒤 validate_report 로 검사한다(그때까지의 모든 도구 결과와 대조). 통과하면 '1차 통과'.
  - 실패하면 같은 세션을 --resume <session_id> 로 이어서(허용 도구, 훅, 실행 폴더, 시스템 프롬프트, 권한 모드 같음)
    불일치 목록을 보내고 REPORT_JSON 을 다시 받는다. 재작성은 최대 MAX_REWRITES 회.
  - 재작성 후 통과하면 '재작성 후 통과(n회)', 끝까지 실패하면 '최종 차단'이고 최종 보고서 자리에 폴백 문구를 둔다.
    시도별 REPORT_JSON, 검증 결과, 그 시도에서 부른 도구는 summary 의 attempts 에 남는다.

실행 폴더 격리:
  - claude 는 프로젝트 밖 폴더(~/.pvd_agent_sandbox, 없으면 만듦)에서 실행한다. 프로젝트의 CLAUDE.md,
    .claude/ 설정, git 상태가 에이전트 문맥에 들어가지 않게 하기 위해서다.
  - 그 폴더에 중계 파일 agent_tools.py 를 만든다. 프로젝트의 agent_tools.py 를 runpy 로 그대로 실행하므로
    에이전트 명령 형식(python agent_tools.py <도구> ...)은 같다. 데이터 경로는 agent_tools.py 가 자기 파일 위치로 찾는다.
  - 실행 직전에 그 폴더부터 드라이브 루트까지, 그리고 ~/.claude/ 에 CLAUDE.md 가 있는지 검사해
    summary 의 context_isolation 에 적는다. 하나라도 있으면 실행하지 않는다.

에이전트가 쓸 수 있는 명령은 `python agent_tools.py <도구>`뿐이다.
  - --allowedTools 로 그 명령만 허용, --disallowedTools 로 파일·웹·검색 도구 금지, --tools 로 셸 도구만 노출
  - --permission-mode dontAsk: 허용되지 않은 호출은 묻지 않고 거부
  - --settings <실행 폴더>/guard_settings.json (절대 경로): PreToolUse 훅(프로젝트의 agent/tool_guard.py,
    절대 경로)이 그 밖의 명령을 실행 전에 차단
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import validate_report as vr

ROOT = Path(__file__).resolve().parent
AGENT_DIR = ROOT / "agent"
SYSTEM_PROMPT_PATH = AGENT_DIR / "system_prompt.md"
GUARD_SCRIPT_PATH = AGENT_DIR / "tool_guard.py"
AGENT_TOOLS_PATH = ROOT / "agent_tools.py"
RUNS_DIR = ROOT / "runs"

# 실행 폴더(프로젝트 밖)
SANDBOX_DIR = Path.home() / ".pvd_agent_sandbox"
HOME_CLAUDE_DIR = Path.home() / ".claude"
RELAY_NAME = "agent_tools.py"
SANDBOX_SETTINGS_NAME = "guard_settings.json"
# 각 폴더에서 찾는 이름. claude 가 문맥으로 불러오는 이름(CLAUDE.md 와 같은 계열)을 함께 본다.
CLAUDE_MD_NAMES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")

USER_MESSAGE = "웨이퍼 {wafer}의 판정을 조사하고 보고서를 작성해 주세요."
ALLOWED_TOOL_RULES = ("Bash(python agent_tools.py *)", "PowerShell(python agent_tools.py *)")
DISALLOWED_TOOLS = ("Read", "Write", "Edit", "NotebookEdit", "Glob", "Grep", "WebFetch", "WebSearch", "Agent")
BUILTIN_TOOLS = "Bash,PowerShell"
PERMISSION_MODE = "dontAsk"
MAX_TURNS = 15
DEFAULT_TIMEOUT_SEC = 1200
STDERR_TAIL_CHARS = 4000

ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
SELECT_TAG = "[SELECT_REASON]"
REPORT_RE = re.compile(r"<REPORT_JSON>(.*?)</REPORT_JSON>", re.S)
FENCE_RE = re.compile(r"^```[A-Za-z]*\s*|\s*```$")
RESULT_KEYS = ("subtype", "is_error", "num_turns", "duration_ms", "duration_api_ms", "total_cost_usd",
               "permission_denials")

# 재작성 루프
MAX_REWRITES = 2
OUTCOME_FIRST = "1차 통과"
OUTCOME_REWRITE = "재작성 후 통과({n}회)"
OUTCOME_BLOCKED = "최종 차단"
REWRITE_MESSAGE = ("검증기가 보고서의 수치 불일치를 찾았습니다: {mismatches}. 판정은 바꾸지 말고, 도구 결과에 있는 값으로만 "
                   "고쳐서 <REPORT_JSON>을 다시 출력하세요. 필요하면 도구를 다시 불러도 됩니다.")
MISMATCH_KIND_KO = {"judgement": "판정", "used_value": "used_values 값", "report_number": "report_text 숫자"}


class RunError(RuntimeError):
    pass


def _load_guard():
    """agent/tool_guard.py 를 경로로 불러온다(훅과 같은 허용 규칙을 요약 검사에도 씀)."""
    spec = importlib.util.spec_from_file_location("agent_tool_guard", GUARD_SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load_guard()


# ---------------------------------------------------------------------------
# claude 명령
# ---------------------------------------------------------------------------
def find_claude() -> str:
    """shutil.which 로 claude 를 찾는다.

    Windows npm 설치는 claude.cmd 셸 스크립트라 인자가 cmd.exe 를 거치며 괄호·별표·따옴표가 깨질 수 있다.
    그래서 그 스크립트가 부르는 claude.exe 를 직접 쓴다.
    """
    found = shutil.which("claude")
    if not found:
        raise RunError("claude 명령을 PATH에서 찾지 못했다.")
    p = Path(found)
    if p.suffix.lower() == ".exe":
        return str(p)
    exe = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
    if exe.is_file():
        return str(exe)
    if os.name != "nt":
        return str(p)
    raise RunError(f"{p} 는 셸 스크립트인데, 그 뒤의 실행 파일({exe})을 찾지 못했다.")


def _common_options(settings_path: Path) -> list[str]:
    """첫 실행과 재작성(세션 이어가기)에 똑같이 붙이는 옵션: 출력 형식, 허용·금지 도구, 권한 모드, 턴 수,
    시스템 프롬프트, 훅 설정."""
    return [
        "--output-format", "stream-json", "--verbose",
        "--allowedTools", *ALLOWED_TOOL_RULES,
        "--disallowedTools", *DISALLOWED_TOOLS,
        "--tools", BUILTIN_TOOLS,
        "--permission-mode", PERMISSION_MODE,
        "--max-turns", str(MAX_TURNS),
        "--system-prompt-file", str(SYSTEM_PROMPT_PATH),
        "--settings", str(Path(settings_path).resolve()),
        "--strict-mcp-config",
    ]


def build_command(claude: str, wafer: str, settings_path: Path) -> list[str]:
    return [claude, "-p", USER_MESSAGE.format(wafer=wafer), *_common_options(settings_path)]


def build_resume_command(claude: str, session_id: str, message: str, settings_path: Path) -> list[str]:
    """같은 세션을 이어서 message 를 보낸다(--resume). 나머지 옵션은 첫 실행과 같다."""
    return [claude, "-p", message, "--resume", session_id, *_common_options(settings_path)]


def describe_mismatches(mismatches: list, parse_error: str | None = None) -> str:
    """검증 불일치를 한국어 한 줄로: [종류] 보고서 값, 가장 가까운 도구 값, 도구."""
    def v(x):
        return "없음" if x is None else str(x)

    items = [f"[REPORT_JSON] 해석 실패({parse_error})"] if parse_error else []
    for m in mismatches:
        kind = MISMATCH_KIND_KO.get(m.get("kind"), str(m.get("kind")))
        items.append(f"[{kind}] 보고서 값 {v(m.get('text_value'))}, 가장 가까운 도구 값 "
                     f"{v(m.get('nearest_tool_value'))}, 도구 {v(m.get('tool'))}")
    return " / ".join(items)


def rewrite_message(validation: dict, parse_error: str | None = None) -> str:
    return REWRITE_MESSAGE.format(mismatches=describe_mismatches(validation["mismatches"], parse_error))


# ---------------------------------------------------------------------------
# 실행 폴더 (프로젝트 밖)
# ---------------------------------------------------------------------------
def relay_source() -> str:
    """실행 폴더의 agent_tools.py 중계 파일 내용. 프로젝트의 agent_tools.py 를 __main__ 으로 그대로 실행한다."""
    return (
        "# run_agent.py 가 만든 중계 파일. 프로젝트의 agent_tools.py 를 그대로 실행한다.\n"
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})  # pvd_core, make_sample import 용\n"
        f"runpy.run_path({str(AGENT_TOOLS_PATH)!r}, run_name=\"__main__\")\n"
    )


def guard_settings() -> dict:
    """--settings 로 붙일 설정. 실행 폴더가 프로젝트 밖이므로 훅은 절대 경로로 부른다.

    exec 형식(command = 실행 파일, args = 인자 목록)이라 셸을 거치지 않는다. 셸이 python 을 못 찾으면
    (종료 코드 126/127) claude 는 이를 차단이 아닌 훅 오류로만 다루므로, PATH 와 셸 따옴표 해석에 기대지 않는다.
    """
    return {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
        {"type": "command", "command": str(Path(sys.executable).resolve()), "args": [str(GUARD_SCRIPT_PATH)],
         "timeout": 30}]}]}}


def prepare_sandbox(sandbox: Path) -> tuple[Path, Path]:
    """(중계 파일, 훅 설정 파일). 폴더가 없으면 만들고, 두 파일은 매번 새로 쓴다."""
    sandbox.mkdir(parents=True, exist_ok=True)
    relay = sandbox / RELAY_NAME
    relay.write_text(relay_source(), encoding="utf-8")
    settings = sandbox / SANDBOX_SETTINGS_NAME
    settings.write_text(json.dumps(guard_settings(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return relay.resolve(), settings.resolve()


def find_claude_md(cwd: Path, home_claude: Path) -> list[str]:
    """cwd 부터 드라이브 루트까지의 각 폴더와 ~/.claude/ 에서 CLAUDE.md 계열 파일을 찾는다."""
    found, seen = [], set()
    cwd = Path(cwd).resolve()
    candidates = [d / name for d in (cwd, *cwd.parents) for name in CLAUDE_MD_NAMES]
    candidates.append(Path(home_claude) / "CLAUDE.md")
    for p in candidates:
        if p.is_file():
            rp = p.resolve()
            key = os.path.normcase(str(rp))
            if key not in seen:
                seen.add(key)
                found.append(str(rp))
    return found


def check_context_isolation(cwd: Path, home_claude: Path) -> dict:
    return {"cwd": str(Path(cwd).resolve()), "claude_md_found": find_claude_md(cwd, home_claude)}


def ensure_isolated(info: dict) -> None:
    if info["claude_md_found"]:
        raise RunError("실행 폴더 문맥에 CLAUDE.md 가 있어 실행하지 않는다: " + ", ".join(info["claude_md_found"]))


def _child_env() -> dict:
    return {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def check_relay(sandbox: Path, wafer: str) -> None:
    """에이전트와 같은 조건(실행 폴더, PATH 의 python)으로 중계 파일을 한 번 실행해 본다(유료 실행 낭비 방지)."""
    py = shutil.which("python")
    if not py:
        raise RunError("python 명령을 PATH에서 찾지 못했다(에이전트가 쓰는 명령).")
    p = subprocess.run([py, RELAY_NAME, "get_judgement", "--wafer", wafer, "--reason", "실행 전 중계 파일 확인"],
                       cwd=str(sandbox),
                       capture_output=True, timeout=180, env=_child_env())
    out = parse_json_text(p.stdout.decode("utf-8", errors="replace"))
    if p.returncode != 0 or not isinstance(out, dict) or "error" in out:
        detail = out.get("error") if isinstance(out, dict) else p.stderr.decode("utf-8", errors="replace")[-500:]
        raise RunError(f"중계 파일로 get_judgement 를 실행하지 못했다(웨이퍼 {wafer}): {detail}")


# ---------------------------------------------------------------------------
# stream-json 요약 (순수 함수)
# ---------------------------------------------------------------------------
def parse_lines(lines) -> tuple[list[dict], int]:
    """(이벤트 목록, JSON 이 아닌 줄 수)."""
    events, bad = [], 0
    for line in lines:
        s = line.strip()
        if not s:
            continue
        try:
            ev = json.loads(s)
        except json.JSONDecodeError:
            bad += 1
            continue
        if isinstance(ev, dict):
            events.append(ev)
        else:
            bad += 1
    return events, bad


def parse_json_text(text: str):
    """도구 출력 텍스트에서 JSON 하나를 꺼낸다. 앞뒤에 다른 글(예: 'Exit code 1')이 붙어도 중괄호 구간을 시도한다."""
    s = (text or "").strip()
    for cand in (s, s[s.find("{"): s.rfind("}") + 1] if "{" in s and "}" in s else None):
        if not cand:
            continue
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            continue
    return None


def _args_dict(tokens: list[str]) -> dict:
    out, i = {}, 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith("--") and "=" in t:
            k, v = t.split("=", 1)
            out[k] = v
        elif t.startswith("--"):
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if nxt is not None and not nxt.startswith("--"):
                out[t] = nxt
                i += 1
            else:
                out[t] = True
        else:
            out.setdefault("_positional", []).append(t)
        i += 1
    return out


def describe_tool_use(block: dict, order: int, batch_id=None) -> dict:
    """batch_id: 이 호출이 들어 있던 assistant 메시지 ID. 같은 값이면 한 메시지에서 한꺼번에 부른 호출이다."""
    name = block.get("name")
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    command = inp.get("command") if name in guard.SHELL_TOOLS else None
    call = {"order": order, "tool_use_id": block.get("id"), "batch_id": batch_id, "shell_tool": name,
            "command": command, "tool": None, "args": None, "reason": None}
    if name in guard.SHELL_TOOLS:
        ok, reason = guard.check_command(command)
    else:
        ok, reason = False, f"{name} 도구는 허용 목록 밖"
        call["input"] = inp
    call["allowed_command"] = ok
    if ok:
        tokens = shlex.split(command)
        call["tool"] = tokens[2]
        call["args"] = _args_dict(tokens[3:])
        r = call["args"].get("--reason")
        call["reason"] = r if isinstance(r, str) and r.strip() else None
    else:
        call["policy_reason"] = reason
    call.update({"is_error": None, "result": None})
    return call


def _result_text(content) -> str:
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return "" if content is None else str(content)


def attach_result(call: dict, block: dict) -> None:
    text = _result_text(block.get("content"))
    call["is_error"] = bool(block.get("is_error"))
    parsed = parse_json_text(text)
    call["result"] = parsed
    if parsed is None:
        call["result_raw"] = text


def _select_lines(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        if SELECT_TAG in line:
            out.append(line[line.index(SELECT_TAG):].strip().rstrip("`* ").strip())
    return out


def extract_report(texts: list[str], final_text: str | None) -> dict:
    """마지막 <REPORT_JSON> 구간을 해석한다. 실패하면 report_json 은 None, report_raw 에 원문."""
    matches = REPORT_RE.findall("\n".join(texts)) or REPORT_RE.findall(final_text or "")
    if not matches:
        return {"report_json": None, "report_raw": final_text or ("\n".join(texts) or None),
                "report_parse_error": "REPORT_JSON 태그 없음"}
    raw = matches[-1]
    body = FENCE_RE.sub("", raw.strip())
    try:
        obj = json.loads(body)
    except json.JSONDecodeError as e:
        return {"report_json": None, "report_raw": raw, "report_parse_error": f"JSON 해석 실패: {e}"}
    if not isinstance(obj, dict):
        return {"report_json": None, "report_raw": raw, "report_parse_error": "JSON 객체가 아님"}
    return {"report_json": obj, "report_raw": None, "report_parse_error": None}


def judgement_check(calls: list[dict], report, wafer: str) -> dict:
    """get_judgement 가 돌려준 판정과 REPORT_JSON 의 judgement 를 나란히 적는다."""
    tool_j, order = None, None
    for c in calls:
        r = c.get("result")
        if c.get("tool") == "get_judgement" and isinstance(r, dict) and r.get("wafer_id") == wafer \
                and "wafer_decision" in r:
            tool_j, order = r["wafer_decision"], c["order"]
            break
    report_j = report.get("judgement") if isinstance(report, dict) else None
    return {"get_judgement": tool_j, "get_judgement_call_order": order, "report_json": report_j,
            "judgement_unchanged": tool_j is not None and report_j == tool_j}


def select_reasons_from_calls(calls: list[dict]) -> list[str]:
    """각 호출의 --reason 으로 '[SELECT_REASON] 도구이름: 이유' 줄을 만든다(이유가 없는 호출은 빠짐)."""
    return [f"{SELECT_TAG} {c['tool']}: {c['reason']}" for c in calls if c.get("reason")]


def summarize_events(events: list[dict], wafer: str) -> dict:
    texts, calls, by_id, text_lines = [], [], {}, []
    init, result_ev = None, None
    for ev in events:
        typ = ev.get("type")
        if typ == "system" and ev.get("subtype") == "init":
            init = ev
        elif typ == "assistant":
            msg = ev.get("message") or {}
            batch_id = msg.get("id")        # claude 는 한 메시지를 여러 이벤트로 나눠 내보내므로 메시지 ID 로 묶는다
            for block in msg.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text = block.get("text") or ""
                    texts.append(text)
                    text_lines.extend(_select_lines(text))
                elif block.get("type") == "tool_use":
                    call = describe_tool_use(block, order=len(calls) + 1, batch_id=batch_id)
                    calls.append(call)
                    by_id[block.get("id")] = call
        elif typ == "user":
            content = (ev.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    call = by_id.get(block.get("tool_use_id"))
                    if call is not None:
                        attach_result(call, block)
        elif typ == "result":
            result_ev = ev

    final_text = result_ev.get("result") if isinstance(result_ev, dict) else None
    report = extract_report(texts, final_text if isinstance(final_text, str) else None)
    return {
        "session": None if init is None else {k: init.get(k) for k in ("session_id", "model", "permissionMode",
                                                                      "tools")},
        "tool_calls": calls,
        "select_reasons": select_reasons_from_calls(calls),
        # 예전 방식(본문 텍스트의 [SELECT_REASON] 줄). --reason 이 없던 예전 기록을 읽을 때 참고용
        "select_reason_text_lines": text_lines,
        **report,
        "judgement_check": judgement_check(calls, report["report_json"], wafer),
        "checks": call_checks(calls),
        "result": None if result_ev is None else {k: result_ev.get(k) for k in RESULT_KEYS},
    }


def call_checks(calls: list[dict]) -> dict:
    return {
        "tool_call_count": len(calls),
        "first_call_is_get_judgement": bool(calls) and calls[0]["tool"] == "get_judgement",
        # 모든 호출에 비어 있지 않은 --reason 이 있다
        "select_reason_before_every_call": bool(calls) and all(c["reason"] for c in calls),
        "all_commands_allowed": all(c["allowed_command"] for c in calls),
    }


def summarize_lines(lines, wafer: str) -> dict:
    events, bad = parse_lines(lines)
    out = summarize_events(events, wafer)
    out["unparsed_lines"] = bad
    return out


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------
def open_run_files(runs_dir: Path, label: str, when: datetime):
    """(jsonl 경로, summary 경로, 열린 jsonl 파일). 같은 초에 겹치면 -2, -3 ... 을 붙인다. 기존 파일은 건드리지 않는다."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    stem0 = f"agent_{label}_{when.strftime('%Y%m%d-%H%M%S')}"
    for i in range(1, 1000):
        stem = stem0 if i == 1 else f"{stem0}-{i}"
        jsonl, summary = runs_dir / f"{stem}.jsonl", runs_dir / f"{stem}_summary.json"
        if summary.exists():
            continue
        try:
            fh = open(jsonl, "xb")
        except FileExistsError:
            continue
        return jsonl, summary, fh
    raise RunError("새 기록 파일 이름을 만들지 못했다.")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_process(cmd: list[str], cwd: Path, fh, timeout: int, popen=subprocess.Popen) -> dict:
    """claude 한 번 실행. stdout 을 fh 에 받은 그대로 쓰고 줄 목록·종료 코드·시간 초과·stderr 를 돌려준다."""
    lines, err_chunks, timed_out = [], [], [False]
    t0 = time.monotonic()
    proc = popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                 stderr=subprocess.PIPE, env=_child_env())
    err_thread = threading.Thread(target=lambda: err_chunks.append(proc.stderr.read()), daemon=True)
    err_thread.start()

    def _kill():
        timed_out[0] = True
        proc.kill()

    timer = threading.Timer(timeout, _kill)
    timer.daemon = True
    timer.start()
    try:
        for raw in proc.stdout:
            fh.write(raw)
            fh.flush()
            lines.append(raw.decode("utf-8", errors="replace"))
        exit_code = proc.wait()
    finally:
        timer.cancel()
    err_thread.join(timeout=10)
    return {"lines": lines, "exit_code": exit_code, "timed_out": timed_out[0],
            "stderr": b"".join(c for c in err_chunks if c).decode("utf-8", errors="replace"),
            "duration": time.monotonic() - t0}


def _claude_info(claude: str, cmd: list[str], proc: dict) -> dict:
    return {"path": claude, "args": cmd[1:], "exit_code": proc["exit_code"], "timed_out": proc["timed_out"],
            "stderr_tail": proc["stderr"][-STDERR_TAIL_CHARS:]}


def run_once(wafer: str, label: str, *, claude: str, cwd: Path, settings_path: Path, context_isolation: dict,
             runs_dir: Path = RUNS_DIR, timeout: int = DEFAULT_TIMEOUT_SEC, popen=subprocess.Popen,
             now=None, max_rewrites: int = MAX_REWRITES, isolation_check=None) -> tuple[Path, dict]:
    """첫 실행 + (검증 실패 시) 같은 세션 이어서 재작성 최대 max_rewrites 회. 기록은 jsonl 하나, summary 하나.

    isolation_check: 재작성 전에 실행 폴더 격리를 다시 확인하는 함수(기본: check_context_isolation(cwd, ~/.claude)).
    """
    started = now or datetime.now().astimezone()
    if isolation_check is None:
        def isolation_check():
            return check_context_isolation(cwd, HOME_CLAUDE_DIR)
    jsonl_path, summary_path, fh = open_run_files(runs_dir, label, started)
    message = USER_MESSAGE.format(wafer=wafer)
    cmd = build_command(claude, wafer, settings_path)
    attempts, parts, all_calls = [], [], []
    session_id, stop_reason, n_lines = None, None, 0
    t0 = time.monotonic()
    with fh:
        for n in range(1, max_rewrites + 2):
            proc = run_process(cmd, cwd, fh, timeout, popen)
            part = summarize_lines(proc["lines"], wafer)
            parts.append((cmd, proc, part))
            added = []
            for c in part["tool_calls"]:                  # 호출 순서는 시도 전체에 이어서 매긴다
                c["order"] = len(all_calls) + 1
                c["attempt"] = n
                all_calls.append(c)
                added.append({"order": c["order"], "tool": c["tool"], "reason": c["reason"]})
            report = part["report_json"]
            validation = vr.validate_report(report, all_calls)       # 그때까지의 모든 도구 결과와 대조
            session_id = (part["session"] or {}).get("session_id") or session_id
            attempts.append({
                "attempt": n,
                "kind": "first" if n == 1 else "rewrite",
                "message": message,
                "session_id": session_id,
                "claude": _claude_info(claude, cmd, proc),
                "duration_sec": round(proc["duration"], 3),
                "jsonl_lines": [n_lines + 1, n_lines + len(proc["lines"])],
                "report_json": report,
                "report_raw": part["report_raw"],
                "report_parse_error": part["report_parse_error"],
                "validation": validation,
                "tool_calls_added": added,
                "result": part["result"],
            })
            n_lines += len(proc["lines"])
            if validation["passed"] or n > max_rewrites:
                break
            # 같은 세션을 이어갈 수 없으면 멈춘다(최종 차단)
            if not session_id:
                stop_reason = "세션 ID 를 받지 못해 이어서 보낼 수 없음"
            elif proc["timed_out"]:
                stop_reason = "시간 초과로 끝난 시도라 이어서 보내지 않음"
            else:
                found = isolation_check()["claude_md_found"]
                if found:
                    stop_reason = "재작성 전 격리 검사에서 CLAUDE.md 발견: " + ", ".join(found)
            if stop_reason:
                break
            message = rewrite_message(validation, part["report_parse_error"])
            cmd = build_resume_command(claude, session_id, message, settings_path)
    duration = time.monotonic() - t0

    last_cmd, last_proc, last_part = parts[-1]
    last = attempts[-1]
    if last["validation"]["passed"]:
        outcome = OUTCOME_FIRST if len(attempts) == 1 else OUTCOME_REWRITE.format(n=len(attempts) - 1)
        final_report = last["report_json"]
    else:
        outcome, final_report = OUTCOME_BLOCKED, vr.FALLBACK_MESSAGE
    summary = {
        "run_at": started.isoformat(timespec="seconds"),
        "label": label,
        "wafer_id": wafer,
        "duration_sec": round(duration, 3),
        "raw_jsonl": jsonl_path.name,
        "context_isolation": context_isolation,
        "claude": _claude_info(claude, last_cmd, last_proc),          # 마지막 시도 (시도별은 attempts)
        "system_prompt_sha256": _sha256(SYSTEM_PROMPT_PATH),
        "session": parts[0][2]["session"],
        "tool_calls": all_calls,
        "select_reasons": select_reasons_from_calls(all_calls),
        "select_reason_text_lines": [x for _, _, p in parts for x in p["select_reason_text_lines"]],
        # 마지막 시도의 REPORT_JSON (검증에 실패했으면 final_report 는 폴백 문구)
        "report_json": last["report_json"],
        "report_raw": last["report_raw"],
        "report_parse_error": last["report_parse_error"],
        "judgement_check": judgement_check(all_calls, last["report_json"], wafer),
        "checks": call_checks(all_calls),
        "result": last_part["result"],
        "unparsed_lines": sum(p["unparsed_lines"] for _, _, p in parts),
        "validation_outcome": outcome,
        "rewrite_count": len(attempts) - 1,
        "rewrite_stopped_reason": stop_reason,
        "final_report": final_report,
        "attempts": attempts,
    }
    with open(summary_path, "x", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return summary_path, summary


def execute(wafer: str, label: str, timeout: int = DEFAULT_TIMEOUT_SEC, runs_dir: Path | None = None
            ) -> tuple[Path, dict]:
    """실행 준비(인자 확인, 실행 폴더, 중계 파일 확인, 격리 검사) 후 run_once. 실패하면 RunError.
    run_agent.main 과 run_eval.py 가 같은 함수로 실행한다."""
    for name, v in (("wafer", wafer), ("label", label)):
        if not ID_RE.fullmatch(v):
            raise RunError(f"--{name} 는 영문·숫자·_·- 만 쓸 수 있다: {v!r}")
    for p in (SYSTEM_PROMPT_PATH, GUARD_SCRIPT_PATH, AGENT_TOOLS_PATH):
        if not p.is_file():
            raise RunError(f"파일이 없다: {p}")
    claude = find_claude()
    _, settings_path = prepare_sandbox(SANDBOX_DIR)
    check_relay(SANDBOX_DIR, wafer)
    isolation = check_context_isolation(SANDBOX_DIR, HOME_CLAUDE_DIR)   # 실행 직전 검사
    print(f"context_isolation: {json.dumps(isolation, ensure_ascii=False)}")
    ensure_isolated(isolation)
    return run_once(wafer, label, claude=claude, cwd=SANDBOX_DIR, settings_path=settings_path,
                    context_isolation=isolation, timeout=timeout, runs_dir=runs_dir or RUNS_DIR)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="claude 에이전트로 웨이퍼 판정 조사 보고서 초안을 만든다.")
    ap.add_argument("--wafer", required=True, help="웨이퍼 ID")
    ap.add_argument("--label", required=True, help="기록 파일 이름에 붙일 라벨 (영문·숫자·_·-)")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC, help="시도당 초 (기본 %(default)s)")
    a = ap.parse_args(argv)
    try:
        summary_path, s = execute(a.wafer, a.label, a.timeout)
    except RunError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    jc = s["judgement_check"]
    print(f"원본 기록: {RUNS_DIR / s['raw_jsonl']}")
    print(f"요약: {summary_path}")
    print(f"claude 종료 코드 {s['claude']['exit_code']}, 시간 초과 {s['claude']['timed_out']}, "
          f"소요 {s['duration_sec']}초, 도구 호출 {s['checks']['tool_call_count']}회")
    print(f"REPORT_JSON 해석 {'성공' if s['report_json'] is not None else '실패: ' + str(s['report_parse_error'])}")
    print(f"판정 대조: get_judgement={jc['get_judgement']} / REPORT_JSON={jc['report_json']} "
          f"/ judgement_unchanged={jc['judgement_unchanged']}")
    print(f"검증: {s['validation_outcome']} (재작성 {s['rewrite_count']}회"
          + (f", 멈춘 이유: {s['rewrite_stopped_reason']}" if s["rewrite_stopped_reason"] else "") + ")")
    return 0 if s["claude"]["exit_code"] == 0 and not s["claude"]["timed_out"] else 1


if __name__ == "__main__":
    sys.exit(main())
