"""runs/ 의 시나리오 A 개발 실행 기록에 현재 검증기를 돌린 결과를 runs/validator_dev_runs_A.json 에 저장한다.

    python scripts/validate_dev_runs.py

runs/agent_A_*_summary.json 을 모두 찾아 run_at 순서로 검증한다(실행 ID 를 코드에 고정하지 않는다).
읽는 파일은 이 실행 요약뿐이고, 실행 기록 파일은 고치지 않는다. 기록이 하나도 없으면 오류로 멈춘다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import validate_report as vr  # noqa: E402

RUNS_DIR = ROOT / "runs"
LABEL = "A"
OUT_NAME = f"validator_dev_runs_{LABEL}.json"
SUMMARY_SUFFIX = "_summary.json"
NOTE = ("시나리오 A 개발 실행 기록. 112336·113355·114509는 목록 번호 금지 문장을 넣기 전 프롬프트로 실행. "
        "결과는 현재 검증기(validate_report.py)로 다시 검증한 것이다.")


def run_id(path: Path) -> str:
    """실행 ID = 요약 파일 이름에서 '_summary.json' 을 뗀 것(agent_A_<YYYYMMDD-HHMMSS>)."""
    return path.name[: -len(SUMMARY_SUFFIX)]


def find_runs(runs_dir: Path = RUNS_DIR, label: str = LABEL) -> list[str]:
    """runs_dir 의 agent_<label>_*_summary.json 실행 ID 목록(run_at, 이름 순). 없으면 FileNotFoundError."""
    files = list(runs_dir.glob(f"agent_{label}_*{SUMMARY_SUFFIX}"))
    if not files:
        raise FileNotFoundError(f"{runs_dir} 에 시나리오 {label} 실행 기록(agent_{label}_*{SUMMARY_SUFFIX})이 없다")

    def key(p):
        try:
            run_at = json.loads(p.read_text(encoding="utf-8")).get("run_at") or ""
        except (OSError, json.JSONDecodeError):
            run_at = ""
        return run_at, p.name

    return [run_id(p) for p in sorted(files, key=key)]


def validate_runs(runs_dir: Path = RUNS_DIR, run_ids=None) -> list[dict]:
    """run_ids 의 실행을 검증한다. run_ids 를 주지 않으면 find_runs 로 찾은 실행 전부."""
    if run_ids is None:
        run_ids = find_runs(runs_dir)
    out = []
    for rid in run_ids:
        path = runs_dir / f"{rid}{SUMMARY_SUFFIX}"
        if not path.exists():
            raise FileNotFoundError(f"실행 기록이 없다: {path}")
        s = json.loads(path.read_text(encoding="utf-8"))
        res = vr.validate_report(s.get("report_json"), s.get("tool_calls"))
        out.append({"run_id": rid, "run_at": s.get("run_at"), "wafer_id": s.get("wafer_id"),
                    "passed": res["passed"], "mismatches": res["mismatches"]})
    return out


def main() -> int:
    try:
        runs = validate_runs()
    except FileNotFoundError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    doc = {"note": NOTE, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "validator": "validate_report.py", "runs": runs}
    out = RUNS_DIR / OUT_NAME
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for r in runs:
        print(f"{r['run_id']}: 통과 {r['passed']}, 불일치 {len(r['mismatches'])}건")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
