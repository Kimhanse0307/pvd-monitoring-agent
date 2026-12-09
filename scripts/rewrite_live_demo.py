"""검증기 재작성 루프 실제 동작 시연 (사람이 터미널에서 실행. claude 를 부르므로 유료).

    python scripts/rewrite_live_demo.py

- 대상 웨이퍼 S0116, 라벨 rewrite_demo_A. run_agent.execute 를 그대로 부른다. 실행 폴더, 격리 검사, 훅, 재작성 루프가
  모두 평소와 같다.
- 평소와 다른 점은 하나다. 첫 REPORT_JSON 을 검증하기 직전에만 report_text 의 실수 하나(used_values 에 있는 값)를
  다른 값으로 바꿔 넣는다.
  - 바꿀 값은 scripts/make_blocked_case.pick_injection 이 고른다(소수 둘째 자리 +0.08, 예: 0.3976 → 0.4776).
  - 이 프로세스 안에서 run_agent 가 쓰는 검증기 자리(run_agent.vr)만 감싸고 끝나면 되돌린다.
  - 동결 대상 파일(run_agent.py 포함)은 고치지 않는다.
- 그 뒤는 run_agent 의 재작성 루프가 평소대로 동작한다. 불일치 목록을 담아 같은 세션에 재작성을 요청한다.
- 결과 summary(runs/agent_rewrite_demo_A_<시각>_summary.json)에 다음을 더해 저장한다.
  - note
  - injected: 바꾼 값, 원래 값, 도구, 필드 경로, 바꾸기 전 원본 보고서의 검증 결과.
  - frozen_hash_check: 실행 전후 동결 해시 확인 결과.
- 실행 전에 동결 해시가 다르면 실행하지 않는다.
- 이 기록은 9회 평가에 넣지 않는다. score_eval 과 화면 1 영역 C 는 세지 않고, 화면 3 목록에는 '시연(주입)'으로 나온다.
"""
from __future__ import annotations

import argparse
import json
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import make_blocked_case as mbc  # noqa: E402
import run_agent as ra  # noqa: E402
import run_eval as rev  # noqa: E402
import validate_report as vr  # noqa: E402

WAFER = "S0116"
LABEL = "rewrite_demo_A"
NOTE = ("검증기 재작성 루프 시연. 첫 보고서의 오류는 스크립트가 일부러 넣은 것이며 에이전트가 만든 것이 아님. "
        "9회 평가에 포함하지 않음")
NOT_CALLED = "검증이 한 번도 불리지 않음(REPORT_JSON 검증 전에 실행이 끝남)"


class DemoError(RuntimeError):
    pass


def inject_into_report(report, tool_calls: list) -> dict:
    """report_text 의 실수 하나를 바꿔 넣는다(report 를 제자리에서 고침). 무엇을 바꿨는지 돌려준다."""
    if not isinstance(report, dict) or not isinstance(report.get("report_text"), str):
        return {"applied": False, "reason": "첫 시도에 해석된 REPORT_JSON(report_text)이 없음"}
    before = vr.validate_report(report, tool_calls)          # 바꾸기 전 에이전트 원본의 검증 결과
    try:
        inj = mbc.pick_injection(report, tool_calls)
    except mbc.CaseError as e:
        return {"applied": False, "reason": str(e), "original_report_validation": before}
    text = report["report_text"]
    report["report_text"] = text[:inj["start"]] + inj["injected_text_value"] + text[inj["end"]:]
    loc = inj["location"] or {}
    return {
        "applied": True,
        "attempt": 1,
        "injected_text_value": inj["injected_text_value"],   # 바꿔 넣은 값
        "original_text_value": inj["original_text_value"],   # 에이전트가 보고서에 썼던 값
        "original_value": inj["tool_value"],                 # 도구가 돌려준 값(used_values 에 적힌 값)
        "tool": inj["tool"],
        "call_order": loc.get("call_order"),
        "field_path": loc.get("path"),
        "report_text_offset": inj["start"],
        "original_report_validation": before,
    }


class FirstReportInjector:
    """run_agent 가 쓰는 검증기 자리에 끼운다. 첫 validate_report 호출 직전에만 보고서에 오류를 넣고,
    검증 자체와 나머지 속성(FALLBACK_MESSAGE 등)은 validate_report 모듈 그대로다."""

    def __init__(self, real=vr):
        self._real = real
        self.injected = None

    def __getattr__(self, name):
        return getattr(self._real, name)

    def validate_report(self, report, tool_calls):
        if self.injected is None:
            self.injected = inject_into_report(report, tool_calls)
        return self._real.validate_report(report, tool_calls)


@contextmanager
def injecting(module=ra):
    """이 블록 안에서만 module.vr 를 FirstReportInjector 로 바꾼다."""
    saved = module.vr
    injector = FirstReportInjector(saved)
    module.vr = injector
    try:
        yield injector
    finally:
        module.vr = saved


def run_demo(execute=None, root: Path = ROOT, frozen_path: Path = rev.FROZEN_PATH, runs_dir: Path | None = None,
             timeout: int = ra.DEFAULT_TIMEOUT_SEC) -> tuple[Path, dict]:
    """동결 확인 → (주입을 켠 채) run_agent.execute → 동결 재확인 → summary 에 note·injected·동결 확인을 더해 저장."""
    execute = execute or ra.execute
    try:
        frozen = rev.load_frozen(frozen_path)
    except rev.EvalError as e:
        raise DemoError(str(e)) from e
    before = rev.changed_files(frozen, root)
    if before:
        raise DemoError("동결 해시가 다른 파일이 있어 실행하지 않는다: " + ", ".join(before))
    with injecting() as injector:
        summary_path, summary = execute(WAFER, LABEL, timeout=timeout, runs_dir=runs_dir)
    after = rev.changed_files(frozen, root)
    doc = {"note": NOTE,
           "injected": injector.injected or {"applied": False, "reason": NOT_CALLED},
           "frozen_hash_check": {"frozen_at": frozen.get("frozen_at"), "algorithm": frozen.get("algorithm"),
                                 "before_run": {"changed": before}, "after_run": {"changed": after}},
           **summary}
    Path(summary_path).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return Path(summary_path), doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="검증기 재작성 루프 시연: 첫 보고서에 수치 오류 하나를 넣고 루프가 고치는지 본다.")
    ap.add_argument("--timeout", type=int, default=ra.DEFAULT_TIMEOUT_SEC, help="시도당 초 (기본 %(default)s)")
    a = ap.parse_args(argv)
    try:
        path, s = run_demo(timeout=a.timeout)
    except (DemoError, ra.RunError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    inj = s["injected"]
    if inj.get("applied"):
        print(f"주입: {inj['original_text_value']} -> {inj['injected_text_value']} "
              f"(도구 {inj['tool']}, 호출 {inj['call_order']}번 {inj['field_path']})")
    else:
        print(f"주입하지 못함: {inj.get('reason')}")
    for att in s.get("attempts") or []:
        v = att["validation"]
        status = "통과" if v["passed"] else f"불일치 {len(v['mismatches'])}건"
        print(f"시도 {att['attempt']}: {status}")
    fh = s["frozen_hash_check"]
    print(f"검증 결과: {s.get('validation_outcome')} (재작성 {s.get('rewrite_count')}회)")
    print(f"동결 해시: 실행 전 바뀐 파일 {fh['before_run']['changed'] or '없음'}, "
          f"실행 후 바뀐 파일 {fh['after_run']['changed'] or '없음'}")
    print(f"-> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
