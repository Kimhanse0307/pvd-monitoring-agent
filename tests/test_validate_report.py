"""validate_report.py 와 scripts/make_blocked_case.py 검증. 도구 결과와 보고서는 테스트 안에서 직접 만든다."""
import copy
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import agent_tools as at  # noqa: E402
import make_blocked_case as mbc  # noqa: E402
import validate_dev_runs as vdr  # noqa: E402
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
    assert _check("위치 9의 |z|가 가장 크다")["passed"] is True
    assert _check("위치9 와 위치 17")["passed"] is True
    assert _kinds(_check("9번째 점")) == [("report_number", "9")]                       # '위치' 없는 9
    assert _check("9번째 점", used=[{"value": 9, "tool": "get_judgement"}])["passed"] is True
    assert _kinds(_check("위치 18")) == [("report_number", "18")]                       # 1~17 밖


def test_n_passed_to_tool_is_allowed():
    assert _check("같은 장비 직전 10장")["passed"] is True
    assert _kinds(_check("같은 장비 직전 10장", n=None)) == [("report_number", "10")]   # n 을 넘기지 않음


@pytest.mark.parametrize("text", ["17점", "95% 신뢰수준"])
def test_allowed_constants(text):
    assert _check(text)["passed"] is True


@pytest.mark.parametrize("text, number", [("3장 반복", "3"), ("|z| 4 이상", "4"), ("결측 3점 이상", "3"),
                                          ("기준 4.0", "4.0")])
def test_rule_constants_3_4_need_tool_value(text, number):
    """3, 4 는 허용 상수가 아니다. 도구 결과에서 used_values 로 가져오지 않으면 차단."""
    assert _kinds(_check(text)) == [("report_number", number)]


JUDGE_RULES = {**copy.deepcopy(JUDGE), "rules": {"source": "pvd_core.CONSTANTS", "z_outlier_threshold": 4.0,
                                                  "missing_hold_min_points": 3, "n_points": 17}}


def _rules_check(text, extra_used, judge=JUDGE_RULES):
    calls = _calls()
    calls[0] = {**calls[0], "result": judge}
    used = [{"value": 0.397552873845818, "tool": "get_judgement"}, *extra_used]
    return vr.validate_report(_report(text, used), calls)


def test_rule_constant_from_get_judgement_rules_passes():
    """get_judgement 의 rules 에 있는 4(3)를 used_values 로 가져오면 통과한다."""
    assert _rules_check("위치 9의 |z|가 기준 4 이상", [{"value": 4.0, "tool": "get_judgement"}])["passed"] is True
    assert _rules_check("|z| 4.0 이상", [{"value": 4.0, "tool": "get_judgement"}])["passed"] is True
    assert _rules_check("결측 3점 이상", [{"value": 3, "tool": "get_judgement"}])["passed"] is True
    # rules 가 없는 결과(이전 기록)에서는 같은 used_value 가 차단된다
    res = _rules_check("|z| 4 이상", [{"value": 4.0, "tool": "get_judgement"}], judge=JUDGE)
    assert _kinds(res) == [("used_value", 4.0)]


def test_real_get_judgement_rules_supply_4():
    """실제 get_judgement 출력(가상 샘플 S0014: 사유 문장에 4 가 없음)의 rules 4 로 '|z| 4' 가 통과한다."""
    out = {**at.get_judgement("S0014"), "reason": "테스트"}
    without = {k: v for k, v in out.items() if k != "rules"}
    assert Decimal(4) in vr.tool_result_numbers(out, "get_judgement")
    assert Decimal(4) not in vr.tool_result_numbers(without, "get_judgement")
    calls = [{"order": 1, "tool": "get_judgement", "args": {"--wafer": "S0014"}, "result": out}]
    report = {"judgement": out["wafer_decision"], "report_text": "측정 오류 의심 기준은 |z| 4 이상이다.",
              "used_values": [{"value": out["rules"]["z_outlier_threshold"], "tool": "get_judgement"}]}
    assert vr.validate_report(report, calls) == {"passed": True, "mismatches": []}
    calls[0]["result"] = without
    assert vr.validate_report(report, calls)["passed"] is False


def test_other_small_numbers_are_checked():
    assert _kinds(_check("1) 지표별")) == [("report_number", "1")]
    assert _kinds(_check("5장")) == [("report_number", "5")]


# --- 대조 범위: 에이전트가 넘긴 값, 확인 항목 번호, 해시는 도구 숫자가 아니다 ---------------
JUDGE_ECHO = {**copy.deepcopy(JUDGE), "reason": "직전 값 0.81 과 7 을 확인하려고",
              "human_checkpoints": ["H4 측정 오류/장비 문제 판단", "H1~H3 확인"],
              "rule_fingerprint": {"match": True, "stored": "5367eb1e5370", "current": "5367eb1e5370"}}
