"""9회 평가 실행. 사람이 터미널에서 직접 실행한다(claude 유료 실행 9회 + 필요하면 재작성).

    python run_eval.py                      # 동결 확인 → 9회 실행 → 채점(score_eval) 까지
    python run_eval.py --check              # 동결 확인과 실행 계획만 보여 준다(claude 실행 안 함)
    python run_eval.py --freeze "<사유>"    # 평가 대상 파일 해시를 agent/FROZEN.json 에 다시 기록(2차 평가 전)

- 실행 전에 agent/FROZEN.json 의 해시와 지금 파일을 비교한다. 하나라도 다르면 실행하지 않고 다른 파일 이름을 보여 준다.
- 시나리오 A(S0116), B(S0025), C(S0119)를 A, B, C, A, B, C, A, B, C 순서로 1회씩 실행한다.
  실행은 run_agent.execute 를 그대로 쓰고, 라벨은 eval_A1, eval_B1, ... 형식이다.
- 한 번이 실패해도(종료 코드 오류, 시간 초과, 실행 오류) 기록하고 다음으로 넘어간다.
- 실행 목록과 동결 해시는 runs/eval_<시각>_manifest.json 에 남기고(실행마다 갱신), 끝나면 score_eval 로 채점한다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import run_agent as ra
import score_eval as se

ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"
FROZEN_PATH = ROOT / "agent" / "FROZEN.json"
FROZEN_FILES = (
    "agent/system_prompt.md", "agent_tools.py", "validate_report.py", "run_agent.py", "agent/tool_guard.py",
    "docs/DOC-01.md", "docs/DOC-02.md", "docs/DOC-03.md", "docs/DOC-04.md", "docs/DOC-05.md",
)
FREEZE_REASON = "9회 평가 전 동결"
SCENARIO_ORDER = ("A", "B", "C")
REPEATS = 3
STATUS_OK, STATUS_EXIT, STATUS_TIMEOUT, STATUS_ERROR = "완료", "종료 코드 오류", "시간 초과", se.STATUS_ERROR


class EvalError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 동결
# ---------------------------------------------------------------------------
HASH_ALGORITHM = "sha256 (줄바꿈 CRLF를 LF로 바꾼 뒤 계산)"


def file_sha256(path: Path) -> str:
    """줄바꿈만 다른 경우(git core.autocrlf 로 checkout 때 CRLF/LF 가 바뀜)는 같은 해시가 되도록 LF 로 맞춘 뒤 계산."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def file_hashes(root: Path, files=FROZEN_FILES) -> dict:
    """{상대 경로: sha256}. 없는 파일은 None."""
    out = {}
    for f in files:
        p = Path(root) / f
        out[f] = file_sha256(p) if p.is_file() else None
    return out


def freeze(root: Path, path: Path, reason: str = FREEZE_REASON, now: datetime | None = None) -> dict:
    hashes = file_hashes(root)
    missing = [f for f, h in hashes.items() if h is None]
    if missing:
        raise EvalError("동결할 파일이 없다: " + ", ".join(missing))
    doc = {"reason": reason, "frozen_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
           "algorithm": HASH_ALGORITHM, "files": hashes}
    Path(path).write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return doc


def load_frozen(path: Path) -> dict:
    if not Path(path).is_file():
        raise EvalError(f"동결 파일이 없다: {path}")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def changed_files(frozen: dict, root: Path) -> list[str]:
    """동결 해시와 다른 파일(없어진 파일, 동결 목록에서 빠진 파일 포함)."""
    stored = frozen.get("files") or {}
    names = list(dict.fromkeys([*FROZEN_FILES, *stored]))
    current = file_hashes(root, names)
    return [f for f in names if stored.get(f) is None or current[f] != stored[f]]


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------
def eval_plan() -> list[dict]:
    plan = []
    for rep in range(1, REPEATS + 1):
        for s in SCENARIO_ORDER:
            plan.append({"index": len(plan) + 1, "scenario": s, "wafer_id": se.SCENARIO_WAFERS[s],
                         "label": f"eval_{s}{rep}"})
    return plan


