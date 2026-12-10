"""PVD 균일도 모니터링 데모 앱. 앱은 LLM을 직접 부르지 않는다.

실행: streamlit run app.py
- 판정은 pvd_core.judge_with_rule_check(→ judge_wafer)만 호출한다. 앱 안에서 판정 로직을 다시 구현하지 않는다.
- 입력은 samples/sample_wafers_SYNTHETIC.csv 와 outputs/criteria.json. data/ 는 읽지 않는다.
- 정답 파일은 데모 선택 버튼, 성적표 영역 B 채점, 화면 2의 '채점용 정답' 펼침에서만 읽는다.
- 화면 3은 runs/ 의 에이전트 실행 기록을 다시 보여 줄 뿐 에이전트를 실행하지 않는다.
  '검증기 직접 해 보기'만 기록의 도구 결과로 validate_report 를 지금 실행한다.
- 사이드바 맨 아래 '규칙 지문 불일치 시연' 버튼: 켜면 criteria 메모리 사본(al.rule_demo_criteria)의 지문만 바꿔
  al.judge_all 로 다시 판정하고, 기존 판정 중단 화면을 그대로 보인다. '원래대로'로 끈다. 세션 상태라 기본은
  꺼짐이고 새로고침하면 꺼진다. 파일에는 쓰지 않는다.
- 배치: 각 화면 맨 위에 결론(카드·큰 숫자), 세부는 아래나 펼쳐 보기 안. 카드는 st.columns 라 좁은 화면에서는
  세로로 쌓인다. 화면 2·3 카드 값은 metric 대신 줄바꿈되는 글로 써서 잘리지 않게 했다. 화면 1 핵심 숫자는
  metric(한 줄)이라 반반 칸에 두고, 버튼·체크박스·작은 metric 줄은 가로 컨테이너(넘치면 다음 줄)에 둔다.
"""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import app_logic as al
import pvd_core as pc

PAGE_SUMMARY = "화면 1: 판정 요약"
PAGE_DETAIL = "화면 2: 웨이퍼 상세"
PAGE_AGENT = "화면 3: 에이전트 조사 기록"
BAR_COLOR = "#257de0"      # 단일 계열 막대
RULE_COLOR = "#666666"     # 기준선(보조 텍스트 색)
BADGE_COLOR = {"anomaly": "red", "hold_borderline": "orange", "hold_measurement": "orange",
               "hold_missing": "orange", "normal": "green", pc.RULE_MISMATCH: "red"}
# 화면 3 배지 색(통일): 기록 재생=파랑, 지금 실행=주황, 시연(주입)·의도적 시연=보라, 통과=초록, 차단=빨강
COLOR_REPLAY, COLOR_LIVE, COLOR_DEMO, COLOR_PASS, COLOR_BLOCK = "blue", "orange", "violet", "green", "red"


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


def go_agent(run_id):
    """화면 2 → 화면 3. go_detail 과 같은 방식(버튼 on_click 에서 화면과 선택 값을 세션 상태에 넣음)."""
    st.session_state["page"] = PAGE_AGENT
    st.session_state["agent_run"] = run_id


RULE_DEMO_KEY = "rule_demo"     # 규칙 지문 불일치 시연 켜짐 여부(세션 상태. 새로고침하면 새 세션이라 꺼짐)


def set_rule_demo(on: bool):
    st.session_state[RULE_DEMO_KEY] = on


# ---------------------------------------------------------------------------
# 공통 표시 조각
# ---------------------------------------------------------------------------
def card(label: str, value_md: str, key: str, note: str | None = None, size: str = "####"):
    """테두리 카드: 작은 라벨, 큰 값(줄바꿈 허용이라 잘리지 않음), 작은 설명."""
    with st.container(border=True, key=key):
        st.caption(label)
        st.markdown(f"{size} {value_md}", anchors=False)
        if note:
            st.caption(note)


def colored(text: str, color: str) -> str:
    """색 배경 글(큰 배지처럼 보임). text 는 마크다운 이스케이프해서 넣는다."""
    return f":{color}-background[{al.md_escape(text)}]"


def review_badge(decision: str):
    if pc.needs_human_review(decision):
        st.badge("사람 검토 대상", color="violet")
    else:
        st.badge("검토 대상 아님", color="gray")


