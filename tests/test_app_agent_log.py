"""화면 3(에이전트 조사 기록) 로직과 화면 검증.

runs/ 의 개수에 따라 결과가 달라지지 않게, 고정된 기록 파일만 쓴다.
- 개발 실행 121937·113355 요약.
- 9회 평가 A 첫 실행(eval_A1) 요약.
- 차단 시연 사례: eval_A1 기반 현재 파일, 113355 기반 보관 파일.
목록·화면 검사는 이 파일들을 pytest 임시 폴더에 복사해서 한다. runs/ 에는 쓰지 않는다.
"""
import copy
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app_logic as al  # noqa: E402
import run_agent as ra  # noqa: E402
import validate_report as vr  # noqa: E402

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(ROOT / "app.py")
PAGE_AGENT = "화면 3: 에이전트 조사 기록"

RUNS = ROOT / "runs"
RUN_121937 = "agent_A_20261209-121937"
RUN_113355 = "agent_A_20261209-113355"
RUN_EVAL_A1 = "agent_eval_A1_20261209-144629"
FIXED_SUMMARIES = {r: RUNS / f"{r}_summary.json" for r in (RUN_121937, RUN_113355, RUN_EVAL_A1)}
BLOCKED_CASE = RUNS / al.BLOCKED_CASE_NAME
ARCHIVED_CASE = RUNS / "validator_blocked_case_A_dev113355.json"   # 113355 기반 예전 차단 사례(보관)
OTHER_EVAL = "agent_eval_B9_20000101-000000"       # 목록에 기본 기록이 없을 때 확인용 이름
BANNED = ("정확도", "성능", "정밀도")
# 기록 개수 확인용 이름(개발 4, 평가 9, 시연 1). 목록은 파일 이름만 보므로 eval_A1 말고는 빈 요약으로 만든다.
COUNT_RUN_IDS = (
    "agent_A_20261209-112336", RUN_113355, "agent_A_20261209-114509", RUN_121937,
    RUN_EVAL_A1, "agent_eval_A2_20261209-145305", "agent_eval_A3_20261209-145830",
    "agent_eval_B1_20261209-144815", "agent_eval_B2_20261209-145454", "agent_eval_B3_20261209-150011",
    "agent_eval_C1_20261209-145021", "agent_eval_C2_20261209-145634", "agent_eval_C3_20261209-150221",
    "agent_rewrite_demo_A_20261209-154718")
COUNT_TEXT = "개발 실행 4건 · 평가 실행 9건 · 시연(주입) 1건"
# 숫자(또는 따옴표로 감싼 숫자) 바로 뒤의 조사. 예: "'0.4776'가 ", "1.700 가 "
NUMBER_PARTICLE = re.compile(r"\d%?['\"]?\s?(?:이|가|을|를|은|는|과|와|의|이고)(?=[\s.,]|$)")


def _summary(run_id):
    return al.load_run(FIXED_SUMMARIES[run_id])


@pytest.fixture
def fixed_runs(tmp_path):
    d = tmp_path / "runs"
    d.mkdir()
    for p in (*FIXED_SUMMARIES.values(), BLOCKED_CASE, ARCHIVED_CASE):
        shutil.copy(p, d / p.name)
    return d


# ---------------------------------------------------------------------------
# 기록 목록
# ---------------------------------------------------------------------------
def test_list_runs_separates_dev_and_eval(fixed_runs):
    runs = al.list_runs(fixed_runs)
    assert [(r["run_id"], r["kind"]) for r in runs] == [
        (RUN_113355, al.RUN_KIND_DEV), (RUN_121937, al.RUN_KIND_DEV), (RUN_EVAL_A1, al.RUN_KIND_EVAL)]
    assert al.run_option_label(runs[2]) == f"{al.RUN_KIND_EVAL} · {RUN_EVAL_A1}"
    assert runs[al.default_run_index(runs)]["run_id"] == RUN_EVAL_A1 == al.DEFAULT_RUN_ID


