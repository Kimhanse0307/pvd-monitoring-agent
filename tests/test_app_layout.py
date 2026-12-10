"""화면 1~3 배치·가독성 검사: 보이는 숫자가 배치를 바꾸기 전과 같은지, 맨 위 결론, 배지 색, 보고서 본문 나누기, 사이드바 문구.

숫자 기대값은 배치 변경 전 화면(커밋 ee29fa6)에서 출력한 값을 그대로 옮겼다. 화면 3은 고정 기록 파일만 쓴다.
"""
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app_logic as al  # noqa: E402
import pvd_core as pc  # noqa: E402
import run_agent as ra  # noqa: E402

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(ROOT / "app.py")
RUNS = ROOT / "runs"
PAGE_DETAIL = "화면 2: 웨이퍼 상세"
PAGE_AGENT = "화면 3: 에이전트 조사 기록"
RUN_EVAL_A1 = "agent_eval_A1_20261209-144629"
RUN_DEMO = "agent_rewrite_demo_A_20261209-154718"
FIXED_RUNS = ("agent_A_20261209-121937", "agent_A_20261209-113355", RUN_EVAL_A1, RUN_DEMO)


def _plain(s) -> str:
    """마크다운 이스케이프(\\( 등)를 뺀 글자."""
    return re.sub(r"\\(.)", r"\1", str(s))


def _run(monkeypatch, runs_dir, **state):
    monkeypatch.setattr(al, "RUNS_DIR", runs_dir)
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _table(at, columns):
    (df,) = [d.value for d in at.dataframe if list(d.value.columns) == list(columns)]
    return df


@pytest.fixture
def fixed_runs(tmp_path):
    d = tmp_path / "runs"
    d.mkdir()
    for rid in FIXED_RUNS:
        shutil.copy(RUNS / f"{rid}{al.SUMMARY_SUFFIX}", d)
    shutil.copy(RUNS / al.BLOCKED_CASE_NAME, d)
    return d


# ---------------------------------------------------------------------------
# 화면 1: 영역마다 핵심 숫자가 먼저, 숫자는 배치 변경 전과 같음
# (영역 A 핵심 숫자 라벨은 '사람 검토', 영역 B 핵심 숫자는 케이스별 건수의 합 — 화면 1 문구 수정 뒤 출력값)
# ---------------------------------------------------------------------------
PAGE1_AREA_AB = {"우리 규칙: 사람 검토": "33장", "일반 3σ 경보": "41장", "사람 검토 비율": "0.63%",
                 "규칙 로직 단위 테스트": "200/200건 일치",
                 "보류 대상 → 보류 판정": "16/16건 일치", "보류 대상을 anomaly로 판정": "0건"}
AREA_A_COUNTS = [0, 2, 31, 0, 5175]                 # 웨이퍼 판정 분포(anomaly, hold_borderline, …, normal)
AREA_A_CROSSTAB = [[5, 36], [28, 5139]]
AREA_A_WHY = [36, 5, 28]
AREA_B_PER_CASE = ["165/165건 일치", "10/10건 일치", "6/6건 일치", "4/4건 일치", "4/4건 일치", "3/3건 일치",
                   "3/3건 일치", "5/5건 일치"]
REAL_EVAL_CREATED = "2026-12-09 15:09:23"           # 아래 영역 C 고정값을 출력한 채점 파일의 채점 시각
REAL_EVAL_METRICS = {"실행": "9회", "1차 통과": "9건", "재작성 후 통과": "0건", "최종 차단": "0건"}
REAL_EVAL_ITEMS = {"A (S0116)": ["3/3", "3/3", "3/3", "3/3", "3/3"],
                   "B (S0025)": ["3/3", "1/3", "3/3", "3/3", "0/3"],
                   "C (S0119)": ["3/3", "3/3", "3/3", "3/3", "0/3"]}