def pass_badge(passed: bool, prefix: str = ""):
    st.badge(prefix + ("통과" if passed else "차단"), color=COLOR_PASS if passed else COLOR_BLOCK)


# ---------------------------------------------------------------------------
# 화면 1
# ---------------------------------------------------------------------------
def page_summary(wafers, crit, results, check, truth):
    st.title(al.APP_TITLE)
    st.write(al.APP_DESCRIPTION)
    st.header("판정 요약")
    table = al.summary_table(wafers, results)

    st.subheader("데모 웨이퍼 바로 보기")
    targets = al.demo_targets(truth)
    with st.container(horizontal=True, wrap=True, key="demo_buttons"):   # 좁으면 다음 줄로(글자 잘림 없음)
        for label, wid in targets.items():
            st.button(f"{label} ({wid})", key=f"demo_{label}", on_click=go_detail, args=(wid,),
                      disabled=wid is None, width="content")
    st.caption("버튼은 가상 샘플 정답 파일에서 해당 케이스의 첫 웨이퍼를 고르기만 합니다. 판정은 화면 2에서 judge_wafer 결과로 표시합니다.")

    st.subheader(f"웨이퍼별 판정({len(table)}장, 가상 샘플)")
    present = [d for d in (*pc.DECISIONS, pc.RULE_MISMATCH) if d in set(table["웨이퍼 판정"])]
    f1, f2 = st.columns([3, 2])
    decisions = f1.multiselect("웨이퍼 판정", present, default=[], key="flt_decision",
                               format_func=lambda d: f"{d} ({al.DECISION_KO.get(d, d)})",
                               placeholder="전체")
    with f2, st.container(horizontal=True, wrap=True, key="flt_checks"):
        warn_only = st.checkbox("장비 경고만", key="flt_warn")
        review_only = st.checkbox("사람 검토 대상만", key="flt_review")
    shown = al.filter_table(table, decisions, warn_only, review_only)
    st.caption(f"표시 {len(shown)} / {len(table)}장")
    st.dataframe(shown, hide_index=True, width="stretch", key="summary_table",
                 column_config={"장비 경고": st.column_config.CheckboxColumn("장비 경고"),
                                "사람 검토 대상": st.column_config.CheckboxColumn("사람 검토 대상")})

    st.divider()
    st.header("결과 요약")
    st.html(KEY_NUMBER_STYLE)
    scorecard_real(crit)
    st.divider()
    scorecard_sample(wafers, results, truth, check)
    st.divider()
    scorecard_eval()


# 핵심 숫자 metric 값은 기본이 한 줄·말줄임이라, 칸이 좁으면(사이드바가 열린 900px 폭 등) 값이 잘린다.
# 핵심 숫자 칸(st-key-keynum_*) 안의 값만 띄어쓰기에서 줄바꿈되게 한다(단어 중간은 끊지 않음).
KEY_NUMBER_STYLE = ("<style>[class*='st-key-keynum_'] [data-testid='stMetricValue'], "
                    "[class*='st-key-keynum_'] [data-testid='stMetricValue'] * "
                    "{white-space: normal; overflow: visible; text-overflow: clip; word-break: keep-all;}</style>")


def key_number(label: str, value: str, text: str, key: str):
    """영역 맨 위: 핵심 숫자 하나(테두리 metric)와 영역 설명. 좁은 화면에서는 세로로 쌓인다."""
    left, right = st.columns(2)
    with left, st.container(key=f"keynum_{key}"):
        st.metric(label, value, border=True)
    right.write(text)


def scorecard_real(crit):
    rs = al.real_scorecard(crit)
    st.subheader("영역 A · " + al.REAL_LABEL)
    key_number("우리 규칙: 사람 검토", f"{rs['to_human']:,}장", al.REAL_TEXT, "a")

    c1, c3 = st.columns(2)
    with c1:
        st.metric("일반 3σ 경보", f"{rs['a_alarm']:,}장")
        st.caption(al.alert_note(rs))
    with c3:
        st.metric("사람 검토 비율", f"{rs['review_ratio']:.2%}")
        st.caption(al.review_ratio_note(rs))
    st.caption(al.REVIEW_RATIO_SCOPE)

    left, right = st.columns(2)
    with left:
        st.markdown("**웨이퍼 판정 분포(우리 규칙)**")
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
    ss = al.sample_scorecard(wafers, results, truth, check)
    if ss is None:
        st.write(al.SAMPLE_TEXT)
        st.error(al.SCORING_STOPPED)
        return
    key_number("규칙 로직 단위 테스트", ss["total_text"], al.SAMPLE_TEXT, "b")   # 아래 케이스별 건수의 합
    c1, c2 = st.columns(2)
    c1.metric("보류 대상 → 보류 판정", ss["held_text"])
    c2.metric("보류 대상을 anomaly로 판정", f"{ss['hold_as_anomaly']}건")
    st.caption(f"보류 대상 = {', '.join(al.HOLD_TARGET_CASES)} 케이스. 보류 = hold_borderline, "
               "hold_measurement, hold_missing 중 하나.")
    st.dataframe(ss["per_case"], hide_index=True, width="stretch")