def test_default_run_falls_back_to_first(tmp_path):
    (tmp_path / f"{OTHER_EVAL}_summary.json").write_text("{}", encoding="utf-8")
    runs = al.list_runs(tmp_path)
    assert len(runs) == 1 and al.default_run_index(runs) == 0
    assert al.list_runs(tmp_path / "없는 폴더") == []


@pytest.fixture
def count_runs(fixed_runs):
    """개발 4 · 평가 9 · 시연 1. 고정 기록(121937·113355·eval_A1)은 진짜 요약, 나머지는 이름만 같은 빈 요약."""
    for run_id in COUNT_RUN_IDS:
        p = fixed_runs / f"{run_id}{al.SUMMARY_SUFFIX}"
        if not p.exists():
            p.write_text("{}", encoding="utf-8")
    return fixed_runs


def test_run_count_text_separates_three_kinds(count_runs, fixed_runs):
    runs = al.list_runs(count_runs)
    assert al.run_count_text(runs) == COUNT_TEXT
    assert [r["kind"] for r in runs].count(al.RUN_KIND_EVAL) == 9          # 시연 기록을 평가 실행으로 세지 않음
    assert runs[-1]["run_id"] == "agent_rewrite_demo_A_20261209-154718" and runs[-1]["kind"] == al.RUN_KIND_DEMO
    assert "rewrite_demo_*" in al.RUN_KIND_HELP and "채점에 넣지 않습니다" in al.RUN_KIND_HELP


def test_run_count_text_shows_zero_kinds(tmp_path):
    (tmp_path / f"{RUN_121937}{al.SUMMARY_SUFFIX}").write_text("{}", encoding="utf-8")
    assert al.run_count_text(al.list_runs(tmp_path)) == "개발 실행 1건 · 평가 실행 0건 · 시연(주입) 0건"


def test_load_run_raises_on_file_being_written(tmp_path):
    p = tmp_path / "agent_eval_B1_20000101-000000_summary.json"
    p.write_text('{"run_at": "2026-', encoding="utf-8")
    with pytest.raises(ValueError):
        al.load_run(p)


# ---------------------------------------------------------------------------
# 기록 재생: 머리글, 도구 호출, 최종 보고서
# ---------------------------------------------------------------------------
def test_run_header_121937():
    h = al.run_header(_summary(RUN_121937), RUN_121937)
    assert h["run_at"] == "2026-12-09 12:19:37" and h["duration"] == "1분 50초"
    assert h["wafer_id"] == "S0116" and h["kind"] == al.RUN_KIND_DEV
    assert h["validation_outcome"] == al.OUTCOME_LEGACY and h["attempt_count"] == 1


