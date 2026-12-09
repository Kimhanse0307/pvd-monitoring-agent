"""agent_tools.py 검증.

- 정답 파일은 테스트가 시나리오 웨이퍼를 고를 때만, 차단을 켜기 전에 읽는다.
- samples/, outputs/, docs/ 는 읽기만 한다.
"""
import builtins
import copy
import json
import os
import pathlib
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent_tools as at  # noqa: E402
import pvd_core as pc  # noqa: E402

SAMPLES = ROOT / "samples" / "sample_wafers_SYNTHETIC.csv"
ANSWER_FILE = ROOT / "samples" / "sample_truth_SYNTHETIC.csv"
CRITERIA = ROOT / "outputs" / "criteria.json"
DOCS = sorted((ROOT / "docs").glob("DOC-0*.md"))
TOOL_SRC = ROOT / "agent_tools.py"
DOC_QUERY = "재측정 가장자리 추세"


class BlockedRead(RuntimeError):
    pass


@pytest.fixture(scope="module")
def scenario():
    """차단을 켜기 전에 정답 파일에서 시나리오 웨이퍼를 고른다. {sid: [(wafer_id, equipment, role), ...]}"""
    ans = pd.read_csv(ANSWER_FILE)
    w = pd.read_csv(SAMPLES)[["wafer_id", "equipment", "runstart"]]
    m = w.merge(ans, on="wafer_id").sort_values("runstart")
    out = {}
    for sid in ("A", "B", "C"):
        sc = m[m["scenario_id"] == sid]
        out[sid] = list(zip(sc["wafer_id"], sc["equipment"], sc["scenario_role"]))
    assert {k: len(v) for k, v in out.items()} == {"A": 3, "B": 6, "C": 6}
    return out


def _target(scenario, sid):
    return next(w for w, _, role in scenario[sid] if role == "target")


TEST_REASON = "테스트 호출, 이유 확인."
TOOL_ARGS = {                                                   # 도구별 최소 인자 (--reason 제외)
    "get_judgement": ["--wafer", "S0116"],
    "get_neighbor_trend": ["--wafer", "S0116"],
    "get_equipment_profile": ["--equipment", "equipment_6"],
    "get_position_pattern": ["--wafer", "S0116"],
    "search_process_docs": ["--query", "재측정"],
}


def _call(*argv, reason=TEST_REASON):
    """at.run 호출. --reason 은 필수라 기본으로 붙인다(reason=None 이면 붙이지 않음)."""
    extra = [] if reason is None else ["--reason", reason]
    text, code = at.run([*argv, *extra])
    return json.loads(text), code


@pytest.fixture
def block_answer_file(monkeypatch):
    """open, Path.open, pandas.read_csv 에서 경로에 'truth' 가 들어가면 예외. 연 경로를 기록한다."""
    opened = []

    def check(p):
        s = os.fsdecode(p) if isinstance(p, (str, bytes, os.PathLike)) else ""
        if s:
            opened.append(str(Path(s).resolve()))
        if "truth" in s.lower():
            raise BlockedRead(f"정답 파일 읽기 시도: {s}")

    real_open, real_path_open, real_read_csv = builtins.open, pathlib.Path.open, pd.read_csv

    def open_(file, *a, **k):
        check(file)
        return real_open(file, *a, **k)

    def path_open(self, *a, **k):
        check(self)
        return real_path_open(self, *a, **k)

    def read_csv(path, *a, **k):
        check(path)
        return real_read_csv(path, *a, **k)

    monkeypatch.setattr(builtins, "open", open_)
    monkeypatch.setattr(pathlib.Path, "open", path_open)
    monkeypatch.setattr(pd, "read_csv", read_csv)
    at.clear_cache()
    yield opened
    at.clear_cache()


# ---------------------------------------------------------------------------
# 정답 파일 분리
# ---------------------------------------------------------------------------
def test_source_has_no_answer_file_reference():
    src = TOOL_SRC.read_text(encoding="utf-8")
    assert "sample_truth" not in src
    assert "truth" not in src.lower()