def scorecard_eval():
    st.subheader("영역 C · " + al.EVAL_LABEL)
    try:
        scores = al.load_eval_scores()
    except (OSError, ValueError) as e:
        st.error(f"채점 파일(runs/{al.EVAL_SCORES_NAME})을 읽지 못했습니다: {e}")
        return
    if scores is None:
        st.info(al.EVAL_MISSING)
        return
    ev = al.eval_scorecard(scores)
    key_number("실행", f"{ev['n_runs']}회", al.EVAL_TEXT, "c")
    left, right = st.columns([3, 2])
    with left:
        st.markdown("**항목 × 시나리오(통과 건수/실행 건수)**")
        st.dataframe(ev["items"], hide_index=True, width="stretch", key="eval_items")
    with right:
        st.markdown("**검증기 결과(건수)**")
        st.caption(al.EVAL_VALIDATOR_NOTE)
        with st.container(horizontal=True, wrap=True, key="eval_outcome_metrics"):   # 좁으면 다음 줄로
            for name in al.EVAL_OUTCOME_COLUMNS:
                st.metric(name, f"{ev['outcome_totals'][name]}건", width="content")
        st.dataframe(ev["outcomes"], hide_index=True, width="stretch", key="eval_outcomes")
    changed = ", ".join(ev["hash_changed"]) if ev["hash_changed"] else "없음"
    st.caption(f"채점 {ev['created_at']} · 평가 대상 동결 {ev['frozen_at']}, "
               f"평가 전후 바뀐 동결 파일: {changed} · 실행별 내용은 runs/eval_scores.md")
    if ev["failed_runs"]:
        with st.expander(f"실패 항목이 있는 실행({len(ev['failed_runs'])}회)"):
            for run_id, items in ev["failed_runs"]:
                st.text(f"• {run_id}: {items}")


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

    # 결론: 웨이퍼 판정을 색 배지 하나로 크게(한국어 이름 · 사람 확인 지점), 코드명은 작게
    with st.container(border=True, key="decision_wafer"):
        st.caption(f"웨이퍼 판정 · **{wid}** · {row['equipment']} · {row['runstart']}")
        st.markdown("### " + colored(al.verdict_text(decision, res["human_checkpoints"]),
                                     BADGE_COLOR.get(decision, "gray")), anchors=False)
        st.caption(decision)
        with st.container(horizontal=True, wrap=True, key="detail_badges"):   # 배지는 내용 폭대로, 넘치면 다음 줄
            review_badge(decision)
            if res["equipment_warning"]:
                st.badge("장비 경고 대상", color="orange")

    m1, m2 = st.columns(2)
    for col, m in zip((m1, m2), al.METRICS):
        d = res[m]["decision"]
        with col:
            card(f"{al.METRIC_KO[m]} 판정", f"**{al.md_escape(al.decision_ko(d))}**", f"decision_{m}", note=d)

    left, right = st.columns(2)
    with left, st.container(border=True, key="card_reason"):
        st.markdown("**판정 사유**")
        for m in al.METRICS:
            st.markdown(f"- {al.METRIC_KO[m]}: {al.metric_reason(m, res[m], crit)}")
        st.markdown("**사람 확인 지점**")
        if res["human_checkpoints"]:
            for c in res["human_checkpoints"]:
                st.markdown(f"- {c}")
        else:
            st.markdown("- 없음")
    with right, st.container(border=True, key="card_input"):
        hi = al.human_input(res, values, crit, row["equipment"])
        st.markdown(f"**사람이 확인할 입력값: {hi['title']}**")
        for item in hi["items"] or ["없음"]:
            st.markdown(f"- {item}")

    with st.expander("지표 B와 확정 기준, 보류 구간"):
        st.dataframe(al.threshold_rows(res, crit), hide_index=True, width="stretch",
                     column_config={"판정": st.column_config.TextColumn("판정", width="medium"),
                                    "판정 코드": st.column_config.TextColumn("판정 코드", width="medium"),
                                    **{k: st.column_config.NumberColumn(k, format="%.3f")
                                       for k in ("B", "확정 기준(로그 3σ UCL)", "보류 하한", "보류 상한")}})

    st.markdown(f"**{pc.N_POINTS}점 위치별 z값**")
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

    with st.expander("채점용 정답(가상 데이터)"):
        t = truth[truth["wafer_id"] == wid]
        if t.empty:
            st.write("정답 행 없음")
        else:
            st.markdown(f"case_type: **{t.iloc[0]['case_type']}**")
            st.dataframe(t, hide_index=True, width="stretch")
            st.caption("판정 함수는 이 정답을 읽지 않습니다.")

    # 맨 아래: 이 웨이퍼의 에이전트 조사 기록(runs/)이 있을 때만 안내와 화면 3 이동 버튼
    wafer_runs = al.runs_by_wafer().get(wid, [])
    if wafer_runs:
        with st.container(border=True, key="wafer_runs"):
            st.markdown(al.WAFER_RUNS_NOTE.format(n=len(wafer_runs)))
            st.button(al.WAFER_RUNS_BUTTON, key="go_agent_runs", on_click=go_agent,
                      args=(al.preferred_run(wafer_runs),))