def test_tool_call_rows_121937():
    s = _summary(RUN_121937)
    rows = al.tool_call_rows(s)
    assert [r["순서"] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert [r["도구"] for r in rows] == ["get_judgement", "get_position_pattern", "get_neighbor_trend",
                                       "get_equipment_profile", "search_process_docs", "search_process_docs"]
    assert [r["고른 이유"] for r in rows] == [c["reason"] for c in s["tool_calls"]]
    assert all(r["시도"] == "1차" for r in rows)
    assert [r["result"] for r in rows] == [c["result"] for c in s["tool_calls"]]       # 펼치면 원본 JSON
    assert "hold_measurement" in rows[0]["결과 요약"] and "H4" in rows[0]["결과 요약"]
    assert "면저항 9" in rows[1]["결과 요약"]
    assert "면저항 위치 9(3장)" in rows[2]["결과 요약"]
    assert "DOC-02" in rows[4]["결과 요약"] and "DOC-03" in rows[5]["결과 요약"]


def test_tool_call_rows_show_rewrite_attempt():
    s = _summary(RUN_121937)
    s["tool_calls"][-1]["attempt"] = 2
    rows = al.tool_call_rows(s)
    assert rows[0]["시도"] == "1차" and rows[-1]["시도"] == "2차(재작성 1회째)"


def test_tool_result_summary_error_and_unknown():
    assert al.tool_result_summary({"tool": "get_judgement", "result": {"error": "웨이퍼 없음"}}) == "오류: 웨이퍼 없음"
    assert al.tool_result_summary({"tool": None, "result": None}) == "결과 없음"


def test_report_view_121937():
    v = al.report_view(_summary(RUN_121937))
    assert v["source"] == al.SOURCE_LEGACY and v["validation_outcome"] is None and not v["blocked"]
    assert v["judgement"] == {"tool": "hold_measurement", "call_order": 1, "report": "hold_measurement", "same": True}
    assert [t for t, _ in v["findings"]] == ["single_outlier", "repeat_position", "conflicting_evidence"]
    assert v["review_priority"] == al.PRIORITY_KO["high"]
    assert v["citations"] == ["DOC-02", "DOC-03", "DOC-04", "DOC-05"] and len(v["cause_candidates"]) == 3
    assert v["report_text"].startswith("[S0116 균일도 판정 조사 보고 초안]")


def test_report_view_judgement_changed_is_shown():
    s = _summary(RUN_121937)
    s["report_json"]["judgement"] = "normal"
    j = al.report_view(s)["judgement"]
    assert j["tool"] == "hold_measurement" and j["report"] == "normal" and j["same"] is False


def _with_attempts(s, outcome, reports, validations):
    s["validation_outcome"] = outcome
    s["attempts"] = [{"attempt": i + 1, "kind": "first" if i == 0 else "rewrite", "report_json": r,
                      "report_parse_error": None, "validation": v, "tool_calls_added": []}
                     for i, (r, v) in enumerate(zip(reports, validations))]
    return s


def test_report_view_rewrite_lists_mismatches_per_attempt():
    s = _summary(RUN_121937)
    bad = {**s["report_json"], "report_text": s["report_json"]["report_text"].replace("0.3976", "0.4776", 1)}
    v1 = vr.validate_report(bad, s["tool_calls"])
    v2 = vr.validate_report(s["report_json"], s["tool_calls"])
    s = _with_attempts(s, ra.OUTCOME_REWRITE.format(n=1), [bad, s["report_json"]], [v1, v2])
    s["final_report"] = s["report_json"]
    v = al.report_view(s)
    assert v["source"] == al.SOURCE_FINAL and v["validation_outcome"] == "재작성 후 통과(1회)"
    assert [(a["attempt"], a["kind"], a["passed"]) for a in v["attempts"]] == [(1, "첫 시도", False), (2, "재작성", True)]
    assert v["attempts"][0]["mismatches"][0]["보고서 값"] == "0.4776" and v["attempts"][1]["mismatches"] == []


def test_report_view_blocked_shows_last_attempt_and_fallback():
    s = _summary(RUN_121937)
    bad = {**s["report_json"], "report_text": "B 0.4776"}
    val = vr.validate_report(bad, s["tool_calls"])
    s = _with_attempts(s, ra.OUTCOME_BLOCKED, [s["report_json"], bad], [val, val])
    s["final_report"] = vr.FALLBACK_MESSAGE
    v = al.report_view(s)
    assert v["blocked"] and v["final_text"] == vr.FALLBACK_MESSAGE and v["source"] == al.SOURCE_BLOCKED
    assert v["report"] == bad and v["report_text"] == "B 0.4776"


# ---------------------------------------------------------------------------
# 검증기 직접 해 보기 (지금 실행)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("run_id", [RUN_121937, RUN_113355, RUN_EVAL_A1])
def test_try_validator_original_text_passes(run_id):
    s = _summary(run_id)
    res = al.try_validator(s, al.report_view(s)["report_text"])
    assert res["passed"] is True and res["mismatches"] == [] and res["fallback"] is None


@pytest.mark.parametrize("run_id", [RUN_121937, RUN_113355, RUN_EVAL_A1])
def test_try_validator_one_number_changed_is_blocked(run_id):
    s = _summary(run_id)
    before = copy.deepcopy(s)
    text = al.report_view(s)["report_text"]
    assert "0.3976" in text
    res = al.try_validator(s, text.replace("0.3976", "0.4776", 1))
    assert res["passed"] is False and res["fallback"] == vr.FALLBACK_MESSAGE
    assert [(m["종류"], m["보고서 값"]) for m in res["mismatches"]] == [("report_text 숫자", "0.4776")]
    assert set(res["mismatches"][0]) == set(al.MISMATCH_COLUMNS)
    assert s == before                      # 기록(판정·used_values·도구 결과)은 그대로


EXPECTED_SENTENCE = ("보고서 숫자 0.4776: 도구 결과(used_values)에 같은 값이 없습니다. "
                     "가장 가까운 값은 0.4544(get_neighbor_trend)입니다.")


def test_mismatch_sentence_is_built_from_fields():
    """설명 칸은 검증기 detail 이 아니라 필드로 만든 문장. 가장 가까운 값은 넷째 자리 반올림, 원래 값은 별도 칸."""
    s = _summary(RUN_EVAL_A1)
    text = al.report_view(s)["report_text"].replace("0.3976", "0.4776", 1)
    raw = vr.validate_report({**al.report_view(s)["report"], "report_text": text}, s["tool_calls"])["mismatches"]
    rows = al.try_validator(s, text)["mismatches"]
    assert rows == [{"종류": "report_text 숫자", "보고서 값": "0.4776",
                     "가장 가까운 도구 값(원래 값)": "0.4544366517163489", "도구": "get_neighbor_trend",
                     "설명": EXPECTED_SENTENCE}]
    assert rows[0]["설명"] != raw[0]["detail"] and "report_text 의" not in rows[0]["설명"]


SENTENCE_CASES = [
    ({"kind": "report_number", "text_value": "0.4776", "nearest_tool_value": 0.4544366517163489,
      "tool": "get_neighbor_trend"}, EXPECTED_SENTENCE),
    ({"kind": "report_number", "text_value": "12%", "nearest_tool_value": None, "tool": None},
     "보고서 숫자 12%: 도구 결과(used_values)에 같은 값이 없습니다. 비교할 used_values 값이 없습니다."),
    ({"kind": "report_number", "text_value": "7", "nearest_tool_value": 6, "tool": "get_neighbor_trend"},
     "보고서 숫자 7: 도구 결과(used_values)에 같은 값이 없습니다. 가장 가까운 값은 6(get_neighbor_trend)입니다."),
    ({"kind": "used_value", "text_value": 0.91, "nearest_tool_value": 0.397552873845818, "tool": "get_judgement"},
     "used_values 값 0.91: get_judgement 결과에 같은 값이 없습니다. 가장 가까운 값은 0.3976입니다."),
    ({"kind": "used_value", "text_value": 0.5, "nearest_tool_value": None, "tool": "get_equipment_profile"},
     "used_values 값 0.5: get_equipment_profile 결과에서 비교할 숫자를 찾지 못했습니다"
     "(호출하지 않았거나 결과에 숫자가 없음)."),
    ({"kind": "used_value", "text_value": "약 0.4", "nearest_tool_value": None, "tool": "get_judgement"},
     "used_values 값 약 0.4: 숫자가 아닙니다."),
    ({"kind": "used_value", "text_value": 0.4, "nearest_tool_value": None, "tool": None},
     "used_values 값 0.4: 출처 도구가 적혀 있지 않습니다."),
    ({"kind": "judgement", "text_value": "normal", "nearest_tool_value": "hold_measurement", "tool": "get_judgement"},
     "보고서 판정 normal: get_judgement 판정(hold_measurement)과 다릅니다."),
    ({"kind": "judgement", "text_value": "normal", "nearest_tool_value": None, "tool": "get_judgement"},
     "보고서 판정 normal: get_judgement 결과가 없어 판정을 대조할 수 없습니다."),
]


@pytest.mark.parametrize("m, expected", SENTENCE_CASES)
def test_mismatch_sentence_has_no_particle_after_number(m, expected):
    sentence = al.mismatch_sentence(m)
    assert sentence == expected
    assert not NUMBER_PARTICLE.search(sentence), sentence
    assert "'가 " not in sentence and "'이 " not in sentence


def test_nearest_text_rounds_to_four_places():
    assert al.nearest_text(0.4544366517163489) == "0.4544"
    assert al.nearest_text(0.45445) == "0.4545"                # 반올림(ROUND_HALF_UP)
    assert al.nearest_text(1.4301) == "1.4301" and al.nearest_text(6.0) == "6.0" and al.nearest_text(17) == "17"
    assert al.nearest_text("hold_measurement") == "hold_measurement" and al.nearest_text(None) == al.NONE_TEXT


def test_try_validator_needs_parsed_report():
    s = _summary(RUN_121937)
    s["report_json"] = None
    with pytest.raises(ValueError):
        al.try_validator(s, "본문")


# ---------------------------------------------------------------------------
# 차단 시연 사례
# ---------------------------------------------------------------------------
def test_blocked_case_view():
    case = json.loads(BLOCKED_CASE.read_text(encoding="utf-8"))
    c = al.blocked_case_view(case)
    assert c["base_run"] == RUN_EVAL_A1 and c["wafer_id"] == "S0116"
    assert c["note"] == "의도적으로 만든 시연 사례, 기반: 9회 평가 A 첫 실행"
    assert [ch["원래 값 → 바꾼 값"] for ch in c["changes"]] == ["0.3976 → 0.4776"]
    assert [(ch["도구"], ch["도구 결과 필드"]) for ch in c["changes"]] == [("get_judgement", "metrics.thickness.B")]
    assert c["original_passed"] is True and c["blocked"] is True
    assert [m["보고서 값"] for m in c["mismatches"]] == ["0.4776"] and c["fallback"] == vr.FALLBACK_MESSAGE
    assert [m["설명"] for m in c["mismatches"]] == [EXPECTED_SENTENCE]
    assert al.load_blocked_case(RUNS) == case


def _line_with(text, value):
    i = text.find(value)
    return text[text.rfind("\n", 0, i) + 1:(text.find("\n", i) + 1 or len(text) + 1) - 1]


def test_blocked_case_excerpt_is_whole_line_from_line_start():
    """바뀐 값이 든 줄을 줄 처음부터 끝까지(200자 줄이라 자르지 않음). 바뀐 값만 굵게."""
    case = json.loads(BLOCKED_CASE.read_text(encoding="utf-8"))
    c = al.blocked_case_view(case, RUNS)
    assert c["excerpt_source"] == "base_run"
    base = _summary(RUN_EVAL_A1)["report_json"]["report_text"]
    line = _line_with(base, "0.3976")
    assert line.startswith("■ 지표별 근거: ") and len(line) <= al.EXCERPT_MAX
    before, after = c["excerpt_before"], c["excerpt_after"]
    assert (before["cut_start"], before["cut_end"], after["cut_start"], after["cut_end"]) == (False,) * 4
    assert al.excerpt_plain(before) == line and before["value"] == "0.3976"
    assert al.excerpt_plain(after) == line.replace("0.3976", "0.4776", 1) and after["value"] == "0.4776"
    assert before["before"].startswith("■ 지표별 근거: ") and after["before"].startswith("■ 지표별 근거: ")
    assert al.excerpt_html(after) == ("<div>" + line.replace("0.3976", "<b>0.4776</b>", 1) + "</div>")


def test_line_excerpt_cuts_long_line_at_sentence_boundaries():
    s0 = "라" * 200 + " 맨 앞 문장입니다."
    s1, s2, s3, s4 = "가" * 50 + " 첫 문장입니다.", "B 0.4776으로 낮습니다.", "나" * 50 + " 셋째 문장입니다.", "다" * 200 + " 끝."
    text = "앞줄\n" + " ".join((s0, s1, s2, s3, s4)) + "\n뒷줄"
    i = text.find("0.4776")
    ex = al.line_excerpt(text, i, i + 6, max_len=150)
    assert al.excerpt_plain(ex) == "… " + " ".join((s1, s2, s3)) + " …"       # s0이나 s4를 붙이면 150자를 넘음
    assert ex["value"] == "0.4776" and ex["cut_start"] is True and ex["cut_end"] is True
    ex = al.line_excerpt(text, i, i + 6, max_len=40)
    assert al.excerpt_plain(ex) == "… " + s2 + " …"                             # 소수점은 문장 끝이 아님


def test_line_excerpt_cuts_long_sentence_at_spaces():
    words = [f"단어{k:02d}" for k in range(60)]
    words[30] = "0.4776으로"
    text = " ".join(words)
    i = text.find("0.4776")
    ex = al.line_excerpt(text, i, i + 6, max_len=60)
    shown = ex["before"] + ex["value"] + ex["after"]
    assert ex["cut_start"] and ex["cut_end"] and len(shown) <= 60
    assert shown.split(" ")[0] in words and shown.split(" ")[-1] in words      # 단어 중간에서 자르지 않음
    assert "0.4776으로" in shown


def test_excerpt_html_escapes_text():
    text = "a <script>x</script> & B 0.4776 <b>"
    i = text.find("0.4776")
    h = al.excerpt_html(al.line_excerpt(text, i, i + 6))
    assert h == "<div>a &lt;script&gt;x&lt;/script&gt; &amp; B <b>0.4776</b> &lt;b&gt;</div>"


def test_blocked_case_excerpt_falls_back_to_case_file(tmp_path):
    """바탕 기록이 없으면 사례 파일의 본문 일부(글자 수로 자른 창)를 단어 경계까지 줄여 쓴다."""
    case = json.loads(BLOCKED_CASE.read_text(encoding="utf-8"))
    c = al.blocked_case_view(case, tmp_path)
    assert c["excerpt_source"] == "case_file"
    before = c["excerpt_before"]
    assert before["before"].startswith("■ 지표별 근거: ") and before["cut_start"] is False   # 창 안의 줄바꿈 다음
    assert before["cut_end"] is True
    stored = case["injected_change"]["excerpt_before"]
    plain = al.excerpt_plain(before)
    assert plain.endswith(" …") and plain[:-2] in stored                         # 끝은 단어 경계(공백 앞)
    assert stored.split("\n")[1].startswith(plain[:-2] + " ")
    assert c["excerpt_after"]["value"] == "0.4776"


def test_archived_dev_case_is_kept():
    """예전 차단 사례(113355 기반)는 이름만 바꿔 보관했다."""
    case = json.loads(ARCHIVED_CASE.read_text(encoding="utf-8"))
    assert case["base_run"] == RUN_113355 and case["blocked"] is True


@pytest.mark.parametrize("case_path", [BLOCKED_CASE, ARCHIVED_CASE], ids=lambda p: p.name)
def test_blocked_case_is_reproduced_by_live_validator(case_path):
    """사례 파일의 차단 결과가 지금 검증기로 바탕 기록 본문에 같은 변경을 넣었을 때와 같다."""
    case = json.loads(case_path.read_text(encoding="utf-8"))
    inj = case["injected_change"]
    s = _summary(case["base_run"])
    text = al.report_view(s)["report_text"]
    off, old = inj["report_text_offset"], inj["original_text_value"]
    assert text[off:off + len(old)] == old
    res = al.try_validator(s, text[:off] + inj["injected_text_value"] + text[off + len(old):])
    assert res["passed"] is False
    assert res["mismatches"] == al.mismatch_rows(case["blocked_result"]["mismatches"])


# ---------------------------------------------------------------------------
# 문구
# ---------------------------------------------------------------------------
def test_agent_page_texts():
    assert al.REPLAY_NOTICE == "이 화면은 로컬에서 실행한 기록을 다시 보여 줍니다. 배포 앱에서 에이전트를 새로 실행하지 않습니다."
    assert al.LIVE_NOTICE == "이 부분은 기록 재생이 아니라 지금 실행됩니다"
    assert "가상 샘플" in al.AGENT_SAMPLE_NOTE and "의도적으로 만든 시연 사례" in al.BLOCKED_CASE_NOTICE
    texts = [al.REPLAY_BADGE, al.REPLAY_NOTICE, al.AGENT_SAMPLE_NOTE, al.LIVE_BADGE, al.LIVE_NOTICE, al.TRY_HELP,
             al.BLOCKED_CASE_BADGE, al.BLOCKED_CASE_NOTICE, al.OUTCOME_LEGACY, al.SOURCE_FINAL, al.SOURCE_BLOCKED,
             al.SOURCE_LEGACY, *al.PRIORITY_KO.values(), *al.FINDING_KO.values()]
    assert not [t for t in texts for w in BANNED if w in t]


# ---------------------------------------------------------------------------
# 화면 (Streamlit AppTest, 고정 기록만 담은 임시 runs 폴더)
# ---------------------------------------------------------------------------
def _plain(s) -> str:
    """마크다운 이스케이프(\\( 등)를 뺀 글자. 앱은 에이전트·코드 문자열을 이스케이프해서 그린다."""
    return re.sub(r"\\(.)", r"\1", str(s))


def _page_texts(at) -> list[str]:
    out = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "text", "header", "subheader"):
        out += [_plain(e.value) for e in getattr(at, kind)]
    out += [f"{m.label} {m.value}" for m in at.metric]
    return out