def test_page1_area_a_b_key_numbers_first_and_unchanged(monkeypatch, tmp_path):
    at = _run(monkeypatch, tmp_path)                 # 채점 파일 없음: 영역 C 는 '평가 기록 없음'
    assert [m.label for m in at.metric] == list(PAGE1_AREA_AB)       # 영역 A·B 각각 핵심 숫자가 맨 앞
    assert {m.label: m.value for m in at.metric} == PAGE1_AREA_AB
    wafers, crit = al.load_inputs()
    rs = al.real_scorecard(crit)
    assert PAGE1_AREA_AB["우리 규칙: 사람 검토"] == f"{rs['to_human']:,}장"
    assert PAGE1_AREA_AB["일반 3σ 경보"] == f"{rs['a_alarm']:,}장"

    assert list(_table(at, ["판정", "설명", "웨이퍼 수"])["웨이퍼 수"]) == AREA_A_COUNTS
    crosstab = _table(at, ["우리 규칙: 사람 검토", "우리 규칙: 정상"])
    assert crosstab.to_numpy().tolist() == AREA_A_CROSSTAB
    assert list(crosstab.index) == ["일반 3σ 경보 O", "일반 3σ 경보 X"]
    assert list(_table(at, ["구분", "웨이퍼 수", "설명"])["웨이퍼 수"]) == AREA_A_WHY
    assert list(_table(at, ["케이스", "기대 판정", "결과"])["결과"]) == AREA_B_PER_CASE


def _match_counts(text: str) -> tuple[int, int]:
    k, n = re.fullmatch(r"(\d+)/(\d+)건 일치", text).groups()
    return int(k), int(n)


def test_page1_area_b_total_is_sum_of_per_case_counts(monkeypatch, tmp_path):
    """영역 B 핵심 숫자 = 화면의 케이스별 결과(k/n)를 더한 값. 판정을 다시 세지 않고 표의 건수를 더한다."""
    at = _run(monkeypatch, tmp_path)
    shown = {m.label: m.value for m in at.metric}
    per_case = [_match_counts(t) for t in _table(at, ["케이스", "기대 판정", "결과"])["결과"]]
    total_k, total_n = _match_counts(shown["규칙 로직 단위 테스트"])
    assert (total_k, total_n) == (sum(k for k, _ in per_case), sum(n for _, n in per_case))
    assert shown["규칙 로직 단위 테스트"] == "200/200건 일치"
    assert [(m.label, m.value) for m in at.get_by_key("keynum_b").metric] == [("규칙 로직 단위 테스트", "200/200건 일치")]
    assert [m.label for m in at.get_by_key("keynum_a").metric] == ["우리 규칙: 사람 검토"]
    wafers, crit = al.load_inputs()
    assert total_n == len(wafers)                            # 케이스별 표가 가상 샘플 전체를 덮는다

    results, check = al.judge_all(wafers, crit)
    ss = al.sample_scorecard(wafers, results, al.load_truth(), check)
    assert ss["case_counts"] == [_match_counts(t) for t in ss["per_case"]["결과"]]
    assert (ss["total_matched"], ss["total_n"]) == (total_k, total_n)
    assert ss["total_text"] == al.match_text(total_k, total_n)
    # 핵심 숫자 아래 세부: 보류 대상 → 보류 판정
    labels = [m.label for m in at.metric]
    assert labels.index("규칙 로직 단위 테스트") + 1 == labels.index("보류 대상 → 보류 판정")
    assert shown["보류 대상 → 보류 판정"] == ss["held_text"] == "16/16건 일치"


def test_page1_area_c_key_number_from_scores_file(monkeypatch):
    path = RUNS / al.EVAL_SCORES_NAME
    if not path.exists():
        pytest.skip("runs/eval_scores.json 없음")
    ev = al.eval_scorecard(al.load_eval_scores(path))
    at = _run(monkeypatch, RUNS)
    labels = [m.label for m in at.metric]
    shown = {m.label: m.value for m in at.metric}
    assert labels[len(PAGE1_AREA_AB):] == ["실행", *al.EVAL_OUTCOME_COLUMNS]     # 영역 C 핵심 숫자가 맨 앞
    assert shown["실행"] == f"{ev['n_runs']}회"
    assert all(shown[g] == f"{ev['outcome_totals'][g]}건" for g in al.EVAL_OUTCOME_COLUMNS)
    assert any(c.value.startswith(f"채점 {ev['created_at']} · 평가 대상 동결 {ev['frozen_at']}") for c in at.caption)
    if ev["created_at"] == REAL_EVAL_CREATED:        # 2차 평가로 채점 파일이 바뀌면 아래 고정값은 이전 기록의 값
        assert {k: shown[k] for k in REAL_EVAL_METRICS} == REAL_EVAL_METRICS
        items = _table(at, ["항목", *REAL_EVAL_ITEMS])
        assert {c: list(items[c]) for c in REAL_EVAL_ITEMS} == REAL_EVAL_ITEMS


