"""화면 1 영역 C(에이전트 9회 채점 건수), 영역 A 문구, 앱 전체 '정확도'·'성능'·'정밀도' 검사.

runs/ 의 실제 평가 기록에 기대지 않는다. 채점 파일은 고정 기록(121937 요약)을 임시 폴더에 복사한 것으로
score_eval.score_manifest 를 돌려 만들고, 화면 3 검사에는 고정 기록(121937·113355·eval_A1 요약, 차단 사례)을 복사해 쓴다.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app_logic as al  # noqa: E402
import run_agent as ra  # noqa: E402
import score_eval as se  # noqa: E402

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
text_format = pytest.importorskip("google.protobuf.text_format")
APP = str(ROOT / "app.py")
RUNS = ROOT / "runs"
RUN_121937 = RUNS / "agent_A_20261209-121937_summary.json"
FIXED_FOR_PAGE3 = (RUN_121937, RUNS / "agent_A_20261209-113355_summary.json",
                   RUNS / "agent_eval_A1_20261209-144629_summary.json", RUNS / al.BLOCKED_CASE_NAME)
PAGES = ("화면 1: 판정 요약", "화면 2: 웨이퍼 상세", "화면 3: 에이전트 조사 기록")
BANNED = ("정확도", "성능", "정밀도")
TARGETS = {"A": ["S0116"], "B": ["S0025"], "C": ["S0119"]}     # 정답 파일 대신 메모리 값


def _scores(runs_dir: Path) -> dict:
    """고정 기록 121937 을 A 로 세 번(1차 통과 / 재작성 후 통과 / 루프 이전 기록), B 는 실행 오류 한 번."""
    base = json.loads(RUN_121937.read_text(encoding="utf-8"))
    variants = {"agent_eval_A1_20000101-000001": {"validation_outcome": ra.OUTCOME_FIRST,
                                                  "final_report": base["report_json"]},
                "agent_eval_A2_20000101-000002": {"validation_outcome": ra.OUTCOME_REWRITE.format(n=1),
                                                  "final_report": base["report_json"]},
                "agent_eval_A3_20000101-000003": {}}
    entries = []
    for i, (rid, extra) in enumerate(variants.items(), 1):
        (runs_dir / f"{rid}_summary.json").write_text(json.dumps({**base, **extra}, ensure_ascii=False),
                                                       encoding="utf-8")
        entries.append({"scenario": "A", "label": f"eval_A{i}", "wafer_id": "S0116",
                        "summary": f"{rid}_summary.json", "status": "완료"})
    entries.append({"scenario": "B", "label": "eval_B1", "wafer_id": "S0025", "summary": None,
                    "status": "시간 초과", "error": "시간 초과"})
    manifest = {"runs": entries, "frozen": {"reason": "9회 평가 전 동결", "frozen_at": "2026-12-09T14:34:05+09:00"},
                "hash_check_before": {"changed": []}, "hash_check_after": {"changed": []}}
    return se.score_manifest(manifest, runs_dir, TARGETS, "eval_test_manifest.json")


@pytest.fixture
def runs_dir(tmp_path):
    d = tmp_path / "runs"
    d.mkdir()
    for p in FIXED_FOR_PAGE3:
        shutil.copy(p, d / p.name)
    (d / al.EVAL_SCORES_NAME).write_text(json.dumps(_scores(d), ensure_ascii=False), encoding="utf-8")
    return d


# ---------------------------------------------------------------------------
# 영역 C 로직
# ---------------------------------------------------------------------------
def test_eval_scorecard_counts_from_score_eval_output(runs_dir):
    ev = al.eval_scorecard(al.load_eval_scores(runs_dir / al.EVAL_SCORES_NAME))
    items = ev["items"]
    assert list(items.columns) == ["항목", "A (S0116)", "B (S0025)", "C (S0119)"]
    assert list(items["항목"]) == [f"{i}. {name}" for i, (_, name) in enumerate(se.ITEMS, 1)]
    assert list(items["A (S0116)"]) == ["3/3", "3/3", "3/3", "3/3", "0/3"]       # 121937: 1~4 통과, 5 실패
    assert list(items["B (S0025)"]) == ["0/1"] * 5 and list(items["C (S0119)"]) == ["0/0"] * 5
    assert ev["outcome_totals"] == {"1차 통과": 1, "재작성 후 통과": 1, "최종 차단": 0,
                                    "기타(기록 없음)": 1, "기타(실행 오류)": 1}
    assert list(ev["outcomes"].columns)[:4] == ["시나리오", *al.EVAL_OUTCOME_COLUMNS]
    assert ev["n_runs"] == 4 and ev["hash_changed"] == [] and ev["frozen_at"] == "2026-12-09 14:34:05"
    assert [r for r, _ in ev["failed_runs"]] == ["agent_eval_A1_20000101-000001", "agent_eval_A2_20000101-000002",
                                                 "agent_eval_A3_20000101-000003", "eval_B1"]
    assert ev["failed_runs"][0][1] == "인용"


def test_load_eval_scores_missing_and_broken(tmp_path):
    assert al.load_eval_scores(tmp_path / al.EVAL_SCORES_NAME) is None
    (tmp_path / al.EVAL_SCORES_NAME).write_text('{"counts": ', encoding="utf-8")
    with pytest.raises(ValueError):
        al.load_eval_scores(tmp_path / al.EVAL_SCORES_NAME)


def test_eval_scorecard_shows_changed_frozen_files():
    ev = al.eval_scorecard({"hash_check": {"before_run": {"changed": []}, "after_run": {"changed": ["run_agent.py"]}}})
    assert ev["hash_changed"] == ["run_agent.py"] and ev["n_runs"] == 0
    assert set(ev["items"]["A (S0116)"]) == {"-"}


# ---------------------------------------------------------------------------
# 문구
# ---------------------------------------------------------------------------
def test_area_texts():
    assert al.EVAL_LABEL == "에이전트 9회 채점(건수)"
    assert al.EVAL_TEXT == ("가상 샘플로 설계한 시나리오 3가지를 3회씩 실행했습니다. 채점표는 실행 전에 고정했고, "
                            "결과는 건수로만 공개합니다.")
    assert al.EVAL_VALIDATOR_NOTE == "검증기는 보고서의 숫자와 판정만 대조하며, 인용이 적절한지는 보지 않습니다."
    assert al.APP_TITLE == "공간 균일도 이탈을 사람 검토로 넘기는 PVD 보조 모니터링 에이전트"
    assert al.APP_DESCRIPTION == ("웨이퍼 한 장 안 17점의 균일도를 코드가 판정하고, 검토가 필요한 웨이퍼는 에이전트가 근거를 "
                                  "조사해 보고서 초안을 씁니다. 마지막 판단은 사람이 합니다.")
    assert al.EVAL_MISSING == "평가 기록 없음"
    assert "검토 대상 구성의 변화를 보여 줍니다" in al.REAL_TEXT and "아니라" not in al.REAL_TEXT
    assert not hasattr(al, "PENDING_TEXT")


@pytest.mark.parametrize("name", ["app.py", "app_logic.py"])
def test_app_sources_have_no_banned_words(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert not [w for w in BANNED if w in text], name


# ---------------------------------------------------------------------------
# 화면 (AppTest)
# ---------------------------------------------------------------------------
def _run(monkeypatch, runs_dir, page):
    monkeypatch.setattr(al, "RUNS_DIR", runs_dir)
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["page"] = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _table(at, first_column):
    """영역 C 표(첫 열 이름 '항목' 또는 '시나리오', 시나리오 열 'A (S0116)' 포함). 없으면 None."""
    for df in at.dataframe:
        v = df.value
        if len(v.columns) and v.columns[0] == first_column and (
                "A (S0116)" in v.columns or first_column == "시나리오"):
            return v
    return None


def _rendered_text(at) -> str:
    """화면에 그려진 모든 요소의 글자(요소 proto 의 문자열 필드)와 표의 열 이름·칸."""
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
        parts.append(" ".join(map(str, v.columns)) + "\n" + v.astype(str).to_string())
    return "\n".join(parts)


def test_area_c_on_page_1(monkeypatch, runs_dir):
    at = _run(monkeypatch, runs_dir, PAGES[0])
    assert "영역 C · 에이전트 9회 채점(건수)" in [h.value for h in at.subheader]
    assert any(al.EVAL_TEXT in m.value for m in at.markdown)
    items = _table(at, "항목")
    outcomes = _table(at, "시나리오")
    assert list(items["A (S0116)"]) == ["3/3", "3/3", "3/3", "3/3", "0/3"]
    assert list(outcomes["1차 통과"]) == [1, 0, 0] and list(outcomes["최종 차단"]) == [0, 0, 0]
    assert {m.label: m.value for m in at.metric if m.label in al.EVAL_OUTCOME_COLUMNS} == {
        "1차 통과": "1건", "재작성 후 통과": "1건", "최종 차단": "0건"}
    assert {m.label: m.value for m in at.metric}["실행"] == "4회"          # 영역 C 핵심 숫자(manifest 4회)
    (col,) = [c for c in at.columns if "**검증기 결과(건수)**" in [m.value for m in c.markdown]]
    assert [m.value for m in col.markdown][0] == "**검증기 결과(건수)**"
    assert col.caption[0].value == al.EVAL_VALIDATOR_NOTE                # '검증기 결과(건수)' 바로 아래 안내
    assert [t.value for t in at.title] == [al.APP_TITLE]                  # 화면 1 맨 위 제목('판정 요약' 앞)
    assert [h.value for h in at.header][:2] == ["판정 요약", "결과 요약"]


def test_area_c_without_scores_file(monkeypatch, tmp_path):
    at = _run(monkeypatch, tmp_path, PAGES[0])
    assert "영역 C · 에이전트 9회 채점(건수)" in [h.value for h in at.subheader]
    assert al.EVAL_MISSING in [i.value for i in at.info]
    assert _table(at, "항목") is None and _table(at, "시나리오") is None
    assert not any(al.EVAL_TEXT in m.value for m in at.markdown)


@pytest.mark.parametrize("page", PAGES)
def test_rendered_pages_have_no_banned_words(monkeypatch, runs_dir, page):
    at = _run(monkeypatch, runs_dir, page)
    text = _rendered_text(at)
    assert "가상 샘플" in text                                   # 검사기가 글자를 실제로 읽는지
    if page == PAGES[0]:
        assert "에이전트 9회 채점(건수)" in text and "3/3" in text
    assert not [w for w in BANNED if w in text]
