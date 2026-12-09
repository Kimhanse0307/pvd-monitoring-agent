"""에이전트 실행 전용 PreToolUse 훅: `python agent_tools.py <도구> ...` 명령만 통과시킨다.

run_agent.py가 claude를 띄울 때 `--settings agent/guard_settings.json`으로 붙인다(설정 파일은 고치지 않음).
로컬 설정의 넓은 허용 규칙(예: python 명령 전체)이 있어도 이 훅이 먼저 막는다.

훅 입력(JSON)을 stdin으로 받아, 허용이면 종료 코드 0, 차단이면 종료 코드 2와 stderr 사유를 낸다.
입력을 해석하지 못하는 등 어떤 오류든 차단(2)으로 끝낸다.

인자(`--reason "..."` 포함)는 따옴표 안에 한국어·공백·쉼표·마침표·가운뎃점을 쓸 수 있다.
셸 특수문자(FORBIDDEN_CHARS)는 따옴표 안에서도 막는다(Bash·PowerShell 은 따옴표 안에서도 $, 백틱 등을 해석함).
"""
import json
import shlex
import sys

SHELL_TOOLS = ("Bash", "PowerShell")
AGENT_TOOLS = ("get_judgement", "get_neighbor_trend", "get_equipment_profile", "get_position_pattern",
               "search_process_docs")
# 명령 연결·치환·리다이렉트·식 평가(Bash, PowerShell)에 쓰이는 문자
FORBIDDEN_CHARS = frozenset(";&|<>`$(){}\n\r")
EXIT_BLOCK = 2


def check_command(command) -> tuple[bool, str]:
    """(허용 여부, 사유)."""
    if not isinstance(command, str) or not command.strip():
        return False, "빈 명령"
    bad = sorted(set(command) & FORBIDDEN_CHARS)
    if bad:
        return False, "허용하지 않는 문자 " + " ".join(repr(c) for c in bad) + " (인자와 --reason 안에서도 쓸 수 없음)"
    try:
        tokens = shlex.split(command)
    except ValueError as e:
        return False, f"명령 해석 실패: {e}"
    if len(tokens) < 3 or tokens[0] != "python" or tokens[1] != "agent_tools.py":
        return False, "python agent_tools.py <도구> 형식이 아님"
    if tokens[2] not in AGENT_TOOLS:
        return False, f"알 수 없는 도구 {tokens[2]}"
    return True, "허용"


def check_hook_input(data) -> tuple[bool, str]:
    if not isinstance(data, dict):
        return False, "훅 입력이 객체가 아님"
    tool = data.get("tool_name")
    if tool not in SHELL_TOOLS:
        return False, f"{tool} 도구는 이 실행에서 쓸 수 없음"
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return False, "tool_input 없음"
    return check_command(tool_input.get("command"))


def main() -> int:
    try:
        ok, reason = check_hook_input(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as e:  # noqa: BLE001 — 훅은 어떤 오류든 차단으로 끝낸다
        ok, reason = False, f"훅 입력 해석 실패({type(e).__name__})"
    if ok:
        return 0
    msg = f"차단: {reason}. 쓸 수 있는 것은 python agent_tools.py <도구> 명령뿐이다.\n"
    sys.stderr.buffer.write(msg.encode("utf-8"))
    sys.stderr.flush()
    return EXIT_BLOCK


if __name__ == "__main__":
    sys.exit(main())