# ---------------------------------------------------------------------------
# 화면 2: 맨 위 판정 배지, 두께·면저항 카드, 사유·입력값 카드(숫자는 배치 변경 전과 같음)
# ---------------------------------------------------------------------------
# 데모 라벨: (웨이퍼 판정 배지, 두께, 면저항, 판정 사유·사람 확인 지점 카드, 사람이 확인할 입력값 카드)
PAGE2 = {
    "기준 초과": (":red-background[이상(자동 경보) · H2, H3]", "이상(자동 경보)", "정상",
              ["**판정 사유**", "- 두께: B 2.117 > 보류 상한 1.746", "- 면저항: B 0.747 < 보류 하한 1.539",
               "**사람 확인 지점**", "- H2 원인 후보 검수", "- H3 승인"],
              ["**사람이 확인할 입력값: 해당 장비의 P95 초과 비율**", "- equipment_7: 장비 경고 없음"]),
    "경계": (":orange-background[경계 보류 · 담당자 이상 여부 판단]", "경계 보류", "정상",
           ["**판정 사유**", "- 두께: B 1.700, 보류 구간 [1.658, 1.746] 안", "- 면저항: B 0.639 < 보류 하한 1.539",
            "**사람 확인 지점**", "- 담당자 이상 여부 판단"],
           ["**사람이 확인할 입력값: B값과 보류 구간**", "- 두께: B 1.700, 보류 하한 1.658, 상한 1.746"]),
    "결측": (":orange-background[결측 보류 · 재측정 여부 판단]", "결측 보류", "결측 보류",
           ["**판정 사유**", "- 두께: 결측 3점(기준: 3점 이상이면 보류)", "- 면저항: 결측 3점(기준: 3점 이상이면 보류)",
            "**사람 확인 지점**", "- 재측정 여부 판단"],
           ["**사람이 확인할 입력값: 결측 위치 번호**", "- 두께: 2, 7, 13", "- 면저항: 2, 7, 13"]),
    "측정 오류 의심": (":orange-background[측정 오류 의심 보류 · H4]", "정상", "측정 오류 의심 보류",
                  ["**판정 사유**", "- 두께: B 0.376 < 보류 하한 1.658",
                   "- 면저항: 최대 |z| 6.00(위치 16) ≥ 4이고, 그 점을 뺀 B 0.549 < 보류 하한 1.539",
                   "**사람 확인 지점**", "- H4 측정 오류/장비 문제 판단"],
                  ["**사람이 확인할 입력값: 튄 점의 위치와 |z|, 그 점을 뺀 B**", "- 면저항: 위치 16, |z| 6.00, 그 점을 뺀 B 0.549"]),
}


@pytest.mark.parametrize("label", list(PAGE2))
def test_page2_cards_and_numbers_unchanged(monkeypatch, tmp_path, label):
    verdict, thick, resist, reason, inputs = PAGE2[label]
    wid = al.demo_targets(al.load_truth())[label]
    at = _run(monkeypatch, tmp_path, page=PAGE_DETAIL, wafer=wid)
    top = at.get_by_key("decision_wafer")
    assert _plain(top.markdown[0].value) == "### " + verdict
    for key, name in (("decision_thickness", thick), ("decision_resistance", resist)):
        assert _plain(at.get_by_key(key).markdown[0].value) == f"#### **{name}**"
    assert [m.value for m in at.get_by_key("card_reason").markdown] == reason
    assert [m.value for m in at.get_by_key("card_input").markdown] == inputs
    (exp,) = [e for e in at.expander if e.label == "지표 B와 확정 기준, 보류 구간"]
    assert len(exp.dataframe) == 1                   # 기준값·보류 구간 표는 펼쳐 보기 안


def test_verdict_text_uses_existing_korean_names():
    """화면 2 맨 위 배지: 화면 1과 같은 한국어 이름(DECISION_KO) + 사람 확인 지점(H 번호가 있으면 번호만)."""
    assert al.verdict_text("hold_measurement", ["H4 측정 오류/장비 문제 판단"]) == "측정 오류 의심 보류 · H4"
    assert al.verdict_text("anomaly", ["H2 원인 후보 검수", "H3 승인"]) == "이상(자동 경보) · H2, H3"
    assert al.verdict_text("hold_missing", ["재측정 여부 판단"]) == "결측 보류 · 재측정 여부 판단"
    for d in pc.DECISIONS:
        assert al.verdict_text(d, []) == al.DECISION_KO[d]
    assert al.checkpoint_short(["H4 측정 오류/장비 문제 판단", "H10 기타", "담당자 판단"]) == ["H4", "H10", "담당자 판단"]