def run_one(p: dict, execute, timeout: int) -> dict:
    entry = {**p, "status": None, "summary": None, "exit_code": None, "timed_out": None,
             "validation_outcome": None, "error": None}
    try:
        path, s = execute(p["wafer_id"], p["label"], timeout)
    except Exception as e:                       # 한 번이 실패해도 기록하고 다음으로 넘어간다
        entry.update(status=STATUS_ERROR, error=f"{type(e).__name__}: {e}")
        return entry
    c = s.get("claude") or {}
    entry.update(summary=Path(path).name, exit_code=c.get("exit_code"), timed_out=c.get("timed_out"),
                 validation_outcome=s.get("validation_outcome"))
    entry["status"] = STATUS_TIMEOUT if c.get("timed_out") else (STATUS_EXIT if c.get("exit_code") != 0
                                                                 else STATUS_OK)
    return entry


def _write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def new_manifest_path(runs_dir: Path, when: datetime) -> Path:
    runs_dir.mkdir(parents=True, exist_ok=True)
    stem = f"eval_{when.strftime('%Y%m%d-%H%M%S')}_manifest"
    for i in range(1, 100):
        p = runs_dir / (f"{stem}.json" if i == 1 else f"{stem}-{i}.json")
        try:
            with open(p, "x", encoding="utf-8"):
                return p
        except FileExistsError:
            continue
    raise EvalError("새 매니페스트 파일 이름을 만들지 못했다")


def run_eval(root: Path, frozen_path: Path, runs_dir: Path, execute, timeout: int,
             answer_path: Path = se.ANSWER_PATH) -> tuple[Path, dict]:
    frozen = load_frozen(frozen_path)
    changed = changed_files(frozen, root)
    if changed:
        raise EvalError("동결 뒤 바뀐 파일이 있어 실행하지 않는다: " + ", ".join(changed))
    started = datetime.now().astimezone()
    mpath = new_manifest_path(runs_dir, started)
    manifest = {"note": "9회 평가 실행 기록(가상 샘플 데이터). 동결 해시를 확인한 뒤 실행했다.",
                "started_at": started.isoformat(timespec="seconds"), "finished_at": None,
                "frozen": frozen, "hash_check_before": {"changed": changed}, "hash_check_after": None, "runs": []}
    _write(mpath, manifest)
    plan = eval_plan()
    for p in plan:
        print(f"[{p['index']}/{len(plan)}] {p['label']} ({p['wafer_id']}) 실행", flush=True)
        entry = run_one(p, execute, timeout)
        manifest["runs"].append(entry)
        _write(mpath, manifest)                  # 중간에 멈춰도 그때까지의 기록이 남도록 매번 저장
        print(f"    -> {entry['status']}, 검증 {entry['validation_outcome']}"
              + (f", {entry['error']}" if entry["error"] else ""), flush=True)
    manifest["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    manifest["hash_check_after"] = {"changed": changed_files(frozen, root)}
    _write(mpath, manifest)
    return mpath, se.score_and_write(mpath, runs_dir, answer_path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="9회 평가 실행 (claude 유료 실행)")
    ap.add_argument("--check", action="store_true", help="동결 확인과 실행 계획만 (claude 실행 안 함)")
    ap.add_argument("--freeze", metavar="사유", help="평가 대상 파일 해시를 agent/FROZEN.json 에 다시 기록")
    ap.add_argument("--timeout", type=int, default=ra.DEFAULT_TIMEOUT_SEC, help="시도당 초 (기본 %(default)s)")
    a = ap.parse_args(argv)
    try:
        if a.freeze:
            doc = freeze(ROOT, FROZEN_PATH, a.freeze)
            print(f"동결: {FROZEN_PATH} ({doc['frozen_at']}, {doc['reason']})")
            return 0
        changed = changed_files(load_frozen(FROZEN_PATH), ROOT)
        if changed:
            print("동결 뒤 바뀐 파일이 있어 실행하지 않는다(2차 평가가 필요함):", file=sys.stderr)
            for f in changed:
                print(f"  - {f}", file=sys.stderr)
            return 1
        print(f"동결 해시 일치: {len(FROZEN_FILES)}개 파일")
        if a.check:
            for p in eval_plan():
                print(f"  [{p['index']}] {p['label']} {p['wafer_id']}")
            return 0
        mpath, res = run_eval(ROOT, FROZEN_PATH, RUNS_DIR, ra.execute, a.timeout)
    except EvalError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    print(f"매니페스트: {mpath}")
    for k, name in se.ITEMS:
        print(f"{name}: " + ", ".join(f"{s} {res['counts'][k][s]['passed']}/{res['counts'][k][s]['total']}"
                                      for s in se.SCENARIOS))
    print(f"채점: {RUNS_DIR / se.OUT_JSON_NAME}, {RUNS_DIR / se.OUT_MD_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