# ---------------------------------------------------------------------------
# 화면 3: 에이전트 조사 기록 (기록 재생 + 검증기 직접 해 보기)
# ---------------------------------------------------------------------------
def mismatch_table(rows, key):
    if rows:
        st.dataframe(pd.DataFrame(rows, columns=list(al.MISMATCH_COLUMNS)), hide_index=True, width="stretch",
                     key=key)
    else:
        st.caption("불일치 없음")


def bullet_list(items):
    if not items:
        st.text(al.NONE_TEXT)
    for x in items:
        st.text(f"• {x}")


def page_agent():
    st.header("에이전트 조사 기록")
    st.caption(al.AGENT_SAMPLE_NOTE)
    runs = al.list_runs()
    run_id = summary = view = None
    if not runs:
        st.warning("runs/에 실행 기록(*_summary.json)이 없습니다.")
    else:
        by_id = {r["run_id"]: r for r in runs}
        if st.session_state.get("agent_run") not in by_id:   # 화면 2 버튼이 고른 기록이 있으면 그대로(wafer 와 같은 방식)
            st.session_state["agent_run"] = runs[al.default_run_index(runs)]["run_id"]
        run_id = st.selectbox("기록 선택", list(by_id),
                              format_func=lambda rid: al.run_option_label(by_id[rid]), key="agent_run")
        st.caption(al.md_escape(f"{al.run_count_text(runs)}. {al.RUN_KIND_HELP}"))   # eval_*·rewrite_demo_* 가 기울임이 되지 않게
        try:
            summary = al.load_run(by_id[run_id]["path"])
        except (OSError, ValueError) as e:
            st.error(f"기록을 읽지 못했습니다(평가가 도는 중이면 아직 쓰는 중일 수 있습니다): {e}")
        else:
            view = agent_run(run_id, summary)

    st.divider()
    tab_try, tab_case = st.tabs(["검증기 직접 해 보기", "차단 시연 사례"])
    with tab_try:
        if view is None:
            st.caption("읽을 수 있는 실행 기록을 고르면 검증해 볼 수 있습니다.")
        else:
            try_validator_section(run_id, summary, view)
    with tab_case:
        blocked_case()