DOCS_ECHO = {"tool": "search_process_docs", "reason": "문서 근거 2.5 확인", "query": "위치 13 재측정 0.62", "k": 3,
             "query_bigrams": ["13", "재측", "측정"],
             "results": [{"doc_id": "DOC-03", "score": 2, "matched_bigrams": ["13", "재측"]}]}


def _echo_calls():
    return [
        {"order": 1, "tool": "get_judgement", "args": {"--wafer": "S0116", "--reason": JUDGE_ECHO["reason"]},
         "result": JUDGE_ECHO},
        {"order": 2, "tool": "get_neighbor_trend", "args": {"--wafer": "S0116", "--n": "10", "--reason": "이웃 확인"},
         "result": TREND},
        {"order": 3, "tool": "search_process_docs",
         "args": {"--query": DOCS_ECHO["query"], "--k": "3", "--reason": DOCS_ECHO["reason"]}, "result": DOCS_ECHO},
    ]


def _echo_check(text="", used=None):
    return vr.validate_report(_report(text, used), _echo_calls())


def test_echo_fixture_passes_when_clean():
    assert _echo_check("두께 B 0.3976, 면저항 B 1.4301, 사람 확인 H4.")["passed"] is True


def test_number_only_in_reason_is_blocked():
    """--reason 에만 있는 숫자는 결과 JSON 에 다시 실려도 대조 대상이 아니다."""
    assert Decimal("0.81") in vr.tool_numbers(JUDGE_ECHO)                       # 결과 JSON 안에는 있다
    assert Decimal("0.81") not in vr.tool_result_numbers(JUDGE_ECHO, "get_judgement")
    assert _kinds(_echo_check(used=[{"value": 0.81, "tool": "get_judgement"}])) == [("used_value", 0.81)]
    assert _kinds(_echo_check(used=[{"value": 7, "tool": "get_judgement"}])) == [("used_value", 7)]
    assert _kinds(_echo_check(used=[{"value": 2.5, "tool": "search_process_docs"}])) == [("used_value", 2.5)]
    assert _kinds(_echo_check("직전 값 0.81")) == [("report_number", "0.81")]


def test_nested_tool_reason_sentence_still_counts():
    """최상위 reason(--reason)만 뺀다. 도구가 만든 중첩 사유 문장 속 숫자는 그대로 대조 대상이다."""
    assert _echo_check(used=[{"value": 1.6579, "tool": "get_judgement"}])["passed"] is True


@pytest.mark.parametrize("value", [13, 0.62, 3])
def test_number_only_in_search_query_is_blocked(value):
    """검색어(query), query_bigrams, matched_bigrams, k 에만 있는 숫자는 대조 대상이 아니다."""
    assert _kinds(_echo_check(used=[{"value": value, "tool": "search_process_docs"}])) == [("used_value", value)]


def test_search_query_fields_are_excluded_at_any_depth():
    nums = vr.tool_result_numbers(DOCS_ECHO, "search_process_docs")
    assert nums == [Decimal(2)]                                                 # results[0].score 만 남는다
    assert Decimal(13) in vr.tool_numbers(DOCS_ECHO["query_bigrams"])            # 빼지 않으면 들어가는 값
    assert _kinds(_echo_check("13건")) == [("report_number", "13")]
    assert _echo_check("위치 13")["passed"] is True                              # 위치 번호 규칙은 그대로


def test_n_requested_is_not_a_tool_number():
    """n_requested 는 넘긴 n 을 되돌려 준 값이라 대조 대상이 아니다. 본문의 n 은 '넘긴 n' 허용 규칙으로만 통과한다."""
    assert _kinds(_check(used=[{"value": 10, "tool": "get_neighbor_trend"}])) == [("used_value", 10)]
    assert _check("같은 장비 직전 10장")["passed"] is True


def test_checkpoint_in_tool_result_is_not_a_number():
    """도구 결과의 'H4' 속 4, 'H1~H3' 속 1·3 은 대조 대상이 아니다."""
    assert vr.tool_numbers("H4 측정 오류/장비 문제 판단") == []
    assert vr.tool_numbers("H1~H3 확인") == []
    for value in (4, 1, 3):
        assert _kinds(_echo_check(used=[{"value": value, "tool": "get_judgement"}])) == [("used_value", value)]


def test_fingerprint_hash_is_not_a_number():
    """rule_fingerprint 같은 16진수 해시 속 숫자(5367, 1, 5370)는 대조 대상이 아니다."""
    assert vr.tool_numbers(JUDGE_ECHO["rule_fingerprint"]) == []
    for value in (5367, 1, 5370):
        assert _kinds(_echo_check(used=[{"value": value, "tool": "get_judgement"}])) == [("used_value", value)]


