"""validate_report.py 와 scripts/make_blocked_case.py 검증. 도구 결과와 보고서는 테스트 안에서 직접 만든다."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import make_blocked_case as mbc  # noqa: E402
import validate_report as vr  # noqa: E402

JUDGE = {
    "tool": "get_judgement", "reason": "첫 호출", "wafer_id": "S0116", "equipment": "equipment_15",
    "runstart": "2026-12-03 09:30:00", "wafer_decision": "hold_measurement",
    "metrics": {
        "thickness": {"decision": "normal", "B": 0.397552873845818, "max_abs_z_position": 9,
                      "reason": "B 0.3976 < 보류 하한 1.6579"},
        "resistance": {"decision": "hold_measurement", "B": 1.4301193065766886, "max_abs_z": 5.999999999999007,
                       "B_without_max": 0.4138323660528447, "z_signed": -1.25, "half": 0.12345},
    },
}
TREND = {"tool": "get_neighbor_trend", "reason": "이웃 확인", "wafer_id": "S0116", "n_requested": 10,
         "wafers": [{"wafer_id": "S0103", "runstart": "2026-12-03 03:00:00", "B": 1.6260717404543692}],
         "consecutive_rise_count": {"resistance": 2}}
DOCS = {"tool": "search_process_docs", "reason": "문서 근거", "query": "재측정",
        "results": [{"doc_id": "DOC-03", "score": 1}]}


def _calls(n="10"):
    trend_args = {"--wafer": "S0116", "--reason": "이웃 확인"}
    if n is not None:
        trend_args["--n"] = n
    return [
        {"order": 1, "tool": "get_judgement", "args": {"--wafer": "S0116"}, "result": JUDGE},
        {"order": 2, "tool": "get_neighbor_trend", "args": trend_args, "result": TREND},
        {"order": 3, "tool": "search_process_docs", "args": {"--query": "재측정"}, "result": DOCS},
    ]


def _report(text="", used=None, judgement="hold_measurement"):
    return {"judgement": judgement, "findings": ["single_outlier"], "review_priority": "high",
            "cause_candidates": [], "citations": ["DOC-03"],
            "used_values": used if used is not None else [{"value": 0.397552873845818, "tool": "get_judgement"},
                                                          {"value": 1.4301193065766886, "tool": "get_judgement"}],
            "report_text": text}


def _check(text="", used=None, judgement="hold_measurement", n="10"):
    return vr.validate_report(_report(text, used, judgement), _calls(n))


def _kinds(res):
    return [(m["kind"], m["text_value"]) for m in res["mismatches"]]


# --- 기본 ------------------------------------------------------------------
def test_clean_report_passes():
    res = _check("두께 B 0.3976, 면저항 B 1.4301로 판정을 그대로 옮겼다.")
    assert res == {"passed": True, "mismatches": []}


def test_result_format():
    res = _check("B 0.81", judgement="normal")
    assert set(res) == {"passed", "mismatches"} and res["passed"] is False
    for m in res["mismatches"]:
        assert set(m) == {"kind", "text_value", "nearest_tool_value", "tool", "detail"}
        assert m["kind"] in ("judgement", "used_value", "report_number") and m["detail"]


def test_fallback_message_constant():
    assert vr.FALLBACK_MESSAGE == "수치 정합성 검증 실패로 자동 보고서를 중단하고 담당자 검토로 전환"


# --- 1) 판정 ---------------------------------------------------------------
def test_changed_judgement_is_blocked():
    res = _check(judgement="normal")
    assert res["passed"] is False
    assert res["mismatches"] == [{"kind": "judgement", "text_value": "normal", "nearest_tool_value": "hold_measurement",
                                  "tool": "get_judgement", "detail": res["mismatches"][0]["detail"]}]


def test_missing_get_judgement_is_blocked():
    res = vr.validate_report(_report(), _calls()[1:])
    assert ("judgement", "hold_measurement") in _kinds(res)


# --- 2) used_values ----------------------------------------------------------
def test_used_value_not_in_tool_result_is_blocked():
    res = _check(used=[{"value": 0.81, "tool": "get_judgement"}])
    m = res["mismatches"][0]
    assert res["passed"] is False and m["kind"] == "used_value" and m["text_value"] == 0.81
    assert m["tool"] == "get_judgement" and m["nearest_tool_value"] == 0.4138323660528447   # 결과 안 가장 가까운 숫자


def test_used_value_must_come_from_same_tool():
    res = _check(used=[{"value": 0.397552873845818, "tool": "get_neighbor_trend"}])
    assert _kinds(res) == [("used_value", 0.397552873845818)]


def test_used_value_in_string_is_found():
    """사유 문장 안의 숫자(반올림 값)도 대조 대상이다."""
    assert _check(used=[{"value": 1.6579, "tool": "get_judgement"},
                        {"value": 0.3976, "tool": "get_judgement"}])["passed"] is True


@pytest.mark.parametrize("value, tool", [
    (116, "get_judgement"),            # 웨이퍼 ID S0116 안의 숫자
    (15, "get_judgement"),             # equipment_15
    (3, "search_process_docs"),        # DOC-03
    (12, "get_judgement"),             # 날짜 2026-12-03
    (30, "get_neighbor_trend"),        # 날짜 뒤 시각 09:30:00
])
def test_used_value_inside_identifier_is_not_a_tool_number(value, tool):
    res = _check(used=[{"value": value, "tool": tool}])
    assert _kinds(res) == [("used_value", value)]


def test_used_value_tool_not_called_or_not_number():
    res = _check(used=[{"value": 1.0, "tool": "get_position_pattern"}, {"value": "0.39", "tool": "get_judgement"}])
    assert _kinds(res) == [("used_value", 1.0), ("used_value", "0.39")]


# --- 3) report_text 숫자 -------------------------------------------------------
def test_number_not_in_used_values_is_blocked():
    res = _check("두께 B 0.3976, 면저항 B 0.81")
    assert _kinds(res) == [("report_number", "0.81")]
    m = res["mismatches"][0]
    assert m["nearest_tool_value"] == 1.4301193065766886 or m["nearest_tool_value"] == 0.397552873845818
    assert m["tool"] == "get_judgement"


@pytest.mark.parametrize("written", ["0.3976", "0.398", "0.40", "0.4"])
def test_rounded_to_written_places_passes(written):
    assert _check(f"두께 B {written}")["passed"] is True


@pytest.mark.parametrize("written", ["0.3975", "0.39", "0"])
def test_wrong_rounding_or_integer_is_blocked(written):
    assert _kinds(_check(f"두께 B {written}")) == [("report_number", written)]


def test_rounding_is_half_up():
    used = [{"value": 0.12345, "tool": "get_judgement"}]
    assert _check("값 0.1235", used=used)["passed"] is True
    assert _check("값 0.1234", used=used)["passed"] is False


def test_integer_must_match_exactly():
    used = [{"value": 5.999999999999007, "tool": "get_judgement"}]
    assert _check("|z| 6.00", used=used)["passed"] is True
    assert _kinds(_check("|z| 6", used=used)) == [("report_number", "6")]


@pytest.mark.parametrize("written, ok", [("41.38%", True), ("41.4%", True), ("41%", False), ("0.41%", False)])
def test_percent_compares_value_times_100(written, ok):
    used = [{"value": 0.4138323660528447, "tool": "get_judgement"}]
    assert _check(f"그 점을 뺀 B 비율 {written}", used=used)["passed"] is ok


def test_negative_number():
    used = [{"value": -1.25, "tool": "get_judgement"}]
    assert _check("z -1.25", used=used)["passed"] is True
    assert _check("z 1.25", used=used)["passed"] is False


def test_identifiers_in_report_text_are_ignored():
    text = ("[S0116 / equipment_15] V0042 실데이터 웨이퍼, 근거 DOC-03과 [DOC-03], 날짜 2026-12-03, "
            "시각 2026-12-03 09:30:00, 사람 확인 H4, H1~H4.")
    assert _check(text)["passed"] is True


def test_position_number_passes_but_bare_number_needs_used_value():
    assert _check("위치 9의 |z|가 기준 4 이상")["passed"] is True
    assert _check("위치9 와 위치 17")["passed"] is True
    assert _kinds(_check("9번째 점")) == [("report_number", "9")]                       # '위치' 없는 9
    assert _check("9번째 점", used=[{"value": 9, "tool": "get_judgement"}])["passed"] is True
    assert _kinds(_check("위치 18")) == [("report_number", "18")]                       # 1~17 밖


def test_n_passed_to_tool_is_allowed():
    assert _check("같은 장비 직전 10장")["passed"] is True
    assert _kinds(_check("같은 장비 직전 10장", n=None)) == [("report_number", "10")]   # n 을 넘기지 않음


@pytest.mark.parametrize("text", ["17점", "95% 신뢰수준", "3장 반복", "|z| 4 이상"])
def test_allowed_constants(text):
    assert _check(text)["passed"] is True


def test_other_small_numbers_are_checked():
    assert _kinds(_check("1) 지표별")) == [("report_number", "1")]
    assert _kinds(_check("5장")) == [("report_number", "5")]


# --- 차단 사례 스크립트 ------------------------------------------------------
def _summary(text):
    return {"wafer_id": "S0116", "report_json": _report(text), "tool_calls": _calls()}


def test_make_case_blocks_injected_value():
    case = mbc.make_case(_summary("두께 B 0.3976, 면저항 B 1.4301."), "fake_summary.json")
    assert case["original_result"] == {"passed": True, "mismatches": []}
    ch = case["injected_change"]
    assert ch["original_text_value"] == "0.3976" and ch["injected_text_value"] == "0.4776"
    assert ch["tool"] == "get_judgement" and ch["field"] == "호출 1번 get_judgement: metrics.thickness.B"
    assert case["blocked"] is True
    assert [(m["kind"], m["text_value"]) for m in case["blocked_result"]["mismatches"]] == \
        [("report_number", "0.4776")]
    assert "의도적으로 만든 시연 사례" in case["note"]
    json.dumps(case, ensure_ascii=False, allow_nan=False)


def test_make_case_does_not_change_input():
    s = _summary("두께 B 0.3976.")
    before = copy.deepcopy(s)
    mbc.make_case(s, "x")
    assert s == before


def test_latest_summary_requires_records(tmp_path):
    with pytest.raises(mbc.CaseError):
        mbc.latest_summary(tmp_path)
    for name, run_at in (("agent_A_20261209-100000_summary.json", "2026-12-09T10:00:00+09:00"),
                         ("agent_A_20261209-120000_summary.json", "2026-12-09T12:00:00+09:00"),
                         ("agent_B_20261209-130000_summary.json", "2026-12-09T13:00:00+09:00")):
        (tmp_path / name).write_text(json.dumps({"run_at": run_at}), encoding="utf-8")
    assert mbc.latest_summary(tmp_path).name == "agent_A_20261209-120000_summary.json"


@pytest.mark.parametrize("path", [ROOT / "validate_report.py", ROOT / "scripts" / "make_blocked_case.py"])
def test_sources_do_not_name_answer_file(path):
    assert "truth" not in path.read_text(encoding="utf-8").lower()


RUN_SUMMARIES = sorted((ROOT / "runs").glob("agent_*_summary.json"))


@pytest.mark.skipif(not RUN_SUMMARIES, reason="runs/ 에 실행 기록이 없음")
@pytest.mark.parametrize("path", RUN_SUMMARIES, ids=lambda p: p.name)
def test_validator_runs_on_recorded_reports(path):
    """실제 실행 기록의 보고서에도 예외 없이 결과 형식을 돌려준다(통과 여부는 보지 않음)."""
    s = json.loads(path.read_text(encoding="utf-8"))
    res = vr.validate_report(s.get("report_json"), s.get("tool_calls"))
    assert set(res) == {"passed", "mismatches"}
    json.dumps(res, ensure_ascii=False, allow_nan=False)