def summary_cards(h, v, n_tools):
    """화면 3 맨 위 요약 카드 4개: 판정 유지, 검증기 결과, 검토 우선순위, 도구 호출 수.
    판정 유지의 근거(긴 코드명)는 좁은 카드 안에서 단어 중간이 끊기지 않게 카드 줄 아래 한 줄로 둔다."""
    c1, c2, c3, c4 = st.columns(4)
    j = v["judgement"]
    with c1:
        if v["report"] is None:
            card("판정 유지", al.NONE_TEXT, "card_judgement", note="해석된 REPORT_JSON 없음")
        else:
            card("판정 유지", colored("유지됨" if j["same"] else "바뀜", COLOR_PASS if j["same"] else COLOR_BLOCK),
                 "card_judgement")
    with c2:
        outcome = v["validation_outcome"] or al.OUTCOME_LEGACY
        card("검증기 결과", colored(outcome, al.outcome_color(v["validation_outcome"])), "card_outcome",
             note=f"시도 {h['attempt_count']}회")
    with c3:
        card("검토 우선순위", al.md_escape(v["review_priority"]), "card_priority")
    with c4:
        card("도구 호출 수", f"{n_tools}회", "card_tools")
    if v["report"] is not None:
        st.caption(al.md_escape(f"판정 유지: get_judgement 판정(호출 {j['call_order']}) {j['tool'] or al.NONE_TEXT} · "
                                f"보고서 판정 {j['report'] or al.NONE_TEXT}"))


def agent_run(run_id, summary):
    """한 기록의 재생. 맨 위 요약 카드, 작은 머리글, 도구 호출 단계, 최종 보고서, 시도별 검증 결과."""
    h = al.run_header(summary, run_id)
    v = al.report_view(summary)
    rows = al.tool_call_rows(summary)
    summary_cards(h, v, len(rows))

    with st.container(horizontal=True, wrap=True, key="run_badges"):
        st.badge(al.REPLAY_BADGE, icon=":material/history:", color=COLOR_REPLAY)
        if h["demo"]:
            st.badge(al.RUN_KIND_DEMO, icon=":material/science:", color=COLOR_DEMO)
    st.caption(f"실행 시각 {h['run_at']} · 소요 시간 {h['duration']} · 실행 ID {h['run_id']} · {h['kind']} · "
               f"웨이퍼 {h['wafer_id']}(가상 샘플) · 시도 {h['attempt_count']}회")
    st.caption(al.REPLAY_NOTICE)
    if h["demo"]:
        st.warning(f"{al.DEMO_NOTICE}\n\n기록의 note: {h['demo']['note']}\n\n주입: {h['demo']['change']}")

    st.subheader("도구 호출")
    st.caption("고른 이유 = 에이전트가 도구를 부를 때 넘긴 --reason. 시도 2차 이상은 검증기의 재작성 요청 뒤에 부른 호출입니다.")
    for r in rows:
        with st.container(border=True, key=f"step_{run_id}_{r['순서']}"):
            st.markdown(f"**{r['순서']}. {al.md_escape(r['도구'])}** · {r['시도']}")
            st.text(r["고른 이유"])
            st.caption(al.md_escape(r["결과 요약"]))
            with st.expander(f"원본 JSON · 순서 {r['순서']} · {r['도구']} · {r['시도']}"):
                st.json(r["result"], expanded=True)

    st.subheader("최종 보고서")
    if v["blocked"]:
        st.error(f"최종 차단: 담당자에게는 보고서 대신 이 문구가 전달됐습니다. \"{v['final_text']}\"")
    st.caption(f"표시한 보고서: {v['source']}")
    if v["report"] is None:
        st.warning(f"해석된 REPORT_JSON이 없습니다. {v['parse_error'] or ''}")
    else:
        left, right = st.columns(2)
        with left:
            st.markdown("**findings**")
            bullet_list([f"{tag} ({ko})" for tag, ko in v["findings"]])
        with right:
            st.markdown("**원인 후보**")
            bullet_list(v["cause_candidates"])
            st.markdown("**인용**")
            bullet_list(v["citations"])
        report_body(v["report_text"], key=f"report_body_{run_id}")

    if v["attempts"]:
        st.markdown("**시도별 검증 결과**")
        for a in v["attempts"]:
            status = ":green[통과]" if a["passed"] else f":red[불일치 {len(a['mismatches'])}건]"
            with st.expander(f"시도 {a['attempt']} ({a['kind']}) · {status}", expanded=not a["passed"]):
                if a["parse_error"]:
                    st.caption(f"REPORT_JSON 해석 실패: {a['parse_error']}")
                if a["tools_added"]:
                    st.caption("이 시도에서 부른 도구: " + ", ".join(a["tools_added"]))
                mismatch_table(a["mismatches"], key=f"mm_{run_id}_{a['attempt']}")
    elif v["validation_outcome"] is None:
        st.caption("이 기록은 재작성 루프 이전 실행이라 검증 결과가 기록에 없습니다. 아래 '검증기 직접 해 보기'로 지금 검증할 수 있습니다.")
    return v


