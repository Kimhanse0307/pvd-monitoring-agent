"""scripts/compare_fixed_procedure.py: 같은 입력 웨이퍼, 정답 파일 열지 않음, 동결 파일·criteria.json 해시 불변."""
from __future__ import annotations

import builtins
import copy
import importlib.util
import io
import json
import pathlib
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent_tools as at  # noqa: E402
import run_eval as rev  # noqa: E402
import score_eval as se  # noqa: E402

SCRIPT = ROOT / "scripts" / "compare_fixed_procedure.py"
_spec = importlib.util.spec_from_file_location("compare_fixed_procedure", SCRIPT)
cfp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cfp)

MANIFEST = ROOT / "runs" / "eval_20261209-144628_manifest.json"
CRITERIA = ROOT / "outputs" / "criteria.json"
FORBIDDEN = ("정확도", "성능", "정밀도", "오경보")


class BlockedRead(RuntimeError):
    pass


def _sha(path: Path) -> str:
    """동결 해시와 같은 방식(줄바꿈 CRLF→LF 정규화 후). OS 체크아웃 줄바꿈과 무관하게 같은 값."""
    return rev.file_sha256(path)


def _no_commit():
    return "test"


@pytest.fixture
def truth_blocked(monkeypatch):
    """이름에 truth 가 들어간 파일을 열면 BlockedRead. 연 파일 목록을 돌려준다."""
    opened = []

    def check(p):
        if isinstance(p, int):          # 파일 기술자
            return
        s = str(p) if isinstance(p, (str, bytes, pathlib.PurePath)) else str(getattr(p, "name", p))
        opened.append(s)
        if "truth" in s.lower():
            raise BlockedRead(f"정답 파일 읽기 시도: {s}")

    real_open, real_io_open, real_path_open, real_read_csv = builtins.open, io.open, pathlib.Path.open, pd.read_csv

    def open_(file, *a, **k):
        check(file)
        return real_open(file, *a, **k)

    def io_open(file, *a, **k):
        check(file)
        return real_io_open(file, *a, **k)

    def path_open(self, *a, **k):
        check(self)
        return real_path_open(self, *a, **k)

    def read_csv(path, *a, **k):
        check(path)
        return real_read_csv(path, *a, **k)

    monkeypatch.setattr(builtins, "open", open_)
    monkeypatch.setattr(io, "open", io_open)
    monkeypatch.setattr(pathlib.Path, "open", path_open)
    monkeypatch.setattr(pd, "read_csv", read_csv)
    at.clear_cache()
    yield opened
    at.clear_cache()


@pytest.fixture(scope="module")
def result():
    at.clear_cache()
    return cfp.build(MANIFEST, commit_hash=_no_commit)


# ---------------------------------------------------------------------------
# 같은 입력 웨이퍼
# ---------------------------------------------------------------------------
def test_same_wafers_as_eval(result):
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ev = result["input_evidence"]
    assert ev["scenario_wafers_manifest"] == se.SCENARIO_WAFERS == ev["scenario_wafers_score_eval"]
    for s in cfp.SCENARIOS:
        wafer = se.SCENARIO_WAFERS[s]
        sc = result["scenarios"][s]
        assert sc["wafer_id"] == wafer
        # 고정 절차의 웨이퍼 인자
        for step in sc["fixed"]["steps"]:
            if step["argv"] and "--wafer" in step["argv"]:
                assert step["argv"][step["argv"].index("--wafer") + 1] == wafer
        assert sc["fixed"]["metrics"]["neighbor"]["range_wafers"][-1] == wafer
        # 에이전트 쪽: 매니페스트의 eval_X1~X3 와 같은 웨이퍼
        assert [a["label"] for a in sc["agents"]] == [f"eval_{s}{i}" for i in (1, 2, 3)]
        assert all(a["wafer_id"] == wafer for a in sc["agents"])
        assert {e["wafer_id"] for e in m["runs"] if e["scenario"] == s} == {wafer}


