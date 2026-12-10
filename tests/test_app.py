"""앱(app.py, app_logic.py) 검증. samples/, outputs/ 는 읽기만 하고, 규칙 불일치 사본은 pytest 임시 폴더에 만든다."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app_logic as al  # noqa: E402
import pvd_core as pc  # noqa: E402

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(ROOT / "app.py")
DEMO_CASES = [case for _, case in al.DEMO_BUTTONS]


@pytest.fixture(scope="module")
def inputs():
    wafers, crit = al.load_inputs()
    truth = al.load_truth()
    return wafers, crit, truth


def _direct_judge(wafers, crit, wid):
    """앱을 거치지 않고 pvd_core.judge_wafer 를 바로 호출한 결과."""
    row = wafers[wafers["wafer_id"] == wid].iloc[0]
    t = row[al.COLS["thickness"]].to_numpy(float)
    r = row[al.COLS["resistance"]].to_numpy(float)
    return pc.judge_wafer(t, r, crit, row["equipment"])


def _metric_values(at) -> dict:
    return {m.label: m.value for m in at.metric}


DECISION_KEYS = {"웨이퍼 판정": "decision_wafer", "두께 판정": "decision_thickness", "면저항 판정": "decision_resistance"}


def _plain(s) -> str:
    """마크다운 이스케이프(\\( 등)를 뺀 글자. 앱은 에이전트·코드 문자열을 이스케이프해서 그린다."""
    return re.sub(r"\\(.)", r"\1", str(s))


def _decision_codes(at) -> dict:
    """화면 2 판정 칸: 라벨 → 코드명. 칸마다 라벨(작게), 한국어 이름(크게, 마크다운 제목), 코드명(작게)이
    이 순서로 있는지도 본다. 웨이퍼 판정 칸의 라벨 줄에는 웨이퍼 ID 등이 이어진다."""
    out = {}
    for label, key in DECISION_KEYS.items():
        block = at.get_by_key(key)
        captions = [c.value for c in block.caption]
        big = _plain(block.markdown[0].value)
        code = captions[1]
        assert captions[0].startswith(label), captions
        assert big.startswith("#") and al.decision_ko(code) in big, big
        out[label] = code
    return out


def _run_app(**state):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _mismatch_criteria(tmp_path, crit):
    bad = copy.deepcopy(crit)
    bad["rule_fingerprint"]["value"] = "000000000000"
    path = tmp_path / "criteria_mismatch.json"
    path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    return bad, path


# ---------------------------------------------------------------------------
# 대표 웨이퍼 4장: 앱 표시 판정 == judge_wafer
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("label", [label for label, _ in al.DEMO_BUTTONS])
def test_demo_wafer_display_matches_judge_wafer(inputs, label):
    wafers, crit, truth = inputs
    wid = al.demo_targets(truth)[label]
    assert wid is not None
    expected = _direct_judge(wafers, crit, wid)

    # 화면 1 데모 버튼 → 화면 2
    at = _run_app()
    at.button(key=f"demo_{label}").click().run()
    assert not at.exception
    assert at.session_state["page"] == "화면 2: 웨이퍼 상세"
    assert at.session_state["wafer"] == wid
    shown = _decision_codes(at)
    assert shown["웨이퍼 판정"] == expected["wafer_decision"]
    assert shown["두께 판정"] == expected["thickness"]["decision"]
    assert shown["면저항 판정"] == expected["resistance"]["decision"]
    for c in expected["human_checkpoints"]:
        assert any(c in md.value for md in at.markdown)

    # 화면 1 요약 표의 같은 행
    row = al.summary_table(wafers, al.judge_all(wafers, crit)[0]).set_index("wafer_id").loc[wid]
    assert row["웨이퍼 판정"] == expected["wafer_decision"]
    assert row["두께 판정"] == expected["thickness"]["decision"]
    assert row["면저항 판정"] == expected["resistance"]["decision"]
    assert bool(row["장비 경고"]) == expected["equipment_warning"]
    assert bool(row["사람 검토 대상"]) == pc.needs_human_review(expected["wafer_decision"])


def test_detail_page_shows_korean_name_with_code(inputs):
    """화면 2: 맨 위 판정은 색 배지 하나(한국어 이름 · 사람 확인 지점, 코드명은 작게), 두께·면저항은 한국어 이름 카드,
    사유·입력값은 카드 두 개, 기준값 표는 펼쳐 보기 안(판정 칸은 한국어 이름과 코드)."""
    wafers, crit, truth = inputs
    wid = al.demo_targets(truth)["측정 오류 의심"]
    at = _run_app(page="화면 2: 웨이퍼 상세", wafer=wid)
    assert _decision_codes(at)["웨이퍼 판정"] == "hold_measurement"
    top = at.get_by_key("decision_wafer")
    assert _plain(top.markdown[0].value) == "### :orange-background[측정 오류 의심 보류 · H4]"
    assert top.caption[0].value.startswith(f"웨이퍼 판정 · **{wid}** · ")
    badges = " ".join(m.value for m in at.get_by_key("detail_badges").markdown)
    assert "사람 검토 대상" in badges
    reason = " ".join(m.value for m in at.get_by_key("card_reason").markdown)
    assert "**판정 사유**" in reason and "**사람 확인 지점**" in reason and "H4 측정 오류/장비 문제 판단" in reason
    assert "**사람이 확인할 입력값: 튄 점의 위치와 |z|, 그 점을 뺀 B**" in [
        m.value for m in at.get_by_key("card_input").markdown]
    (exp_label,) = [e.label for e in at.expander if "보류 구간" in e.label]
    assert exp_label == "지표 B와 확정 기준, 보류 구간"
    (table,) = [df.value for df in at.dataframe if "판정 코드" in df.value.columns]   # 표는 key 로 못 찾아 열로 찾음
    exp = _direct_judge(wafers, crit, wid)
    assert list(table["판정 코드"]) == [exp[m]["decision"] for m in al.METRICS]
    assert list(table["판정"]) == [al.DECISION_KO[exp[m]["decision"]] for m in al.METRICS]


def test_metric_reason_spacing(inputs):
    """판정 사유 문장: 숫자 뒤 띄어 쓴 조사('1.234 가', '4 이고')와 한글 뒤 띄어 쓴 괄호가 없다."""
    wafers, crit, _ = inputs
    results, _ = al.judge_all(wafers, crit)
    seen = set()
    for r in results:
        for m in al.METRICS:
            text = al.metric_reason(m, r[m], crit)
            seen.add(r[m]["decision"])
            assert not re.search(r"\d (?:가|이|이고|은|는)[ ,]", text), text
            assert not re.search(r"[가-힣] \(", text), text
    assert {"normal", "anomaly", "hold_borderline", "hold_measurement", "hold_missing"} <= seen


# ---------------------------------------------------------------------------
# 화면에 보이는 판정 규칙 숫자 == pvd_core 상수
# ---------------------------------------------------------------------------
# (화면 문구에서 숫자를 꺼내는 정규식, 같아야 하는 pvd_core 상수)
RULE_NUMBERS = [
    ("결측 보류 점 수", r"기준: (\d+)점 이상이면 보류", pc.JUDGE_MISSING_HOLD),
    ("측정 오류 의심 |z|(판정 사유)", r"≥ (\d+(?:\.\d+)?)이고", pc.JUDGE_Z_OUTLIER),
    ("측정 오류 의심 |z|(그래프 설명)", r"점선 = \|z\| (\d+(?:\.\d+)?) ", pc.JUDGE_Z_OUTLIER),
    ("측정점 수", r"(\d+)점 위치별", pc.N_POINTS),
    ("장비 점검 분위수", r"\bP(\d+)\b", pc.EQF_WARN_QUANTILE * 100),
    ("일반 3σ(방식 A)", r"일반 (\d+)σ", pc.ALERT_SIGMA_K),
    ("일반 3σ 설명(방식 A)", r"평균 \+ (\d+)×표준편차", pc.ALERT_SIGMA_K),
    ("확정 기준(로그 3σ)", r"로그 (\d+)σ", pc.SIGMA_K),
]


def _screen_texts(at) -> list[str]:
    out = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "text", "header", "subheader"):
        out += [str(e.value) for e in getattr(at, kind)]
    out += [f"{m.label} {m.value}" for m in at.metric]
    for df in at.dataframe:                                   # 표 머리글·행 이름(예: '확정 기준(로그 3σ UCL)')
        out += [str(c) for c in df.value.columns] + [str(i) for i in df.value.index]
    return out


def test_rule_numbers_on_screen_match_pvd_core(inputs):
    """화면 1과 화면 2(결측·측정 오류 의심·기준 초과 데모 웨이퍼)에 보이는 판정 규칙 숫자가 pvd_core 상수와 같다."""
    _, _, truth = inputs
    targets = al.demo_targets(truth)
    texts = _screen_texts(_run_app())
    for label in ("결측", "측정 오류 의심", "기준 초과"):
        texts += _screen_texts(_run_app(page="화면 2: 웨이퍼 상세", wafer=targets[label]))
    for name, pattern, const in RULE_NUMBERS:
        found = [float(m.group(1)) for t in texts for m in re.finditer(pattern, t)]
        assert found, f"{name}: 화면에서 찾지 못함 ({pattern})"
        assert all(v == pytest.approx(const) for v in found), (name, found, const)


def test_missing_reason_reads_constant(inputs, monkeypatch):
    """결측 보류 사유의 기준 숫자는 코드에 직접 쓰지 않고 pvd_core.JUDGE_MISSING_HOLD 를 읽는다."""
    wafers, crit, truth = inputs
    wid = al.demo_targets(truth)["결측"]
    r = _direct_judge(wafers, crit, wid)
    m = next(m for m in al.METRICS if r[m]["decision"] == "hold_missing")
    assert al.metric_reason(m, r[m], crit) == f"결측 {r[m]['n_missing']}점(기준: {pc.JUDGE_MISSING_HOLD}점 이상이면 보류)"
    monkeypatch.setattr(pc, "JUDGE_MISSING_HOLD", 99)
    assert "기준: 99점 이상이면 보류" in al.metric_reason(m, r[m], crit)


def test_no_outdated_plan_wording():
    """지난 날짜의 '예정' 문구가 앱 화면 문구에 남아 있지 않다. 화면 2에는 보고서 초안 칸과 그 안내가 없다.
    '보고서 초안'은 화면 1 맨 위 설명(APP_DESCRIPTION, 에이전트가 하는 일 소개)에 한 번만 쓴다."""
    assert al.APP_DESCRIPTION.count("보고서 초안") == 1
    for name in ("app.py", "app_logic.py"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "예정" not in text, name
        assert text.count("보고서 초안") == (1 if name == "app_logic.py" else 0), name   # APP_DESCRIPTION 의 한 번뿐
    assert not hasattr(al, "REPORT_DRAFT_NOTE")
    at = _run_app(page="화면 2: 웨이퍼 상세")
    assert not at.text_area
    assert not any("보고서 초안" in e.value for e in (*at.markdown, *at.caption))


def test_demo_targets_cover_each_case(inputs):
    wafers, crit, truth = inputs
    results, _ = al.judge_all(wafers, crit)
    table = al.summary_table(wafers, results).set_index("wafer_id")
    expected = {"기준 초과": "anomaly", "경계": "hold_borderline", "결측": "hold_missing",
                "측정 오류 의심": "hold_measurement"}
    for label, wid in al.demo_targets(truth).items():
        assert table.loc[wid, "웨이퍼 판정"] == expected[label]


def test_summary_table_in_app_matches_judge_wafer(inputs):
    wafers, crit, _ = inputs
    at = _run_app()
    df = at.dataframe[0].value
    assert len(df) == len(wafers) == 200
    for _, row in df.iterrows():
        exp = _direct_judge(wafers, crit, row["wafer_id"])
        assert row["웨이퍼 판정"] == exp["wafer_decision"]
        assert bool(row["사람 검토 대상"]) == pc.needs_human_review(exp["wafer_decision"])
    assert any(s.value.startswith("규칙 일치(지문: ") for s in at.success)
    assert not any(pc.RULE_MISMATCH_MESSAGE == e.value for e in at.error)


# ---------------------------------------------------------------------------
# 실데이터 집계와 규칙 지문
# ---------------------------------------------------------------------------
def test_triage_review_count_equals_needs_human_review_recount(inputs):
    _, crit, _ = inputs
    counts = crit["real_data_judgement"]["wafer_decision"]["counts"]
    recount = sum(v for d, v in counts.items() if pc.needs_human_review(d))
    assert crit["triage"]["review_count"] == recount
    assert crit["alert_comparison"]["method_B"]["to_human_count"] == recount
    assert crit["triage"]["n"] == sum(counts.values())


def test_criteria_rule_fingerprint_matches_code(inputs):
    _, crit, _ = inputs
    assert crit["rule_fingerprint"]["value"] == pc.rule_fingerprint()["value"]
    assert pc.rule_check(crit)["match"] is True


def test_real_scorecard_crosstab_adds_up(inputs):
    _, crit, _ = inputs
    rs = al.real_scorecard(crit)
    ct = rs["crosstab"].to_numpy()
    assert ct.sum() == rs["n"]
    assert ct[0].sum() == rs["a_alarm"]
    assert ct[:, 0].sum() == rs["to_human"]
    real_texts = al.REAL_TEXT + al.REAL_FOOTNOTE + "".join(al.WHY_TEXT.values())
    assert not [w for w in ("정확도", "성능", "정밀도") if w in real_texts]


# ---------------------------------------------------------------------------
# 규칙 지문 불일치: 전부 보류, 정상·이상 표시 없음, 채점 중단
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["changed", "missing"])
def test_rule_mismatch_holds_every_wafer(inputs, mode):
    wafers, crit, truth = inputs
    bad = copy.deepcopy(crit)
    if mode == "changed":
        bad["rule_fingerprint"]["value"] = "000000000000"
    else:
        del bad["rule_fingerprint"]
    results, check = al.judge_all(wafers, bad)
    assert check["match"] is False
    table = al.summary_table(wafers, results)
    for col in ("웨이퍼 판정", "두께 판정", "면저항 판정"):
        assert set(table[col]) == {pc.RULE_MISMATCH}
    assert table["사람 검토 대상"].all()
    assert not table["장비 경고"].any()
    assert al.sample_scorecard(wafers, results, truth, check) is None
    for r in results:
        assert r["thickness"]["B"] is None and r["resistance"]["B"] is None


def test_rule_mismatch_in_app(inputs, tmp_path, monkeypatch):
    wafers, crit, _ = inputs
    _, path = _mismatch_criteria(tmp_path, crit)
    monkeypatch.setattr(al, "CRITERIA_PATH", path)
    at = _run_app()
    assert any(e.value == pc.RULE_MISMATCH_MESSAGE for e in at.error)
    assert any(e.value == al.SCORING_STOPPED for e in at.error)
    assert not at.success
    df = at.dataframe[0].value
    assert set(df["웨이퍼 판정"]) == {pc.RULE_MISMATCH}
    assert df["사람 검토 대상"].all()
    assert not ({"anomaly", "normal"} & (set(df["두께 판정"]) | set(df["면저항 판정"])))

    at.session_state["page"] = "화면 2: 웨이퍼 상세"
    at.session_state["wafer"] = wafers["wafer_id"].iloc[0]
    at.run()
    assert not at.exception
    shown = _decision_codes(at)
    assert shown["웨이퍼 판정"] == pc.RULE_MISMATCH
    assert shown["두께 판정"] == pc.RULE_MISMATCH


def test_app_inputs_are_samples_and_criteria_only():
    for p in (al.SAMPLE_PATH, al.TRUTH_PATH):
        assert p.parent == ROOT / "samples" and "SYNTHETIC" in p.name
    assert al.CRITERIA_PATH == ROOT / "outputs" / "criteria.json"
    text = (ROOT / "app.py").read_text(encoding="utf-8") + (ROOT / "app_logic.py").read_text(encoding="utf-8")
    assert '"data"' not in text and "apc_spc" not in text and "load_csv" not in text


# ---------------------------------------------------------------------------
# 영역 B 문구: '규칙 로직 단위 테스트', 비율 대신 건수, '정확도'·'성능'·'정밀도' 없음
# ---------------------------------------------------------------------------
def test_area_b_wording(inputs):
    wafers, crit, truth = inputs
    results, check = al.judge_all(wafers, crit)
    ss = al.sample_scorecard(wafers, results, truth, check)
    assert "규칙 로직 단위 테스트" in al.SAMPLE_LABEL
    assert all(re.fullmatch(r"\d+/\d+건 일치", t) for t in ss["per_case"]["결과"])
    assert re.fullmatch(r"\d+/\d+건 일치", ss["held_text"])
    texts = [al.SAMPLE_LABEL, al.SAMPLE_TEXT, al.SCORING_STOPPED, ss["held_text"],
             *map(str, ss["per_case"].columns), *ss["per_case"].astype(str).to_numpy().ravel()]
    for t in texts:
        assert "정확도" not in t and "성능" not in t and "정밀도" not in t and "%" not in t, t

    at = _run_app()
    assert any("규칙 로직 단위 테스트" in h.value for h in at.subheader)
    shown = _metric_values(at)
    assert shown["보류 대상 → 보류 판정"] == ss["held_text"]