def test_all_tools_run_on_scenario_wafers_with_answer_file_blocked(scenario, block_answer_file):
    with pytest.raises(BlockedRead):   # 차단이 실제로 켜져 있는지
        pd.read_csv(ANSWER_FILE)
    with pytest.raises(BlockedRead):
        open(ANSWER_FILE, encoding="utf-8")
    with pytest.raises(BlockedRead):
        ANSWER_FILE.open(encoding="utf-8")
    block_answer_file.clear()

    n_calls = 0
    for sid, rows in scenario.items():
        for wid, eq, _ in rows:
            for argv in (["get_judgement", "--wafer", wid],
                         ["get_neighbor_trend", "--wafer", wid],
                         ["get_equipment_profile", "--equipment", eq],
                         ["get_position_pattern", "--wafer", wid],
                         ["search_process_docs", "--query", DOC_QUERY]):
                out, code = _call(*argv)
                assert code == 0 and "error" not in out, (argv, out)
                n_calls += 1
    assert n_calls == 15 * 5

    allowed = {str(SAMPLES.resolve()), str(CRITERIA.resolve())} | {str(p.resolve()) for p in DOCS}
    in_project = {p for p in block_answer_file if p.startswith(str(ROOT))}
    assert in_project, "도구가 파일을 읽지 않음 (캐시가 비워지지 않았을 수 있음)"
    assert in_project <= allowed, in_project - allowed
    assert {str(SAMPLES.resolve()), str(CRITERIA.resolve())} <= in_project
    assert any(p.endswith(".md") for p in in_project)


def test_read_guard_rejects_other_paths():
    for p in (ROOT / "data" / "apc_spc_AlCu_inputs_outputs.csv", ROOT / "docs" / "other.md",
              ROOT / "outputs" / "roles.json"):
        with pytest.raises(at.ToolError):
            at._allowed(p)


# ---------------------------------------------------------------------------
# 근거 문서
# ---------------------------------------------------------------------------
def test_docs_have_no_digits_after_removing_doc_id():
    assert [p.name for p in DOCS] == [f"DOC-0{i}.md" for i in range(1, 6)]
    for p in DOCS:
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"\d", re.sub(r"DOC-0\d", "", text)), p.name


def test_docs_format():
    for p in DOCS:
        lines = p.read_text(encoding="utf-8").splitlines()
        assert re.match(rf"^# {p.stem} \S", lines[0])
        heads = [ln for ln in lines if ln.startswith("## ")]
        expected = ["## 요약", "## 확인할 것"]
        if p.stem == "DOC-03":
            expected = ["## 요약", "## 이 프로젝트에서의 쓰임", "## 확인할 것"]
        assert heads == expected, p.name


def test_search_process_docs():
    out, code = _call("search_process_docs", "--query", "가장자리 보정")
    assert code == 0
    assert out["results"][0]["doc_id"] == "DOC-02"
    assert set(out["results"][0]) >= {"doc_id", "title", "summary", "check_items"}
    assert "가장자리 보정 적용 여부" in out["results"][0]["check_items"]
    scores = [r["score"] for r in out["results"]]
    assert scores == sorted(scores, reverse=True) and len(scores) <= 3
    none, code = _call("search_process_docs", "--query", "xqzv wkjp")   # 문서와 겹치는 bigram 없음
    assert code == 0 and none["results"] == []
    usage, _ = _call("search_process_docs", "--query", "관리도", "--k", "1")
    assert usage["results"][0]["doc_id"] == "DOC-03" and usage["results"][0]["project_usage"]


# ---------------------------------------------------------------------------
# get_neighbor_trend
# ---------------------------------------------------------------------------
def test_neighbor_trend_default_n_and_limit(scenario):
    wid = _target(scenario, "C")
    out, code = _call("get_neighbor_trend", "--wafer", wid)
    assert code == 0 and out["n_requested"] == 5
    assert out["n_previous_found"] == 5 and len(out["wafers"]) == 6
    assert out["wafers"][-1]["wafer_id"] == wid and out["wafers"][-1]["is_target"]
    err, code = _call("get_neighbor_trend", "--wafer", wid, "--n", "21")
    assert code == 1 and "error" in err and set(err) == {"error"}
    ok, code = _call("get_neighbor_trend", "--wafer", wid, "--n", "20")
    assert code == 0 and ok["n_requested"] == 20