def _card(at, key) -> tuple[str, str, list[str]]:
    """요약 카드: (라벨, 값 마크다운, 설명들). 이스케이프는 뺀다."""
    block = at.get_by_key(key)
    captions = [_plain(c.value) for c in block.caption]
    return captions[0], _plain(block.markdown[0].value), captions[1:]


def _run_agent_page(monkeypatch, runs_dir):
    monkeypatch.setattr(al, "RUNS_DIR", runs_dir)
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["page"] = PAGE_AGENT
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_agent_page_replays_default_run(monkeypatch, fixed_runs):
    at = _run_agent_page(monkeypatch, fixed_runs)
    assert at.selectbox(key="agent_run").value == RUN_EVAL_A1
    texts = _page_texts(at)
    joined = "\n".join(texts)
    for needle in (al.REPLAY_NOTICE, al.REPLAY_BADGE, al.LIVE_NOTICE, al.BLOCKED_CASE_NOTICE, al.AGENT_SAMPLE_NOTE,
                   "가상 샘플 데이터", "실행 시각 2026-12-09 14:46:29", "소요 시간 1분 43초", f"실행 ID {RUN_EVAL_A1}",
                   "get_judgement 판정(호출 1) hold_measurement", "보고서 판정 hold_measurement",
                   f"바탕 기록 {RUN_EVAL_A1}"):
        assert needle in joined, needle
    assert not [t for t in texts for w in BANNED if w in t]
    # 맨 위 요약 카드 4개
    assert _card(at, "card_judgement") == ("판정 유지", "#### :green-background[유지됨]", [])
    assert "판정 유지: get_judgement 판정(호출 1) hold_measurement · 보고서 판정 hold_measurement" in texts
    assert _card(at, "card_outcome") == ("검증기 결과", "#### :green-background[1차 통과]", ["시도 1회"])
    assert _card(at, "card_priority")[:2] == ("검토 우선순위", "#### " + al.PRIORITY_KO["high"])
    assert _card(at, "card_tools")[:2] == ("도구 호출 수", "#### 6회")
    # 도구 호출: 번호 단계마다 도구 이름, 고른 이유 전체 문장, 결과 요약 한 줄, 원본 JSON 펼침
    calls = _summary(RUN_EVAL_A1)["tool_calls"]
    for i, c in enumerate(calls, 1):
        step = at.get_by_key(f"step_{RUN_EVAL_A1}_{i}")
        assert _plain(step.markdown[0].value) == f"**{i}. {c['tool']}** · 1차"
        assert [t.value for t in step.text] == [c["reason"]]
        assert _plain(step.caption[0].value) == al.tool_result_summary(c)
        assert len(step.json) == 1
    tables = [df.value for df in at.dataframe]
    assert not any(list(t.columns) == list(al.TOOL_TABLE_COLUMNS) for t in tables)    # 넓은 표는 없앰
    assert any("원래 값 → 바꾼 값" in t.columns and "0.3976 → 0.4776" in set(t["원래 값 → 바꾼 값"]) for t in tables)
    assert len(at.json) == 6                               # 도구 호출마다 원본 JSON
    assert [t.label for t in at.tabs] == ["검증기 직접 해 보기", "차단 시연 사례"]