def test_hash_mask_keeps_plain_numbers():
    assert vr.tool_numbers("B 0.397552873845818") == [Decimal("0.397552873845818")]
    assert vr.tool_numbers("12345678") == [Decimal(12345678)]                   # 글자 없는 숫자는 해시가 아님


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


# --- 차단 사례: 통과한 실행을 바탕으로, base_run 과 바꾼 값 기록 ------------------------
def test_make_case_records_base_run_and_changes():
    case = mbc.make_case(_summary("두께 B 0.3976, 면저항 B 1.4301."), "agent_A_20261209-120000_summary.json")
    assert case["base_run"] == "agent_A_20261209-120000"
    assert case["changes"] == [{"written_value": "0.4776", "original_text_value": "0.3976",
                                "original_value": 0.397552873845818, "tool": "get_judgement", "call_order": 1,
                                "field_path": "metrics.thickness.B", "field_in_string": False}]
    assert mbc.make_case(_summary("두께 B 0.3976."), "x", base_run="run-1")["base_run"] == "run-1"


def test_make_case_refuses_original_that_fails():
    with pytest.raises(mbc.CaseError):
        mbc.make_case(_summary("1) 두께 B 0.3976."), "x")


def test_locate_value_skips_agent_echo_fields():
    calls = _echo_calls()
    assert mbc.locate_value(calls, "get_judgement", 0.81) is None                # --reason 에만 있는 값
    assert mbc.locate_value(calls, "search_process_docs", 13) is None             # 검색어에서 만든 값
    assert mbc.locate_value(calls, "get_judgement", 1.6579) == {
        "call_order": 1, "path": "metrics.thickness.reason", "in_string": True}


def _write_summary(path, run_at, text):
    path.write_text(json.dumps({"run_at": run_at, **_summary(text)}, ensure_ascii=False), encoding="utf-8")


def test_latest_passing_summary_skips_failing_runs(tmp_path):
    with pytest.raises(mbc.CaseError):
        mbc.latest_passing_summary(tmp_path)
    _write_summary(tmp_path / "agent_A_20261209-100000_summary.json", "2026-12-09T10:00:00+09:00", "두께 B 0.3976.")
    _write_summary(tmp_path / "agent_A_20261209-120000_summary.json", "2026-12-09T12:00:00+09:00", "1) 두께 B 0.3976.")
    _write_summary(tmp_path / "agent_B_20261209-130000_summary.json", "2026-12-09T13:00:00+09:00", "두께 B 0.3976.")
    path, summary = mbc.latest_passing_summary(tmp_path)
    assert path.name == "agent_A_20261209-100000_summary.json" and summary["run_at"].startswith("2026-12-09T10")
    assert mbc.run_id(path) == "agent_A_20261209-100000"


def test_latest_passing_summary_stops_when_none_pass(tmp_path):
    _write_summary(tmp_path / "agent_A_20261209-120000_summary.json", "2026-12-09T12:00:00+09:00", "1) 두께 B 0.3976.")
    with pytest.raises(mbc.CaseError, match="통과한 시나리오 A 실행이 없다"):
        mbc.latest_passing_summary(tmp_path)


# --- 차단 사례: --base 로 바탕 실행 지정 --------------------------------------------
EVAL_BASE = "agent_eval_A1_20000101-000000"


def test_base_note():
    assert mbc.base_note("agent_eval_A1_20261209-144629") == "의도적으로 만든 시연 사례, 기반: 9회 평가 A 첫 실행"
    assert mbc.base_note("agent_eval_C3_20261209-150221") == "의도적으로 만든 시연 사례, 기반: 9회 평가 C 세 번째 실행"
    assert mbc.base_note("agent_A_20261209-113355") == "의도적으로 만든 시연 사례, 기반: agent_A_20261209-113355"


def test_main_with_base_uses_that_run(tmp_path):
    _write_summary(tmp_path / f"{EVAL_BASE}_summary.json", "2026-12-09T10:00:00+09:00", "두께 B 0.3976, 면저항 B 1.4301.")
    _write_summary(tmp_path / "agent_A_20261209-120000_summary.json", "2026-12-09T12:00:00+09:00", "두께 B 0.3976.")
    assert mbc.main(["--base", EVAL_BASE], runs_dir=tmp_path) == 0
    case = json.loads((tmp_path / mbc.OUT_NAME).read_text(encoding="utf-8"))
    assert case["base_run"] == EVAL_BASE and case["source_summary"] == f"{EVAL_BASE}_summary.json"
    assert case["note"] == "의도적으로 만든 시연 사례, 기반: 9회 평가 A 첫 실행"
    assert case["original_result"]["passed"] is True and case["blocked"] is True
    assert [(c["original_text_value"], c["written_value"], c["tool"], c["field_path"]) for c in case["changes"]] == \
        [("0.3976", "0.4776", "get_judgement", "metrics.thickness.B")]
    # --base 가 없으면 예전처럼: 원본이 통과한 가장 최근 라벨 A 실행, 예전 note
    assert mbc.main([], runs_dir=tmp_path) == 0
    case = json.loads((tmp_path / mbc.OUT_NAME).read_text(encoding="utf-8"))
    assert case["base_run"] == "agent_A_20261209-120000" and case["note"] == mbc.NOTE