def report_body(text: str, key: str):
    """보고서 본문: ■ 항목마다 소제목(■ 뒤 첫 구절)과 내용. 문장은 그대로 두고, 원문 보기 펼침도 둔다."""
    st.markdown("**보고서 본문**")
    parts = al.report_sections(text)
    with st.container(border=True, key=key):
        if not text:
            st.text(al.NONE_TEXT)
        if parts["intro"]:
            st.text(parts["intro"])
        for s in parts["sections"]:
            if s["title"]:
                st.markdown(f"**{al.SECTION_MARK} {al.md_escape(s['title'])}**")
            st.text(s["body"] if s["title"] else f"{al.SECTION_MARK} {s['body']}")
    with st.expander("원문 그대로 보기"):
        st.text(text or al.NONE_TEXT)


def _try_run(run_id, summary, text_key):
    st.session_state[f"try_result_{run_id}"] = al.try_validator(summary, st.session_state[text_key])


def _try_reset(run_id, original, text_key):
    st.session_state[text_key] = original
    st.session_state.pop(f"try_result_{run_id}", None)


def try_validator_section(run_id, summary, v):
    st.badge(al.LIVE_BADGE, icon=":material/play_arrow:", color=COLOR_LIVE)
    st.warning(al.LIVE_NOTICE)
    if v["report"] is None:
        st.caption("이 기록에는 해석된 REPORT_JSON이 없어 검증할 수 없습니다.")
        return
    st.caption(al.TRY_HELP)
    original = v["report_text"]
    text_key = f"try_text_{run_id}"
    if text_key not in st.session_state:
        st.session_state[text_key] = original
    st.text_area("보고서 본문(편집 가능)", key=text_key, height=320)
    with st.container(horizontal=True, wrap=True, key=f"try_buttons_{run_id}"):   # 버튼은 글자 폭대로
        st.button("검증", key=f"try_run_btn_{run_id}", type="primary", on_click=_try_run,
                  args=(run_id, summary, text_key))
        st.button("원래대로", key=f"try_reset_btn_{run_id}", on_click=_try_reset,
                  args=(run_id, original, text_key))
    res = st.session_state.get(f"try_result_{run_id}")
    if res is None:
        return
    if res["passed"]:
        st.success("통과: 본문의 숫자가 모두 도구 결과와 맞습니다.")
    else:
        st.error(f"차단: 불일치 {len(res['mismatches'])}건. 자동 보고서 대신 이 문구가 전달됩니다. \"{res['fallback']}\"")
        mismatch_table(res["mismatches"], key=f"try_mm_{run_id}")
    if res["report_text"] != st.session_state[text_key]:
        st.caption("검증한 뒤 본문이 바뀌었습니다. 다시 [검증]을 누르세요.")


def blocked_case():
    case = al.load_blocked_case()
    if case is None:
        st.caption(f"runs/{al.BLOCKED_CASE_NAME}이 없습니다.")
        return
    c = al.blocked_case_view(case, al.RUNS_DIR)
    st.badge(al.BLOCKED_CASE_BADGE, icon=":material/science:", color=COLOR_DEMO)
    st.warning(al.BLOCKED_CASE_NOTICE)
    st.caption(f"바탕 기록 {c['base_run']} · 웨이퍼 {c['wafer_id']}(가상 샘플) · 만든 시각 {c['created_at']}")
    st.markdown("**검증 결과**")
    with st.container(horizontal=True, wrap=True, key="blocked_result_badges"):
        pass_badge(c["original_passed"], "원래 보고서: ")
        pass_badge(not c["blocked"], "바꾼 보고서: ")
    st.markdown("**바꾼 값**")
    st.dataframe(pd.DataFrame(c["changes"]), hide_index=True, width="stretch", key="blocked_changes")
    left, right = st.columns(2)
    for col, title, ex, key in ((left, "**바꾸기 전 본문 일부**", c["excerpt_before"], "excerpt_before"),
                                (right, "**바꾼 뒤 본문 일부**", c["excerpt_after"], "excerpt_after")):
        with col:
            st.markdown(title)
            with st.container(border=True, key=key):
                if ex is None:
                    st.text(al.NONE_TEXT)
                else:
                    st.html(al.excerpt_html(ex))     # 본문은 이스케이프, 바뀐 값만 굵게
    if c["excerpt_source"] == "case_file":
        st.caption("바탕 기록의 본문을 쓸 수 없어 사례 파일에 적힌 본문 일부를 단어 경계까지 줄여 보입니다.")
    else:
        st.caption("바뀐 값이 든 줄입니다. 줄이 길면 값 앞뒤의 문장 경계에서 잘라 '…'로 표시합니다.")
    st.markdown("**불일치**")
    mismatch_table(c["mismatches"], key="blocked_mismatches")
    if c["blocked"] and c["fallback"]:
        st.caption(f"차단되면 자동 보고서 대신 전달되는 문구: \"{c['fallback']}\"")