def test_agent_page_try_validator_and_reset(monkeypatch, fixed_runs):
    at = _run_agent_page(monkeypatch, fixed_runs)
    text_key = f"try_text_{RUN_EVAL_A1}"
    original = at.text_area(key=text_key).value
    at.button(key=f"try_run_btn_{RUN_EVAL_A1}").click().run()
    assert any(s.value.startswith("통과") for s in at.success)

    at.text_area(key=text_key).input(original.replace("0.3976", "0.4776", 1))
    at.button(key=f"try_run_btn_{RUN_EVAL_A1}").click().run()
    assert not at.exception
    assert any(e.value.startswith("차단: 불일치 1건") for e in at.error)
    assert not any(s.value.startswith("통과") for s in at.success)

    at.button(key=f"try_reset_btn_{RUN_EVAL_A1}").click().run()
    assert at.text_area(key=text_key).value == original
    assert not any(e.value.startswith("차단") for e in at.error)


def _mismatch_tables(at):
    """불일치 표(열이 MISMATCH_COLUMNS 인 표). AppTest 는 표의 key 를 주지 않아 열로 찾는다. 화면 순서대로."""
    return [df.value for df in at.dataframe if list(df.value.columns) == list(al.MISMATCH_COLUMNS)]


def test_agent_page_counts_and_blocked_case_display(monkeypatch, count_runs):
    at = _run_agent_page(monkeypatch, count_runs)
    assert any(_plain(c.value) == f"{COUNT_TEXT}. {al.RUN_KIND_HELP}" for c in at.caption)
    for key, value in (("excerpt_before", "0.3976"), ("excerpt_after", "0.4776")):
        (shown,) = [e.value for e in at.get_by_key(key).html]
        assert shown.startswith("<div>■ 지표별 근거: ") and f"<b>{value}</b>" in shown
    (mm,) = _mismatch_tables(at)                     # 기본 기록(eval_A1)은 1차 통과라 차단 사례 표 하나뿐
    assert list(mm.columns) == list(al.MISMATCH_COLUMNS) and list(mm["설명"]) == [EXPECTED_SENTENCE]
    assert list(mm["가장 가까운 도구 값(원래 값)"]) == ["0.4544366517163489"]