@pytest.mark.parametrize("base, text", [("agent_eval_A1_없음", None), ("../agent_eval_A1", None),
                                        (EVAL_BASE, "1) 두께 B 0.3976.")])
def test_main_with_base_refuses_missing_bad_or_failing_run(tmp_path, base, text):
    if text:
        _write_summary(tmp_path / f"{base}_summary.json", "2026-12-09T10:00:00+09:00", text)
    assert mbc.main(["--base", base], runs_dir=tmp_path) == 1
    assert not (tmp_path / mbc.OUT_NAME).exists()


def test_build_refuses_case_that_is_not_blocked(tmp_path, monkeypatch):
    _write_summary(tmp_path / f"{EVAL_BASE}_summary.json", "2026-12-09T10:00:00+09:00", "두께 B 0.3976.")
    monkeypatch.setattr(mbc, "make_case", lambda *a, **k: {"blocked": False})
    with pytest.raises(mbc.CaseError, match="차단되지 않았다"):
        mbc.build(EVAL_BASE, tmp_path)


def test_repo_blocked_case_is_rebuilt_from_eval_a1():
    """저장소의 차단 사례는 고정 기록 eval_A1 로 다시 만들면 (만든 시각 말고) 그대로 나온다."""
    case = json.loads((ROOT / "runs" / mbc.OUT_NAME).read_text(encoding="utf-8"))
    assert case["base_run"] == "agent_eval_A1_20261209-144629"
    rebuilt = mbc.build("agent_eval_A1_20261209-144629")
    assert {k: v for k, v in rebuilt.items() if k != "created_at"} == {k: v for k, v in case.items() if k != "created_at"}
    old = json.loads((ROOT / "runs" / "validator_blocked_case_A_dev113355.json").read_text(encoding="utf-8"))
    assert old["base_run"] == "agent_A_20261209-113355" and old["blocked"] is True   # 예전 사례는 보관


# --- 개발 실행 기록 검증 스크립트 ----------------------------------------------------
def test_validate_dev_runs(tmp_path):
    ids = ("agent_A_1", "agent_A_2")
    _write_summary(tmp_path / "agent_A_1_summary.json", "t1", "1) 두께 B 0.3976.")
    _write_summary(tmp_path / "agent_A_2_summary.json", "t2", "두께 B 0.3976.")
    runs = vdr.validate_runs(tmp_path, ids)
    assert [(r["run_id"], r["passed"]) for r in runs] == [("agent_A_1", False), ("agent_A_2", True)]
    assert [(m["kind"], m["text_value"]) for m in runs[0]["mismatches"]] == [("report_number", "1")]
    with pytest.raises(FileNotFoundError):
        vdr.validate_runs(tmp_path, ("agent_A_9",))
    assert "개발 실행 기록" in vdr.NOTE


def test_validate_dev_runs_finds_records(tmp_path):
    """실행 ID 를 고정하지 않고 agent_A_*_summary.json 을 모두 찾아 run_at 순서로 검증한다."""
    with pytest.raises(FileNotFoundError):
        vdr.find_runs(tmp_path)
    _write_summary(tmp_path / "agent_A_20261209-120000_summary.json", "2026-12-09T12:00:00+09:00", "두께 B 0.3976.")
    _write_summary(tmp_path / "agent_A_20261209-100000_summary.json", "2026-12-09T10:00:00+09:00", "1) 두께 B 0.3976.")
    _write_summary(tmp_path / "agent_B_20261209-110000_summary.json", "2026-12-09T11:00:00+09:00", "두께 B 0.3976.")
    (tmp_path / "validator_dev_runs_A.json").write_text("{}", encoding="utf-8")
    assert vdr.find_runs(tmp_path) == ["agent_A_20261209-100000", "agent_A_20261209-120000"]
    runs = vdr.validate_runs(tmp_path)
    assert [(r["run_id"], r["passed"]) for r in runs] == [("agent_A_20261209-100000", False),
                                                          ("agent_A_20261209-120000", True)]


def test_dev_runs_script_has_no_fixed_run_ids():
    src = (ROOT / "scripts" / "validate_dev_runs.py").read_text(encoding="utf-8")
    assert not hasattr(vdr, "DEV_RUNS") and "agent_A_2026" not in src


def test_dev_runs_script_does_not_name_answer_file():
    assert "truth" not in (ROOT / "scripts" / "validate_dev_runs.py").read_text(encoding="utf-8").lower()
