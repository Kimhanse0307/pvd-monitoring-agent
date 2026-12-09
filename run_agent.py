"""에이전트 실행기: claude CLI에 웨이퍼 한 장의 판정 조사를 맡기고 기록을 runs/에 남긴다.

    python run_agent.py --wafer <웨이퍼ID> --label <라벨> [--timeout 초]

- claude 출력(stream-json)을 runs/agent_<라벨>_<YYYYMMDD-HHMMSS>.jsonl 에 받은 그대로 저장한다.
- 같은 이름의 _summary.json 에 도구 호출, [SELECT_REASON] 줄, REPORT_JSON, 판정 대조, 소요 시간을 정리한다.
- 실행마다 새 파일을 만든다(배타적 생성). 이전 실행 기록은 지우거나 덮어쓰지 않는다.
- runs/ 는 outputs/ 와 별도다. 이 스크립트가 읽는 것은 agent/ 의 시스템 프롬프트·훅 파일과
  웨이퍼 확인용 에이전트 도구(get_judgement)뿐이다.

에이전트가 쓸 수 있는 명령은 `python agent_tools.py <도구>`뿐이다.
  - --allowedTools 로 그 명령만 허용, --disallowedTools 로 파일·웹·검색 도구 금지, --tools 로 셸 도구만 노출
  - --permission-mode dontAsk: 허용되지 않은 호출은 묻지 않고 거부
  - --settings agent/guard_settings.json: PreToolUse 훅(agent/tool_guard.py)이 그 밖의 명령을 실행 전에 차단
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

ROOT = Path(__file__).resolve().parent
AGENT_DIR = ROOT / "agent"
SYSTEM_PROMPT_PATH = AGENT_DIR / "system_prompt.md"
GUARD_SETTINGS_PATH = AGENT_DIR / "guard_settings.json"
GUARD_SCRIPT_PATH = AGENT_DIR / "tool_guard.py"
RUNS_DIR = ROOT / "runs"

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


def build_command(claude: str, wafer: str) -> list[str]:
    return [
        claude, "-p", USER_MESSAGE.format(wafer=wafer),
        "--output-format", "stream-json", "--verbose",
        "--allowedTools", *ALLOWED_TOOL_RULES,
        "--disallowedTools", *DISALLOWED_TOOLS,
        "--tools", BUILTIN_TOOLS,
        "--permission-mode", PERMISSION_MODE,
        "--max-turns", str(MAX_TURNS),
        "--system-prompt-file", str(SYSTEM_PROMPT_PATH),
        "--settings", str(GUARD_SETTINGS_PATH),
        "--strict-mcp-config",
    ]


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


def describe_tool_use(block: dict, order: int) -> dict:
    name = block.get("name")
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    command = inp.get("command") if name in guard.SHELL_TOOLS else None
    call = {"order": order, "tool_use_id": block.get("id"), "shell_tool": name, "command": command,
            "tool": None, "args": None}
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


def summarize_events(events: list[dict], wafer: str) -> dict:
    texts, calls, by_id, reasons = [], [], {}, []
    pending_reason = None
    init, result_ev = None, None
    for ev in events:
        typ = ev.get("type")
        if typ == "system" and ev.get("subtype") == "init":
            init = ev
        elif typ == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text = block.get("text") or ""
                    texts.append(text)
                    found = _select_lines(text)
                    reasons.extend(found)
                    if found:
                        pending_reason = found[-1]
                elif block.get("type") == "tool_use":
                    call = describe_tool_use(block, order=len(calls) + 1)
                    call["select_reason"] = pending_reason
                    pending_reason = None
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
        "select_reasons": reasons,
        **report,
        "judgement_check": judgement_check(calls, report["report_json"], wafer),
        "checks": {
            "tool_call_count": len(calls),
            "first_call_is_get_judgement": bool(calls) and calls[0]["tool"] == "get_judgement",
            "select_reason_before_every_call": bool(calls) and all(c["select_reason"] for c in calls),
            "all_commands_allowed": all(c["allowed_command"] for c in calls),
        },
        "result": None if result_ev is None else {k: result_ev.get(k) for k in RESULT_KEYS},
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


def run_once(wafer: str, label: str, *, claude: str, runs_dir: Path = RUNS_DIR,
             timeout: int = DEFAULT_TIMEOUT_SEC, popen=subprocess.Popen, now=None) -> tuple[Path, dict]:
    started = now or datetime.now().astimezone()
    jsonl_path, summary_path, fh = open_run_files(runs_dir, label, started)
    cmd = build_command(claude, wafer)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    lines, err_chunks, timed_out = [], [], [False]
    t0 = time.monotonic()
    with fh:
        proc = popen(cmd, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, env=env)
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
    duration = time.monotonic() - t0
    stderr = b"".join(c for c in err_chunks if c).decode("utf-8", errors="replace")

    summary = {
        "run_at": started.isoformat(timespec="seconds"),
        "label": label,
        "wafer_id": wafer,
        "duration_sec": round(duration, 3),
        "raw_jsonl": jsonl_path.name,
        "claude": {"path": claude, "args": cmd[1:], "exit_code": exit_code, "timed_out": timed_out[0],
                   "stderr_tail": stderr[-STDERR_TAIL_CHARS:]},
        "system_prompt_sha256": _sha256(SYSTEM_PROMPT_PATH),
        **summarize_lines(lines, wafer),
    }
    with open(summary_path, "x", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return summary_path, summary


def check_wafer(wafer: str) -> None:
    """에이전트 도구로 웨이퍼가 있는지 먼저 확인한다(유료 실행 낭비 방지)."""
    import agent_tools
    text, code = agent_tools.run(["get_judgement", "--wafer", wafer])
    if code != 0:
        raise RunError(f"웨이퍼 {wafer}: {json.loads(text).get('error')}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="claude 에이전트로 웨이퍼 판정 조사 보고서 초안을 만든다.")
    ap.add_argument("--wafer", required=True, help="웨이퍼 ID")
    ap.add_argument("--label", required=True, help="기록 파일 이름에 붙일 라벨 (영문·숫자·_·-)")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC, help="초 (기본 %(default)s)")
    a = ap.parse_args(argv)
    try:
        for name, v in (("wafer", a.wafer), ("label", a.label)):
            if not ID_RE.fullmatch(v):
                raise RunError(f"--{name} 는 영문·숫자·_·- 만 쓸 수 있다: {v!r}")
        for p in (SYSTEM_PROMPT_PATH, GUARD_SETTINGS_PATH, GUARD_SCRIPT_PATH):
            if not p.is_file():
                raise RunError(f"파일이 없다: {p}")
        check_wafer(a.wafer)
        claude = find_claude()
        summary_path, s = run_once(a.wafer, a.label, claude=claude, timeout=a.timeout)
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
    return 0 if s["claude"]["exit_code"] == 0 and not s["claude"]["timed_out"] else 1


if __name__ == "__main__":
    sys.exit(main())