def test_fixed_procedure_steps_and_reason(result):
    for s in cfp.SCENARIOS:
        steps = result["scenarios"][s]["fixed"]["steps"]
        assert [x["tool"] for x in steps] == ["get_judgement", "get_position_pattern", "get_neighbor_trend",
                                              "get_equipment_profile", "search_process_docs"]
        for i, x in enumerate(steps, start=1):
            assert x["argv"][-2:] == ["--reason", f"고정 절차 {i}단계"]
        assert steps[2]["argv"][3:5] == ["--n", "5"]
        assert steps[4]["argv"][1:5] == ["--query", "균일도 이탈 원인 확인 항목", "--k", "3"]


def test_manifest_wafer_mismatch_stops(tmp_path):
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    bad = copy.deepcopy(m)
    bad["runs"][0]["wafer_id"] = "S0001"
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(cfp.CheckError):
        cfp.build(p, runs_dir=ROOT / "runs", commit_hash=_no_commit)


def test_only_eval_labels_are_compared():
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    extra = copy.deepcopy(m)
    extra["runs"].append({**m["runs"][0], "label": "rewrite_demo_A", "summary": "agent_rewrite_demo_A_x_summary.json"})
    extra["runs"].append({**m["runs"][0], "label": "dev_A"})
    by_s = cfp.scenario_runs(extra)
    assert {s: [e["label"] for e in v] for s, v in by_s.items()} == {
        s: [f"eval_{s}{i}" for i in (1, 2, 3)] for s in cfp.SCENARIOS}


# ---------------------------------------------------------------------------
# 정답 파일을 열지 않음
# ---------------------------------------------------------------------------
def test_build_does_not_open_answer_file(truth_blocked):
    res = cfp.build(MANIFEST, commit_hash=_no_commit)
    assert res["scenarios"]["A"]["wafer_id"] == "S0116"
    assert not [p for p in truth_blocked if "truth" in p.lower()]
    assert any("sample_wafers_SYNTHETIC" in p for p in truth_blocked)   # 차단 장치가 실제로 걸려 있었는지


def test_blocker_catches_answer_file(truth_blocked):
    with pytest.raises(BlockedRead):
        se.ANSWER_PATH.read_text(encoding="utf-8")
    with pytest.raises(BlockedRead):
        pd.read_csv(se.ANSWER_PATH)


def test_source_has_no_answer_file_reference():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "truth" not in src.lower()
    assert "ANSWER_PATH" not in src and "answer_file_targets" not in src


# ---------------------------------------------------------------------------
# 동결 파일·criteria.json 해시 불변
# ---------------------------------------------------------------------------
def test_frozen_and_criteria_unchanged(tmp_path, monkeypatch):
    frozen = rev.load_frozen(rev.FROZEN_PATH)
    before = (rev.file_hashes(rev.ROOT), _sha(CRITERIA))
    monkeypatch.setattr(cfp, "OUT_JSON", tmp_path / "out.json")
    monkeypatch.setattr(cfp, "OUT_MD", tmp_path / "out.md")
    assert cfp.main(["--manifest", str(MANIFEST)]) == 0
    assert (rev.file_hashes(rev.ROOT), _sha(CRITERIA)) == before
    assert rev.changed_files(frozen, rev.ROOT) == []
    out = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    ev = out["input_evidence"]
    assert ev["criteria_json"]["sha256"] == _sha(CRITERIA)
    assert ev["sample_csv"]["sha256"] == _sha(at.SAMPLE_PATH)
    assert ev["frozen_check"]["changed"] == [] and ev["frozen_check"]["text"] == "동결 해시 일치: 10개 파일"
    md = (tmp_path / "out.md").read_text(encoding="utf-8")
    assert not [w for w in FORBIDDEN if w in md]