def test_md_escape_keeps_text():
    s = "B 0.3976 (위치 16) *강조* _x_ [a](b) # 1. - + | < > ~ $ : !"
    assert _plain(al.md_escape(s)) == s
    assert al.md_escape("1. a") == "1\\. a" and al.md_escape("$x$") == "\\$x\\$"


# ---------------------------------------------------------------------------
# 화면 3: 보고서 본문 나누기
# ---------------------------------------------------------------------------
def _rebuilt(sec) -> str:
    return sec["intro"] + "".join(al.SECTION_MARK + (f"{s['title']}:" if s["title"] else "") + s["body"]
                                  for s in sec["sections"])


@pytest.mark.parametrize("run_id", FIXED_RUNS)
def test_report_sections_keep_every_character(run_id):
    """■ 항목으로 나눠도 원문 글자가 그대로다(공백 제외 비교). 소제목은 ■ 뒤 첫 구절."""
    text = al.report_view(al.load_run(RUNS / f"{run_id}{al.SUMMARY_SUFFIX}"))["report_text"]
    sec = al.report_sections(text)
    assert len(sec["sections"]) == text.count(al.SECTION_MARK)
    assert re.sub(r"\s", "", _rebuilt(sec)) == re.sub(r"\s", "", text)


def test_report_sections_titles_eval_a1():
    text = al.report_view(al.load_run(RUNS / f"{RUN_EVAL_A1}{al.SUMMARY_SUFFIX}"))["report_text"]
    sec = al.report_sections(text)
    assert sec["intro"] == ""
    assert [s["title"] for s in sec["sections"]] == [
        "판정", "지표별 근거", "위치 패턴", "이웃 웨이퍼(같은 장비 직전 5장, 가상 샘플)",
        "장비 점검(실데이터 기준, 가상 샘플과 별도 출처)", "해석", "확인 항목 제안", "검토 우선순위 high"]


def test_report_sections_edge_cases():
    assert al.report_sections("") == {"intro": "", "sections": []}
    assert al.report_sections("■ 없는 본문") == {"intro": "", "sections": [{"title": None, "body": "없는 본문"}]}
    assert al.report_sections("본문만 있음") == {"intro": "본문만 있음", "sections": []}
    text = ("머리말\n■ 판정: hold\n이어지는 줄\n■ 시각 14:46 확인\n■ 출처: https://x.y\n문장 중간 ■ 기호\n"
            "■ " + "가" * (al.SECTION_TITLE_MAX + 1) + ": 내용")
    assert al.report_sections(text) == {"intro": "머리말", "sections": [
        {"title": "판정", "body": "hold\n이어지는 줄"},
        {"title": None, "body": "시각 14:46 확인"},
        {"title": "출처", "body": "https://x.y\n문장 중간 ■ 기호"},
        {"title": None, "body": "가" * (al.SECTION_TITLE_MAX + 1) + ": 내용"}]}


def test_report_body_on_screen(monkeypatch, fixed_runs):
    at = _run(monkeypatch, fixed_runs, page=PAGE_AGENT)
    assert at.selectbox(key="agent_run").value == RUN_EVAL_A1
    text = al.report_view(al.load_run(fixed_runs / f"{RUN_EVAL_A1}{al.SUMMARY_SUFFIX}"))["report_text"]
    sec = al.report_sections(text)
    body = at.get_by_key(f"report_body_{RUN_EVAL_A1}")
    assert [_plain(m.value) for m in body.markdown] == [f"**■ {s['title']}**" for s in sec["sections"]]
    assert [t.value for t in body.text] == [s["body"] for s in sec["sections"]]
    (raw,) = [e for e in at.expander if e.label == "원문 그대로 보기"]
    assert [t.value for t in raw.text] == [text]                       # 원문 그대로


# ---------------------------------------------------------------------------
# 배지 색: 기록 재생=파랑, 지금 실행=주황, 시연(주입)·의도적 시연=보라, 통과=초록, 차단=빨강
# ---------------------------------------------------------------------------
def test_outcome_color():
    assert al.outcome_color(ra.OUTCOME_FIRST) == "green"
    assert al.outcome_color(ra.OUTCOME_REWRITE.format(n=2)) == "green"
    assert al.outcome_color(ra.OUTCOME_BLOCKED) == "red"
    assert al.outcome_color(None) == "gray"