def _direct_rise_count(wafer_id: str, metric: str, n: int = 5) -> int:
    """샘플 CSV 값에서 직접 계산: 같은 장비 직전 n장 + 대상의 지표 B, 대상에서 끝나는 연속 증가 장수."""
    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    df = pd.read_csv(SAMPLES)
    df["_t"] = pd.to_datetime(df["runstart"])
    eq = df.loc[df["wafer_id"] == wafer_id, "equipment"].iloc[0]
    same = df[df["equipment"] == eq].sort_values(["_t", "wafer_id"]).reset_index(drop=True)
    k = int(same.index[same["wafer_id"] == wafer_id][0])
    win = same.iloc[max(0, k - n):k + 1]
    cols = at.COLS[metric]
    b = pc.uniformity_rel_fixed(win[cols], crit[metric]["position_stats"]).to_numpy()
    count = 1
    for i in range(len(b) - 1, 0, -1):
        if not (np.isfinite(b[i - 1]) and b[i] > b[i - 1]):
            break
        count += 1
    return count


def test_scenario_C_rise_count_matches_direct_calculation(scenario):
    wid = _target(scenario, "C")
    out, _ = _call("get_neighbor_trend", "--wafer", wid)
    direct = _direct_rise_count(wid, "thickness")
    assert out["consecutive_rise_count"]["thickness"] == direct
    assert direct == 6


def test_scenario_A_repeat_positions(scenario):
    out, _ = _call("get_neighbor_trend", "--wafer", _target(scenario, "A"))
    assert {"position": 9, "count": 3} in out["repeat_positions"]["resistance"]
    pat, _ = _call("get_position_pattern", "--wafer", _target(scenario, "A"))
    assert pat["outlier_positions"]["resistance"] == [9]
    assert pat["z"]["resistance"][8] == pytest.approx(6.0, abs=1e-6)
    assert pat["co_outlier"] is False


def test_scenario_B_judgement_and_equipment_sources(scenario):
    wid = _target(scenario, "B")
    j, _ = _call("get_judgement", "--wafer", wid)
    assert j["wafer_decision"] == "anomaly" and j["equipment_warning"] is True
    assert j["rule_fingerprint"] == {"match": True, "stored": "5367eb1e5370", "current": "5367eb1e5370"}
    eq = next(e for w, e, _ in scenario["B"] if w == wid)
    prof, _ = _call("get_equipment_profile", "--equipment", eq)
    assert set(prof) >= {"real_data_criteria", "synthetic_sample"}
    assert prof["real_data_criteria"]["warning"] is True
    assert "p95_exceed_ratio" in prof["real_data_criteria"]["per_metric"]["thickness"]
    assert "wafer_decision_counts" not in prof["real_data_criteria"]
    assert "per_metric" not in prof["synthetic_sample"]
    assert prof["synthetic_sample"]["wafer_decision_counts"]["anomaly"] >= 1


def test_judgement_matches_judge_wafer(scenario):
    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    df = pd.read_csv(SAMPLES).set_index("wafer_id")
    for sid in scenario:
        for wid, eq, _ in scenario[sid]:
            row = df.loc[wid]
            exp = pc.judge_wafer(row[at.COLS["thickness"]].to_numpy(float),
                                 row[at.COLS["resistance"]].to_numpy(float), crit, eq)
            out, _ = _call("get_judgement", "--wafer", wid)
            assert out["wafer_decision"] == exp["wafer_decision"]
            for m in at.METRICS:
                assert out["metrics"][m]["decision"] == exp[m]["decision"]
                assert out["metrics"][m]["B"] == pytest.approx(exp[m]["B"])


def test_get_judgement_rules_come_from_pvd_core(monkeypatch):
    """rules 는 pvd_core.CONSTANTS 의 판정 규칙 상수를 그대로 싣는다(도구 코드에 숫자를 새로 쓰지 않음)."""
    out, code = _call("get_judgement", "--wafer", "S0116")
    assert code == 0
    assert out["rules"] == {"source": "pvd_core.CONSTANTS",
                            "z_outlier_threshold": pc.CONSTANTS["JUDGE_Z_OUTLIER"],
                            "missing_hold_min_points": pc.CONSTANTS["JUDGE_MISSING_HOLD"],
                            "n_points": pc.CONSTANTS["N_POINTS"]}
    for key, field in (("JUDGE_Z_OUTLIER", "z_outlier_threshold"), ("JUDGE_MISSING_HOLD", "missing_hold_min_points"),
                       ("N_POINTS", "n_points")):
        monkeypatch.setitem(pc.CONSTANTS, key, "바뀐 값")              # 상수를 바꾸면 그대로 따라간다
        assert at._judge_rules()[field] == "바뀐 값"


