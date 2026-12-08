"""PVD 균일도 모니터링 스켈레톤 앱 (LLM 미연결).

실행: streamlit run app.py
- 판정은 pvd_core.judge_with_rule_check(→ judge_wafer)만 호출한다. 앱 안에서 판정 로직을 다시 구현하지 않는다.
- 입력은 samples/sample_wafers_SYNTHETIC.csv 와 outputs/criteria.json. data/ 는 읽지 않는다.
- 정답 파일은 데모 선택 버튼, 성적표 영역 B 채점, 화면 2의 '채점용 정답' 펼침에서만 읽는다.
"""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import app_logic as al
import pvd_core as pc

PAGE_SUMMARY = "화면 1: 판정 요약"
PAGE_DETAIL = "화면 2: 웨이퍼 상세"
BAR_COLOR = "#257de0"      # 단일 계열 막대
RULE_COLOR = "#666666"     # 기준선(보조 텍스트 색)
BADGE_COLOR = {"anomaly": "red", "hold_borderline": "orange", "hold_measurement": "orange",
               "hold_missing": "orange", "normal": "green", pc.RULE_MISMATCH: "red"}


# ---------------------------------------------------------------------------
# 데이터 (판정 결과는 입력 파일이 바뀌면 다시 계산)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_all(sample_path: str, criteria_path: str, truth_path: str, mtimes: tuple):
    wafers, crit = al.load_inputs(sample_path, criteria_path)
    results, check = al.judge_all(wafers, crit)
    truth = al.load_truth(truth_path)
    return wafers, crit, results, check, truth


def get_data():
    paths = [str(al.SAMPLE_PATH), str(al.CRITERIA_PATH), str(al.TRUTH_PATH)]
    mtimes = tuple(Path(p).stat().st_mtime for p in paths)
    return load_all(*paths, mtimes)


def go_detail(wafer_id):
    st.session_state["page"] = PAGE_DETAIL
    st.session_state["wafer"] = wafer_id


def badge(decision: str):
    st.badge(al.DECISION_KO.get(decision, decision), color=BADGE_COLOR.get(decision, "gray"))


def review_badge(decision: str):
    if pc.needs_human_review(decision):
        st.badge("사람 검토 대상", color="violet")
    else:
        st.badge("검토 대상 아님", color="gray")


# ---------------------------------------------------------------------------
# 화면 1
# ---------------------------------------------------------------------------
def page_summary(wafers, crit, results, check, truth):
    st.header("판정 요약")
    table = al.summary_table(wafers, results)

    st.subheader("데모 웨이퍼 바로 보기")
    targets = al.demo_targets(truth)
    cols = st.columns(len(targets))
    for col, (label, wid) in zip(cols, targets.items()):
        col.button(f"{label} ({wid})", key=f"demo_{label}", on_click=go_detail, args=(wid,),
                   disabled=wid is None, width="stretch")
    st.caption("버튼은 가상 샘플 정답 파일에서 해당 케이스의 첫 웨이퍼를 고르기만 합니다. 판정은 화면 2에서 judge_wafer 결과로 표시합니다.")

    st.subheader(f"웨이퍼별 판정 ({len(table)}장, 가상 샘플)")
    present = [d for d in (*pc.DECISIONS, pc.RULE_MISMATCH) if d in set(table["웨이퍼 판정"])]
    f1, f2, f3 = st.columns([3, 1, 1])
    decisions = f1.multiselect("웨이퍼 판정", present, default=[], key="flt_decision",
                               format_func=lambda d: f"{d} ({al.DECISION_KO.get(d, d)})",
                               placeholder="전체")
    warn_only = f2.checkbox("장비 경고만", key="flt_warn")
    review_only = f3.checkbox("사람 검토 대상만", key="flt_review")
    shown = al.filter_table(table, decisions, warn_only, review_only)
    st.caption(f"표시 {len(shown)} / {len(table)}장")
    st.dataframe(shown, hide_index=True, width="stretch", key="summary_table",
                 column_config={"장비 경고": st.column_config.CheckboxColumn("장비 경고"),
                                "사람 검토 대상": st.column_config.CheckboxColumn("사람 검토 대상")})

    st.divider()
    st.header("성적표")
    scorecard_real(crit)
    st.divider()
    scorecard_sample(wafers, results, truth, check)
    st.divider()
    st.subheader("영역 C")
    st.info(al.PENDING_TEXT)