def test_badge_colors_on_page3(monkeypatch, fixed_runs):
    at = _run(monkeypatch, fixed_runs, page=PAGE_AGENT)
    assert [m.value for m in at.get_by_key("run_badges").markdown] == [
        f":blue-badge[:material/history: {al.REPLAY_BADGE}]"]
    try_tab, case_tab = at.tabs
    assert f":orange-badge[:material/play_arrow: {al.LIVE_BADGE}]" in [m.value for m in try_tab.markdown]
    assert f":violet-badge[:material/science: {al.BLOCKED_CASE_BADGE}]" in [m.value for m in case_tab.markdown]
    assert [m.value for m in at.get_by_key("blocked_result_badges").markdown] == [
        ":green-badge[원래 보고서: 통과]", ":red-badge[바꾼 보고서: 차단]"]

    at.selectbox(key="agent_run").select(RUN_DEMO).run()
    assert not at.exception
    assert [m.value for m in at.get_by_key("run_badges").markdown] == [
        f":blue-badge[:material/history: {al.REPLAY_BADGE}]", f":violet-badge[:material/science: {al.RUN_KIND_DEMO}]"]
    outcome = al.load_run(fixed_runs / f"{RUN_DEMO}{al.SUMMARY_SUFFIX}")["validation_outcome"]
    assert outcome == ra.OUTCOME_REWRITE.format(n=1)
    assert _plain(at.get_by_key("card_outcome").markdown[0].value) == f"#### :green-background[{outcome}]"
    labels = [e.label for e in at.expander if e.label.startswith("시도 ")]
    assert labels == ["시도 1 (첫 시도) · :red[불일치 1건]", "시도 2 (재작성) · :green[통과]"]


# ---------------------------------------------------------------------------
# 사이드바 문구
# ---------------------------------------------------------------------------
def test_sidebar_note(monkeypatch, tmp_path):
    assert al.SIDEBAR_NOTE == ("판정: pvd_core.judge_wafer (통계 기준). 배포 앱은 LLM을 직접 부르지 않습니다. "
                               "에이전트 조사는 로컬 실행 기록을 재생합니다(화면 3).")
    at = _run(monkeypatch, tmp_path)
    assert at.sidebar.caption[0].value == al.SIDEBAR_NOTE
    for name in ("app.py", "app_logic.py"):
        assert "LLM 미연결" not in (ROOT / name).read_text(encoding="utf-8"), name


# ---------------------------------------------------------------------------
# '사람에게 감' 대신 '사람 검토'(영역 A 핵심 숫자·교차표)
# ---------------------------------------------------------------------------
OLD_REVIEW_WORD = "사람에게 감"


def _all_screen_text(at) -> str:
    """화면에 그려진 모든 요소의 글자(요소 proto 의 문자열 필드)와 표의 열·행 이름·칸."""
    text_format = pytest.importorskip("google.protobuf.text_format")
    parts = []

    def walk(node):
        proto = getattr(node, "proto", None)
        if proto is not None:
            parts.append(text_format.MessageToString(proto, as_utf8=True))
        for child in (getattr(node, "children", None) or {}).values():
            walk(child)

    walk(at.main)
    walk(at.sidebar)
    for df in at.dataframe:
        v = df.value
        parts += [str(c) for c in v.columns] + [str(i) for i in v.index] + [str(x) for x in v.to_numpy().ravel()]
    return "\n".join(parts)


@pytest.mark.parametrize("name", ["app.py", "app_logic.py"])
def test_app_sources_have_no_old_review_word(name):
    assert OLD_REVIEW_WORD not in (ROOT / name).read_text(encoding="utf-8"), name


@pytest.mark.parametrize("page", ["화면 1: 판정 요약", PAGE_DETAIL, PAGE_AGENT])
def test_screens_have_no_old_review_word(monkeypatch, fixed_runs, page):
    at = _run(monkeypatch, fixed_runs, page=page)
    text = _all_screen_text(at)
    assert "가상 샘플" in text                                   # 검사기가 글자를 실제로 읽는지
    assert OLD_REVIEW_WORD not in text
    if page == "화면 1: 판정 요약":
        assert "우리 규칙: 사람 검토" in text