def test_rule_mismatch_stops_judgement(scenario, monkeypatch):
    crit = json.loads(CRITERIA.read_text(encoding="utf-8"))
    bad = copy.deepcopy(crit)
    bad["rule_fingerprint"]["value"] = "000000000000"
    at.clear_cache()
    monkeypatch.setattr(at, "_criteria", lambda: bad)
    try:
        out, code = _call("get_judgement", "--wafer", _target(scenario, "B"))
        assert code == 0
        assert out["wafer_decision"] == pc.RULE_MISMATCH and out["needs_human_review"] is True
        assert out["rule_fingerprint"]["match"] is False
        assert out["rule_fingerprint"]["message"] == pc.RULE_MISMATCH_MESSAGE
    finally:
        at._rule_check.cache_clear()
        at._judged.cache_clear()


# ---------------------------------------------------------------------------
# CLI: UTF-8 JSON 한 개, 오류는 종료 코드 1
# ---------------------------------------------------------------------------
def _cli(*argv, reason=TEST_REASON):
    extra = [] if reason is None else ["--reason", reason]
    p = subprocess.run([sys.executable, str(TOOL_SRC), *argv, *extra], cwd=ROOT, capture_output=True,
                       timeout=120)
    text = p.stdout.decode("utf-8")
    assert len(text.strip().splitlines()) == 1, text
    return json.loads(text), p.returncode


def test_cli_outputs_are_json(scenario):
    wid = _target(scenario, "C")
    eq = next(e for w, e, _ in scenario["C"] if w == wid)
    for argv in (["get_judgement", "--wafer", wid],
                 ["get_neighbor_trend", "--wafer", wid, "--n", "3"],
                 ["get_equipment_profile", "--equipment", eq],
                 ["get_position_pattern", "--wafer", wid],
                 ["search_process_docs", "--query", "연속 추세", "--k", "2"]):
        out, code = _cli(*argv)
        assert code == 0 and out["tool"] == argv[0]
    for argv in (["get_neighbor_trend", "--wafer", wid, "--n", "21"],
                 ["get_judgement", "--wafer", "NO_SUCH"],
                 ["no_such_tool"],
                 []):
        out, code = _cli(*argv)
        assert code == 1 and set(out) == {"error"}, argv


# ---------------------------------------------------------------------------
# 문서 검색: bigram 겹침 점수
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("query, expected_any", [
    ("가장자리에서", {"DOC-01", "DOC-02"}),
    ("재측정이 필요한지", {"DOC-04"}),
    ("연속으로 상승", {"DOC-03"}),
])
def test_search_bigram_queries_top3(query, expected_any):
    out, code = _call("search_process_docs", "--query", query)
    assert code == 0
    top3 = [r["doc_id"] for r in out["results"][:3]]
    assert set(top3) & expected_any, (query, top3)


STOP_BIGRAMS = {"에서", "으로", "에게", "부터", "까지", "이다", "한다", "하는", "하다", "있다", "된다", "이나", "거나",
                "하지", "않는", "는다"}


def _bigram_set(text):
    """어절(띄어쓰기) 안에서만 bigram, 문장부호 제거, 조사·어미 bigram 제외."""
    out = set()
    for word in text.lower().split():
        s = "".join(ch for ch in word if ch.isalnum())
        out |= {s[i:i + 2] for i in range(len(s) - 1)}
    return out - STOP_BIGRAMS


def test_search_stop_bigrams_constant():
    assert set(at.SEARCH_STOP_BIGRAMS) == STOP_BIGRAMS


def test_search_no_cross_word_bigram():
    out, _ = _call("search_process_docs", "--query", "재측정이 필요한지")
    assert "이필" not in out["query_bigrams"]
    assert all("이필" not in r["matched_bigrams"] for r in out["results"])