def scorecard_real(crit):
    rs = al.real_scorecard(crit)
    st.subheader("영역 A · " + al.REAL_LABEL)
    st.write(al.REAL_TEXT)

    c1, c2, c3 = st.columns(3)
    c1.metric("일반 3σ 경보", f"{rs['a_alarm']:,}장")
    c2.metric("우리 규칙: 사람에게 감", f"{rs['to_human']:,}장")
    c3.metric("사람 검토 비율", f"{rs['review_ratio']:.2%}")
    st.caption(f"사람 검토 비율 = 사람 검토 대상(anomaly + hold_*) {rs['review_count']:,}장 ÷ 전체 {rs['n']:,}장. "
               f"일반 3σ 경보 = 두께({rs['a_per_metric']['thickness']}장) 또는 면저항"
               f"({rs['a_per_metric']['resistance']}장) 지표 B가 학습 구간 평균 + 3×표준편차를 넘은 웨이퍼. "
               f"{rs['triage_note']}.")

    left, right = st.columns(2)
    with left:
        st.markdown("**웨이퍼 판정 분포 (우리 규칙)**")
        counts = rs["decision_counts"]
        st.dataframe(pd.DataFrame({"판정": list(counts), "설명": [al.DECISION_KO[d] for d in counts],
                                   "웨이퍼 수": list(counts.values())}),
                     hide_index=True, width="stretch")
    with right:
        st.markdown("**일반 3σ 경보 × 우리 규칙**")
        st.dataframe(rs["crosstab"], width="stretch")

    st.markdown("**왜 바뀌었나**")
    st.dataframe(rs["why"], hide_index=True, width="stretch")
    st.caption(al.REAL_FOOTNOTE)


def scorecard_sample(wafers, results, truth, check):
    st.subheader("영역 B · " + al.SAMPLE_LABEL)
    st.write(al.SAMPLE_TEXT)
    ss = al.sample_scorecard(wafers, results, truth, check)
    if ss is None:
        st.error(al.SCORING_STOPPED)
        return
    c1, c2 = st.columns(2)
    c1.metric("보류 대상이 보류된 비율", f"{ss['held']}/{ss['n_hold_targets']}장 = {ss['held_ratio']:.0%}")
    c2.metric("보류 대상을 anomaly로 판정", f"{ss['hold_as_anomaly']}장")
    st.caption("보류 대상 = borderline, missing_fail, measurement_suspect 케이스. 보류 = hold_borderline, "
               "hold_measurement, hold_missing 중 하나.")
    st.dataframe(ss["per_case"], hide_index=True, width="stretch",
                 column_config={"일치율": st.column_config.NumberColumn("일치율", format="percent")})


# ---------------------------------------------------------------------------
# 화면 2
# ---------------------------------------------------------------------------
def z_chart(zt: pd.DataFrame, metric_ko: str, domain):
    d = zt[zt["지표"] == metric_ko]
    base = alt.Chart(d).encode(
        x=alt.X("위치:O", title="측정 위치", axis=alt.Axis(labelAngle=0)),
    )
    bars = base.mark_bar(color=BAR_COLOR, size=14, cornerRadiusEnd=4).encode(
        y=alt.Y("z:Q", title="z (위치별 학습 구간 기준)", scale=alt.Scale(domain=domain)),
        tooltip=[alt.Tooltip("위치:O"), alt.Tooltip("z:Q", format=".2f"), alt.Tooltip("결측:N")],
    )
    rules = pd.DataFrame({"y": [0.0, pc.JUDGE_Z_OUTLIER, -pc.JUDGE_Z_OUTLIER],
                          "기준": ["0", f"|z| = {pc.JUDGE_Z_OUTLIER:g}", f"|z| = {pc.JUDGE_Z_OUTLIER:g}"]})
    zero = alt.Chart(rules.iloc[:1]).mark_rule(color=RULE_COLOR, strokeWidth=1).encode(y="y:Q")
    outlier = alt.Chart(rules.iloc[1:]).mark_rule(color=RULE_COLOR, strokeWidth=1, strokeDash=[4, 4]).encode(
        y="y:Q", tooltip=[alt.Tooltip("기준:N")])
    return (zero + outlier + bars).properties(title=metric_ko, height=260)