# ---------------------------------------------------------------------------
# 화면 1 영역 A: 숫자 카드 바로 아래 설명 한 줄씩, 별도 안내 한 줄(코드명 없이 한국어)
# ---------------------------------------------------------------------------
# 화면 출력 그대로(숫자는 criteria.json·pc.ALERT_SIGMA_K 에서 읽어 그린 값)
AREA_A_ALERT_NOTE = "두께(25장)나 면저항(33장) 중 하나라도 '학습 구간 평균 + 3×표준편차'를 넘은 웨이퍼(겹치는 웨이퍼는 한 번만 셈)"
AREA_A_RATIO_NOTE = "사람 검토 대상 33장(이상 + 보류) ÷ 전체 5,208장"
AREA_A_SCOPE = "모든 웨이퍼를 사람이 확인할 때와 비교한 검토 대상 비율이며, 실제 업무 시간을 잰 값은 아닙니다."


def _column_with_metric(at, label):
    (col,) = [c for c in at.columns if [m.label for m in c.metric] == [label]]
    return col


def test_page1_area_a_metric_notes(monkeypatch, tmp_path):
    at = _run(monkeypatch, tmp_path)
    alert = _column_with_metric(at, "일반 3σ 경보")
    ratio = _column_with_metric(at, "사람 검토 비율")
    assert [m.value for m in alert.metric] == ["41장"] and [c.value for c in alert.caption] == [AREA_A_ALERT_NOTE]
    assert [m.value for m in ratio.metric] == ["0.63%"] and [c.value for c in ratio.caption] == [AREA_A_RATIO_NOTE]
    captions = [c.value for c in at.caption]
    assert AREA_A_SCOPE in captions
    assert captions.index(AREA_A_SCOPE) == captions.index(AREA_A_RATIO_NOTE) + 1     # 두 카드 아래 별도 한 줄
    assert not any(c.startswith("사람 검토 비율 =") for c in captions)                # 예전 합친 캡션 없음
    for text in (AREA_A_ALERT_NOTE, AREA_A_RATIO_NOTE, AREA_A_SCOPE):
        assert "anomaly" not in text and "hold_" not in text
    # 숫자는 코드에 새로 적지 않고 real_scorecard(criteria.json)에서 읽는다
    rs = al.real_scorecard(al.load_inputs()[1])
    assert al.alert_note(rs) == AREA_A_ALERT_NOTE and al.review_ratio_note(rs) == AREA_A_RATIO_NOTE
    other = {**rs, "a_per_metric": {"thickness": 7, "resistance": 9}, "review_count": 1234, "n": 98765}
    assert "두께(7장)나 면저항(9장)" in al.alert_note(other)
    assert al.review_ratio_note(other) == "사람 검토 대상 1,234장(이상 + 보류) ÷ 전체 98,765장"


DATA_CSV = ROOT / "data" / "apc_spc_AlCu_inputs_outputs.csv"


def test_alert_count_is_union_of_metrics_on_real_data():
    """화면의 일반 3σ 경보 41장 = 두께 25장 ∪ 면저항 33장(겹치는 웨이퍼 한 번). 실데이터를 읽기만 해서 확인한다."""
    if not DATA_CSV.is_file():
        pytest.skip("data/ 실데이터 없음")
    crit = al.load_inputs()[1]
    if pc.md5_of(DATA_CSV) != crit["source"]["md5"]:
        pytest.skip("실데이터 md5 가 criteria.json 기록과 다름")
    rs = al.real_scorecard(crit)
    df = pc.load_csv(DATA_CSV)
    cols = pc.find_columns(df)
    win = pc.train_window(df)
    train = np.asarray(win["train_mask"], bool)
    sel = train | np.asarray(win["test_mask"], bool)
    assert int(sel.sum()) == rs["n"]
    exceed = {}
    for m in al.METRICS:
        b = np.asarray(pc.compute_metric(crit[m]["metric"], pc.points(df, cols[m]), train), float)[sel]
        limit = crit["alert_comparison"]["method_A"]["per_metric"][m]["limit"]
        exceed[m] = np.isfinite(b) & (b > limit)
    assert {m: int(exceed[m].sum()) for m in al.METRICS} == rs["a_per_metric"] == {"thickness": 25, "resistance": 33}
    union = exceed["thickness"] | exceed["resistance"]
    assert int(union.sum()) == rs["a_alarm"] == 41
    assert int((exceed["thickness"] & exceed["resistance"]).sum()) == 25 + 33 - 41       # 겹친 웨이퍼