def test_search_no_doc_matched_only_by_particle():
    out, _ = _call("search_process_docs", "--query", "가장자리에서", "--k", "10")
    assert "에서" not in out["query_bigrams"]
    for r in out["results"]:
        assert "에서" not in r["matched_bigrams"]
        assert set(r["matched_bigrams"]) - STOP_BIGRAMS, r["doc_id"]


@pytest.mark.parametrize("query", ["가장자리에서", "재측정이 필요한지", "연속으로 상승", "측정"])
def test_search_bigram_score_definition(query):
    out, _ = _call("search_process_docs", "--query", query, "--k", "10")
    q = _bigram_set(query)
    expected = []
    for p in DOCS:
        lines = p.read_text(encoding="utf-8").splitlines()
        body = [ln for ln in lines[1:] if not ln.startswith("## ")]
        doc = set()
        for part in [lines[0].split(" ", 2)[2], *body]:   # 제목(문서 ID 제외)과 본문 줄
            doc |= _bigram_set(part.lstrip("- "))
        score = len(q & doc)
        if score:
            expected.append((p.stem, score))
    expected.sort(key=lambda t: (-t[1], t[0]))
    assert [(r["doc_id"], r["score"]) for r in out["results"]] == expected
    assert all(r["score"] == len(r["matched_bigrams"]) > 0 for r in out["results"])


# ---------------------------------------------------------------------------
# 출력 주석 필드
# ---------------------------------------------------------------------------
def test_edge_definition_field(scenario):
    for sid in scenario:
        for wid, _, _ in scenario[sid]:
            out, _ = _call("get_position_pattern", "--wafer", wid)
            assert out["edge_definition"] == {
                "positions": [13, 14, 15, 16, 17],
                "source": "synthetic_sample_design",
                "note": "가상 샘플 설계 기준이며 실제 측정점 배치로 확인하지 않음",
            }


def test_consecutive_rise_note_field(scenario):
    for sid in scenario:
        out, _ = _call("get_neighbor_trend", "--wafer", _target(scenario, sid))
        assert out["consecutive_rise_note"] == "크기와 무관한 증가 횟수다. 추세 근거로 쓸 때는 B 값 수준과 판정을 함께 본다."
        assert "consecutive_rise_count" in out


# ---------------------------------------------------------------------------
# --reason: 모든 도구에 필수, 출력에 그대로 포함
# ---------------------------------------------------------------------------
REASON_ERR = "--reason에 이 도구를 고른 이유를 한 줄로 적어 다시 호출하세요"


@pytest.mark.parametrize("tool", list(TOOL_ARGS))
@pytest.mark.parametrize("reason_args", [[], ["--reason", ""], ["--reason", "   "], ["--reason"]],
                         ids=["없음", "빈 문자열", "공백", "값 없음"])
def test_reason_missing_or_empty_is_error(tool, reason_args):
    text, code = at.run([tool, *TOOL_ARGS[tool], *reason_args])
    assert code == 1 and json.loads(text) == {"error": REASON_ERR}


@pytest.mark.parametrize("tool", list(TOOL_ARGS))
def test_reason_is_echoed_and_output_otherwise_unchanged(tool):
    reason = "B 값이 보류 구간이라 확인, 위치·추세 점검."
    out, code = _call(tool, *TOOL_ARGS[tool], reason=reason)
    assert code == 0 and out["tool"] == tool and out["reason"] == reason
    # reason 을 빼면 도구 함수를 직접 부른 결과와 같다(판정·계산은 그대로)
    a = at._parser().parse_args([tool, *TOOL_ARGS[tool]])
    direct = json.loads(json.dumps(pc.jsonable(at._call_tool(a)), ensure_ascii=False, allow_nan=False))
    assert {k: v for k, v in out.items() if k != "reason"} == direct


def test_reason_cli():
    out, code = _cli("get_judgement", "--wafer", "S0116", reason=None)
    assert code == 1 and out == {"error": REASON_ERR}
    out, code = _cli("get_judgement", "--wafer", "S0116", reason="첫 호출, 판정 확인.")
    assert code == 0 and out["reason"] == "첫 호출, 판정 확인." and out["wafer_id"] == "S0116"