def page_detail(wafers, crit, results, check, truth):
    st.header("웨이퍼 상세")
    ids = list(wafers["wafer_id"])
    if st.session_state.get("wafer") not in ids:
        st.session_state["wafer"] = ids[0]
    wid = st.selectbox("웨이퍼", ids, key="wafer")
    i = ids.index(wid)
    row = wafers.iloc[i]
    res = results[i]
    values = al.wafer_values(row)
    decision = res["wafer_decision"]

    st.markdown(f"**{wid}** · {row['equipment']} · {row['runstart']}")
    b1, b2, b3 = st.columns([1, 1, 4])
    with b1:
        badge(decision)
    with b2:
        review_badge(decision)
    with b3:
        if res["equipment_warning"]:
            st.badge("장비 경고 대상", color="orange")

    m1, m2, m3 = st.columns(3)
    m1.metric("웨이퍼 판정", decision)
    m2.metric("두께 판정", res["thickness"]["decision"])
    m3.metric("면저항 판정", res["resistance"]["decision"])

    left, right = st.columns(2)
    with left:
        st.markdown("**판정 사유**")
        for m in al.METRICS:
            st.markdown(f"- {al.METRIC_KO[m]}: {al.metric_reason(m, res[m], crit)}")
        st.markdown("**사람 확인 지점**")
        if res["human_checkpoints"]:
            for c in res["human_checkpoints"]:
                st.markdown(f"- {c}")
        else:
            st.markdown("- 없음")
    with right:
        hi = al.human_input(res, values, crit, row["equipment"])
        st.markdown(f"**사람이 확인할 입력값: {hi['title']}**")
        for item in hi["items"] or ["없음"]:
            st.markdown(f"- {item}")

    st.markdown("**지표 B와 확정 기준, 보류 구간**")
    st.dataframe(al.threshold_rows(res, crit), hide_index=True, width="stretch",
                 column_config={k: st.column_config.NumberColumn(k, format="%.3f")
                                for k in ("B", "확정 기준(로그 3σ UCL)", "보류 하한", "보류 상한")})

    st.markdown("**17점 위치별 z값**")
    zt = al.z_table(values, crit)
    zvals = zt["z"].dropna()
    lo = min(-pc.JUDGE_Z_OUTLIER - 1, float(zvals.min()) - 0.5) if len(zvals) else -pc.JUDGE_Z_OUTLIER - 1
    hi_ = max(pc.JUDGE_Z_OUTLIER + 1, float(zvals.max()) + 0.5) if len(zvals) else pc.JUDGE_Z_OUTLIER + 1
    c1, c2 = st.columns(2)
    for col, m in zip((c1, c2), al.METRICS):
        with col:
            st.altair_chart(z_chart(zt, al.METRIC_KO[m], [lo, hi_]), width="stretch")
            missing = zt[(zt["지표"] == al.METRIC_KO[m]) & zt["결측"]]["위치"].tolist()
            if missing:
                st.caption(f"결측 위치(막대 없음): {', '.join(map(str, missing))}")
    st.caption(f"실선 = z 0, 점선 = |z| {pc.JUDGE_Z_OUTLIER:g} (측정 오류 의심 기준). z는 위치별 학습 구간 평균·표준편차로 "
               "표준화한 값이며, 단위나 절대값을 뜻하지 않습니다.")
    if not check["match"]:
        st.caption("규칙 불일치 상태이므로 z값은 참고로만 표시하며 판정에 쓰지 않았습니다.")

    st.markdown("**보고서 초안**")
    st.text_area("보고서 초안", value="", height=120, disabled=True, label_visibility="collapsed",
                 key=f"report_{wid}")
    st.caption("12/11 에이전트 연결 예정")

    with st.expander("채점용 정답(가상 데이터)"):
        t = truth[truth["wafer_id"] == wid]
        if t.empty:
            st.write("정답 행 없음")
        else:
            st.markdown(f"case_type: **{t.iloc[0]['case_type']}**")
            st.dataframe(t, hide_index=True, width="stretch")
            st.caption("판정 함수는 이 정답을 읽지 않습니다.")


# ---------------------------------------------------------------------------
# 본문
# ---------------------------------------------------------------------------
st.set_page_config(page_title="PVD 균일도 모니터링", layout="wide")
wafers, crit, results, check, truth = get_data()

st.info("가상 샘플 데이터(실데이터 분포 반영)로 시연합니다")
if check["match"]:
    st.success(f"규칙 일치 (지문: {check['current']})")
else:
    st.error(pc.RULE_MISMATCH_MESSAGE)
    st.caption(f"기준 파일 지문: {check['stored']} / 현재 코드 지문: {check['current']}")

if "page" not in st.session_state:
    st.session_state["page"] = PAGE_SUMMARY
page = st.sidebar.radio("화면", [PAGE_SUMMARY, PAGE_DETAIL], key="page")
st.sidebar.caption("판정: pvd_core.judge_wafer (통계 기준). LLM 미연결.")
st.sidebar.caption("실데이터 출처: Zenodo DOI 10.5281/zenodo.23442538, CC BY 4.0. "
                   "Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482")

if page == PAGE_SUMMARY:
    page_summary(wafers, crit, results, check, truth)
else:
    page_detail(wafers, crit, results, check, truth)