# ---------------------------------------------------------------------------
# 화면 2: 이 웨이퍼의 에이전트 조사 기록 안내와 화면 3 이동 버튼(고정 기록만 복사한 임시 runs)
# ---------------------------------------------------------------------------
RUN_EVAL_B1 = "agent_eval_B1_20261209-144815"
RUN_EVAL_C1 = "agent_eval_C1_20261209-145021"
# 임시 runs 의 기록: S0116 = 121937·113355·eval_A1·시연, S0025 = eval_B1, S0119 = eval_C1
WAFER_RUN_COUNTS = {"S0116": 4, "S0025": 1, "S0119": 1}
WAFER_PRESELECT = {"S0116": RUN_EVAL_A1, "S0025": RUN_EVAL_B1, "S0119": RUN_EVAL_C1}


@pytest.fixture
def wafer_runs(fixed_runs):
    for rid in (RUN_EVAL_B1, RUN_EVAL_C1):
        shutil.copy(RUNS / f"{rid}{al.SUMMARY_SUFFIX}", fixed_runs)
    return fixed_runs


def test_runs_by_wafer(wafer_runs):
    by = al.runs_by_wafer(wafer_runs)
    assert {w: len(r) for w, r in by.items()} == WAFER_RUN_COUNTS
    assert {w: al.preferred_run(r) for w, r in by.items()} == WAFER_PRESELECT
    wafers = set(al.load_inputs()[0]["wafer_id"])
    assert set(by) <= wafers and not set(by) & {"S0016"}
    (wafer_runs / "agent_eval_B9_20000101-000000_summary.json").write_text('{"wafer_id": ', encoding="utf-8")
    assert {w: len(r) for w, r in al.runs_by_wafer(wafer_runs).items()} == WAFER_RUN_COUNTS   # 읽지 못한 파일은 건너뜀


def test_preferred_run_order():
    dev = {"run_id": "agent_A_1", "kind": al.RUN_KIND_DEV}
    demo = {"run_id": "agent_rewrite_demo_A_1", "kind": al.RUN_KIND_DEMO}
    ev2 = {"run_id": "agent_eval_B2_1", "kind": al.RUN_KIND_EVAL}
    ev1 = {"run_id": "agent_eval_B1_1", "kind": al.RUN_KIND_EVAL}
    assert al.preferred_run([dev, demo]) == "agent_A_1"
    assert al.preferred_run([dev, ev1, ev2, demo]) == "agent_eval_B1_1"
    assert al.preferred_run([dev, {"run_id": al.DEFAULT_RUN_ID, "kind": al.RUN_KIND_EVAL}]) == al.DEFAULT_RUN_ID


@pytest.mark.parametrize("wid", [*WAFER_RUN_COUNTS, "S0016"])
def test_page2_wafer_runs_notice_and_button(monkeypatch, wafer_runs, wid):
    at = _run(monkeypatch, wafer_runs, page=PAGE_DETAIL, wafer=wid)
    if wid not in WAFER_RUN_COUNTS:                      # 기록 없는 웨이퍼: 아무것도 표시하지 않음
        with pytest.raises(KeyError):
            at.get_by_key("wafer_runs")
        assert not any("에이전트 조사 기록이 있습니다" in m.value for m in at.markdown)
        return
    box = at.get_by_key("wafer_runs")
    assert [m.value for m in box.markdown] == [
        f"이 웨이퍼의 에이전트 조사 기록이 있습니다({WAFER_RUN_COUNTS[wid]}건). 화면 3에서 볼 수 있습니다."]
    assert [b.label for b in box.button] == [al.WAFER_RUNS_BUTTON]
    at.button(key="go_agent_runs").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["page"] == PAGE_AGENT
    assert at.selectbox(key="agent_run").value == WAFER_PRESELECT[wid]
    assert any(f"실행 ID {WAFER_PRESELECT[wid]}" in c.value for c in at.caption)
    assert any(f"웨이퍼 {wid}(가상 샘플)" in c.value for c in at.caption)


def test_demo_button_still_opens_detail(monkeypatch, wafer_runs):
    """화면 1 데모 버튼 동작은 그대로(화면 2로 가며 웨이퍼 선택)."""
    at = _run(monkeypatch, wafer_runs)
    at.button(key="demo_측정 오류 의심").click().run()
    assert at.session_state["page"] == PAGE_DETAIL and at.session_state["wafer"] == "S0016"