# ---------------------------------------------------------------------------
# 본문
# ---------------------------------------------------------------------------
st.set_page_config(page_title="PVD 균일도 모니터링", layout="wide")
wafers, crit, results, check, truth = get_data()
rule_demo = bool(st.session_state.get(RULE_DEMO_KEY, False))
if rule_demo:
    # 시연: 메모리 사본의 지문만 바꿔 다시 판정한다. 아래 판정 중단 화면은 기존 것을 그대로 쓴다. 파일에는 쓰지 않는다.
    crit = al.rule_demo_criteria(crit)
    results, check = al.judge_all(wafers, crit)
    with st.container(key="rule_demo_banner"):
        st.badge(al.RULE_DEMO_BADGE, icon=":material/science:", color=COLOR_DEMO)
        st.warning(al.RULE_DEMO_NOTICE)

st.info("가상 샘플 데이터(실데이터 분포 반영)로 시연합니다")
if check["match"]:
    st.success(f"규칙 일치(지문: {check['current']})")
else:
    st.error(pc.RULE_MISMATCH_MESSAGE)
    st.caption(f"기준 파일 지문: {check['stored']} / 현재 코드 지문: {check['current']}")

if "page" not in st.session_state:
    st.session_state["page"] = PAGE_SUMMARY
page = st.sidebar.radio("화면", [PAGE_SUMMARY, PAGE_DETAIL, PAGE_AGENT], key="page")
st.sidebar.caption(al.SIDEBAR_NOTE)
st.sidebar.caption("실데이터 출처: Zenodo DOI 10.5281/zenodo.23442538, CC BY 4.0. "
                   "Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482")
st.sidebar.divider()                         # 사이드바 맨 아래: 규칙 지문 불일치 시연 켜기/끄기
if rule_demo:
    st.sidebar.button(al.RULE_DEMO_OFF_BUTTON, key="rule_demo_off", on_click=set_rule_demo, args=(False,))
else:
    st.sidebar.button(al.RULE_DEMO_BUTTON, key="rule_demo_on", on_click=set_rule_demo, args=(True,))
st.sidebar.caption(al.RULE_DEMO_HELP)

if page == PAGE_SUMMARY:
    page_summary(wafers, crit, results, check, truth)
elif page == PAGE_DETAIL:
    page_detail(wafers, crit, results, check, truth)
else:
    page_agent()

# 브라우저 자동 번역 방지: 화면을 다 그린 뒤 <html>에 lang="ko", translate="no", class "notranslate"를 넣는다.
# 배포 앱은 iframe 안에서 돌므로 접근할 수 있으면 부모 문서(window.parent.document)에도 넣는다(막히면 넘어감).
# 배포 서버의 Streamlit이 unsafe_allow_javascript 인자를 지원하지 않으면 TypeError 라 넘어간다.
NO_TRANSLATE_HTML = """<script>
(function () {
  function mark(d) {
    var h = d.documentElement;
    h.setAttribute("lang", "ko");
    h.setAttribute("translate", "no");
    h.classList.add("notranslate");
  }
  mark(document);
  try {
    if (window.parent && window.parent !== window && window.parent.document) { mark(window.parent.document); }
  } catch (e) {}
})();
</script>"""
try:
    st.html(NO_TRANSLATE_HTML, unsafe_allow_javascript=True)
except TypeError:
    pass