RUN_DEMO = "agent_rewrite_demo_A_20261209-154718"


def test_agent_page_attempt_mismatch_sentences(monkeypatch, fixed_runs):
    """시도별 검증 결과(재작성 루프 시연 기록의 1차 차단)도 필드로 만든 문장을 쓴다."""
    shutil.copy(RUNS / f"{RUN_DEMO}{al.SUMMARY_SUFFIX}", fixed_runs)
    at = _run_agent_page(monkeypatch, fixed_runs)
    at.selectbox(key="agent_run").select(RUN_DEMO).run()
    assert not at.exception
    summary = al.load_run(fixed_runs / f"{RUN_DEMO}{al.SUMMARY_SUFFIX}")
    raw = summary["attempts"][0]["validation"]["mismatches"]
    expected = [al.mismatch_sentence(m) for m in raw]
    assert len(raw) >= 1 and summary["attempts"][-1]["validation"]["passed"] is True
    attempt_tables, blocked_table = _mismatch_tables(at)[:-1], _mismatch_tables(at)[-1]   # 차단 사례 표는 맨 아래
    assert [list(t["설명"]) for t in attempt_tables] == [expected]
    assert list(blocked_table["설명"]) == [EXPECTED_SENTENCE]
    for sentence, m in zip(expected, raw):
        assert sentence != m["detail"] and not NUMBER_PARTICLE.search(sentence), sentence


def test_agent_page_other_run_and_unreadable_file(monkeypatch, fixed_runs):
    (fixed_runs / "agent_eval_B1_20000101-000000_summary.json").write_text('{"run_at": ', encoding="utf-8")
    at = _run_agent_page(monkeypatch, fixed_runs)
    at.selectbox(key="agent_run").select("agent_eval_B1_20000101-000000").run()
    assert not at.exception
    assert any("기록을 읽지 못했습니다" in e.value for e in at.error)
    at.selectbox(key="agent_run").select(RUN_121937).run()
    assert not at.exception and any(f"실행 ID {RUN_121937}" in c.value for c in at.caption)
    assert _card(at, "card_outcome")[1] == f"#### :gray-background[{al.OUTCOME_LEGACY}]"