def test_committed_output_matches_recompute(result):
    """저장된 outputs/compare_fixed_procedure.json 이 지금 다시 계산한 값과 같은지(생성 시각·커밋 해시 제외)."""
    saved = json.loads(cfp.OUT_JSON.read_text(encoding="utf-8"))
    for s in cfp.SCENARIOS:
        assert saved["scenarios"][s] == json.loads(json.dumps(result["scenarios"][s], ensure_ascii=False))
    for k in ("manifest", "scenario_wafers_manifest", "sample_csv", "criteria_json", "frozen_check"):
        assert saved["input_evidence"][k] == result["input_evidence"][k]


# ---------------------------------------------------------------------------
# 지표 뽑기
# ---------------------------------------------------------------------------
def _trend(n_req, wafers, rise, repeat=None, order=1):
    return {"order": order, "tool": "get_neighbor_trend", "is_error": False,
            "result": {"n_requested": n_req, "n_previous_found": len(wafers) - 1,
                       "wafers": [{"wafer_id": w} for w in wafers],
                       "consecutive_rise_count": rise,
                       "repeat_positions": repeat or {"thickness": [], "resistance": []}}}


def test_rise_start_and_out_of_range():
    w = ["W1", "W2", "W3", "W4"]
    assert cfp.rise_start([{"wafer_id": x} for x in w], 1, "thickness")["start_wafer"] is None
    r = cfp.rise_start([{"wafer_id": x} for x in w], 2, "thickness")
    assert (r["start_wafer"], r["note"]) == ("W3", None)
    r = cfp.rise_start([{"wafer_id": x} for x in w], 4, "thickness")
    assert (r["start_wafer"], r["note"]) == ("W1", cfp.OUT_OF_RANGE)


def test_widest_trend_call_and_doc_union():
    calls = [
        _trend(5, ["a", "b", "c"], {"thickness": 3, "resistance": 1}, order=1),
        _trend(12, ["x", "a", "b", "c"], {"thickness": 3, "resistance": 1}, order=2),
        {"order": 3, "tool": "search_process_docs", "is_error": False,
         "result": {"results": [{"doc_id": "DOC-02"}, {"doc_id": "DOC-09"}]}},
        {"order": 4, "tool": "search_process_docs", "is_error": False, "result": {"results": [{"doc_id": "DOC-04"}]}},
        {"order": 5, "tool": "get_judgement", "is_error": False,
         "result": {"equipment": "e", "equipment_warning": True}},
    ]
    m = cfp.extract(calls, "A")
    assert m["neighbor"]["used_call_order"] == 2 and m["neighbor"]["n_previous_found"] == 3
    assert m["neighbor"]["rise_start"]["thickness"]["start_wafer"] == "a"
    assert m["neighbor"]["rise_start"]["thickness"]["note"] is None
    assert m["docs"]["retrieved"] == ["DOC-02", "DOC-04", "DOC-09"]
    assert m["docs"]["overlap"] == ["DOC-02", "DOC-04"] and m["docs"]["not_allowed"] == ["DOC-09"]
    assert m["judgement"]["equipment_warning"] is True


def test_fixed_tool_error_is_recorded_without_retry():
    seen = []

    def runner(argv):
        seen.append(argv[0])
        if argv[0] == "get_neighbor_trend":
            return json.dumps({"error": "실패"}, ensure_ascii=False), 1
        return at.run(argv)

    calls = cfp.run_fixed("S0116", runner)
    assert seen.count("get_neighbor_trend") == 1          # 재시도 없음
    m = cfp.extract(calls, "A")
    assert m["neighbor"]["status"] == cfp.ERROR
    assert cfp.table_row("고정 절차", m).count(cfp.ERROR) == 4


def test_judgement_error_skips_equipment_profile():
    def runner(argv):
        if argv[0] == "get_judgement":
            return json.dumps({"error": "실패"}, ensure_ascii=False), 1
        return at.run(argv)

    calls = cfp.run_fixed("S0116", runner)
    eq = next(c for c in calls if c["tool"] == "get_equipment_profile")
    assert eq["is_error"] and eq["argv"] is None
    assert cfp.extract(calls, "A")["judgement"]["status"] == cfp.ERROR
