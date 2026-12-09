"""개발 실행 기록 3회(시나리오 A)에 현재 검증기를 돌린 결과를 runs/validator_dev_runs_A.json 에 저장한다.

    python scripts/validate_dev_runs.py

읽는 파일은 아래 DEV_RUNS 의 실행 요약뿐이고, 실행 기록 파일은 고치지 않는다. 하나라도 없으면 오류로 멈춘다.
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
OUT_NAME = "validator_dev_runs_A.json"
DEV_RUNS = ("agent_A_20261209-112336", "agent_A_20261209-113355", "agent_A_20261209-114509")
NOTE = ("개발 실행 기록이다. 시스템 프롬프트와 도구를 다듬는 동안 돌린 시나리오 A 실행 3회이며, 시연 결과가 아니다. "
        "세 실행 모두 report_text 의 숫자 목록 번호를 금지하는 문장을 시스템 프롬프트에 넣기 전에 실행했다. "
        "결과는 현재 검증기(validate_report.py)로 다시 검증한 것이다.")


def validate_runs(runs_dir: Path = RUNS_DIR, run_ids=DEV_RUNS) -> list[dict]:
    out = []
    for rid in run_ids:
        path = runs_dir / f"{rid}_summary.json"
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
