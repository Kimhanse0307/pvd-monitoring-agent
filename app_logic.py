"""앱 표시용 데이터 구성 (Streamlit 비의존, 테스트 가능).

- 판정은 pvd_core.judge_with_rule_check (→ judge_wafer) 결과만 쓴다. 판정 로직을 다시 구현하지 않는다.
- 입력: samples/sample_wafers_SYNTHETIC.csv (pvd_core.load_sample), outputs/criteria.json. data/ 는 읽지 않는다.
- 정답 파일(samples/sample_truth_SYNTHETIC.csv)은 데모 선택(demo_targets)과 채점(sample_scorecard)에서만 쓴다.
- 화면 3(에이전트 조사 기록)은 runs/ 의 실행 기록을 읽기만 한다. 에이전트를 실행하지 않는다.
  '검증기 직접 해 보기'만 기록의 도구 결과로 validate_report 를 지금 실행한다.
- 사이드바 '규칙 지문 불일치 시연'은 criteria 의 메모리 사본(rule_demo_criteria)에서 지문 값만 바꿔 judge_all 로
  판정한다. 파일에는 쓰지 않는다.
"""
from __future__ import annotations

import copy
import html
import json
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

import pvd_core as pc
import run_agent as ra
import score_eval as se
import validate_report as vr

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "samples" / "sample_wafers_SYNTHETIC.csv"
TRUTH_PATH = ROOT / "samples" / "sample_truth_SYNTHETIC.csv"
CRITERIA_PATH = ROOT / "outputs" / "criteria.json"
RUNS_DIR = ROOT / "runs"

METRICS = ("thickness", "resistance")
METRIC_KO = {"thickness": "두께", "resistance": "면저항"}
COLS = {"thickness": [f"RAW_VALUE_t_{i}" for i in range(1, pc.N_POINTS + 1)],
        "resistance": [f"RAW_VALUE_r_{i}" for i in range(1, pc.N_POINTS + 1)]}
DECISION_KO = {
    "anomaly": "이상(자동 경보)",
    "hold_borderline": "경계 보류",
    "hold_measurement": "측정 오류 의심 보류",
    "hold_missing": "결측 보류",
    "normal": "정상",
    pc.RULE_MISMATCH: "판정 중단(규칙 불일치)",
}

# 가상 샘플 채점 기준 (tests/test_sample.py 와 같은 정의)
EXPECTED_DECISION = {
    "normal": "normal",
    "anomaly_edge": "anomaly",
    "borderline": "hold_borderline",
    "measurement_suspect": "hold_measurement",
    "missing_ok": "normal",
    "missing_fail": "hold_missing",
    "repeat_spike": "hold_measurement",   # 시나리오 A 전용
    "rising_trend": "normal",             # 시나리오 C 전용
}
HOLD_TARGET_CASES = ("borderline", "missing_fail", "measurement_suspect", "repeat_spike")
EQUIP_WARN_P = f"P{round(pc.EQF_WARN_QUANTILE * 100, 6):g}"   # 장비 점검 주의 기준 분위수 표기(P95), 상수에서 읽음
WAFER_RUNS_NOTE = "이 웨이퍼의 에이전트 조사 기록이 있습니다({n}건). 화면 3에서 볼 수 있습니다."
WAFER_RUNS_BUTTON = "화면 3에서 이 웨이퍼 기록 보기"
# 화면 1 맨 위('판정 요약' 앞) 제목과 설명 한 줄. 측정점 수는 pvd_core 상수에서 읽는다.
APP_TITLE = "공간 균일도 이탈을 사람 검토로 넘기는 PVD 보조 모니터링 에이전트"
APP_DESCRIPTION = (f"웨이퍼 한 장 안 {pc.N_POINTS}점의 균일도를 코드가 판정하고, 검토가 필요한 웨이퍼는 에이전트가 근거를 "
                   "조사해 보고서 초안을 씁니다. 마지막 판단은 사람이 합니다.")
SIDEBAR_NOTE = ("판정: pvd_core.judge_wafer (통계 기준). 배포 앱은 LLM을 직접 부르지 않습니다. "
                "에이전트 조사는 로컬 실행 기록을 재생합니다(화면 3).")
DEMO_BUTTONS = (("기준 초과", "anomaly_edge"), ("경계", "borderline"),
                ("결측", "missing_fail"), ("측정 오류 의심", "measurement_suspect"))
# 사이드바 '규칙 지문 불일치 시연': 메모리 사본의 지문만 바꿔 기존 판정 중단 화면을 보인다(파일은 그대로)
RULE_DEMO_FINGERPRINT = "000000000000"     # 사본에 넣는 지문 값(현재 코드 지문과 다르게 일부러 0으로)
RULE_DEMO_BUTTON = "규칙 지문 불일치 시연"
RULE_DEMO_OFF_BUTTON = "원래대로"
RULE_DEMO_BADGE = "규칙 지문 불일치 시연"
RULE_DEMO_NOTICE = "시연: 메모리 사본의 지문을 일부러 바꿨습니다. 실제 기준 파일은 그대로입니다"
RULE_DEMO_HELP = ("기준 파일을 메모리에 복사한 사본에서 규칙 지문만 바꿔, 판정이 중단되는 화면을 보여 줍니다. "
                  "파일에는 아무것도 쓰지 않습니다.")

REAL_LABEL = "실데이터 기준(Zenodo PVD AlCu, 5,208장)"
REAL_TEXT = ("실데이터에서 자동 이상 판정은 0장이었고, 사람에게 넘긴 웨이퍼는 모두 측정 오류 의심이나 경계로 보류된 것입니다. "
             "이 영역은 사람 검토 부담과 검토 대상 구성의 변화를 보여 줍니다.")
REAL_FOOTNOTE = "정답 라벨이 없는 실데이터에서의 비교입니다."
REVIEW_RATIO_SCOPE = "모든 웨이퍼를 사람이 확인할 때와 비교한 검토 대상 비율이며, 실제 업무 시간을 잰 값은 아닙니다."


def alert_note(rs: dict) -> str:
    """영역 A '일반 3σ 경보' 아래 한 줄. 숫자는 real_scorecard(criteria.json)와 pc.ALERT_SIGMA_K 에서 읽는다."""
    per = rs["a_per_metric"]
    return (f"두께({per['thickness']:,}장)나 면저항({per['resistance']:,}장) 중 하나라도 "
            f"'학습 구간 평균 + {pc.ALERT_SIGMA_K:g}×표준편차'를 넘은 웨이퍼(겹치는 웨이퍼는 한 번만 셈)")


def review_ratio_note(rs: dict) -> str:
    """영역 A '사람 검토 비율' 아래 한 줄(코드명 대신 한국어: 이상 = anomaly, 보류 = hold_*)."""
    return f"사람 검토 대상 {rs['review_count']:,}장(이상 + 보류) ÷ 전체 {rs['n']:,}장"
WHY_TEXT = {
    "a_only": "일반 3σ 한계는 넘었지만 로그 3σ 기준의 보류 구간에는 못 미침. 규격을 벗어난 웨이퍼도 있어 우리 규칙의 한계로 봄",
    "both": "기준 근처(경계)이거나 한 점 이탈",
    "b_only": "웨이퍼 전체 편차는 평범하지만 한 점만 크게 튐(일반 3σ로는 안 보임)",
}
SAMPLE_LABEL = "규칙 로직 단위 테스트(가상 샘플 200장, 실데이터 분포 반영)"
SAMPLE_TEXT = ("200장은 모두 가상으로 만든 웨이퍼이며, 이상 사례도 시연을 위해 설계한 것입니다. 이 영역의 수치는 "
               "판정 규칙이 설계대로 작동하는지 확인한 건수이며, 실제 공정에서 이상을 얼마나 잘 찾는지를 뜻하지 않습니다.")
SCORING_STOPPED = "규칙 불일치로 채점 중단"
EVAL_SCORES_NAME = "eval_scores.json"     # runs/ 아래. score_eval.py 가 만든다
EVAL_LABEL = "에이전트 9회 채점(건수)"
EVAL_TEXT = ("가상 샘플로 설계한 시나리오 3가지를 3회씩 실행했습니다. 채점표는 실행 전에 고정했고, "
             "결과는 건수로만 공개합니다.")
EVAL_VALIDATOR_NOTE = "검증기는 보고서의 숫자와 판정만 대조하며, 인용이 적절한지는 보지 않습니다."   # '검증기 결과(건수)' 바로 아래
EVAL_MISSING = "평가 기록 없음"
EVAL_OUTCOME_COLUMNS = (ra.OUTCOME_FIRST, "재작성 후 통과", ra.OUTCOME_BLOCKED)   # score_eval.outcome_group 의 묶음


# ---------------------------------------------------------------------------
# 입력
# ---------------------------------------------------------------------------
def load_inputs(sample_path=None, criteria_path=None):
    wafers = pc.load_sample(sample_path or SAMPLE_PATH)
    crit = json.loads(Path(criteria_path or CRITERIA_PATH).read_text(encoding="utf-8"))
    return wafers, crit


def load_truth(path=None) -> pd.DataFrame:
    """채점·데모 선택 전용. 판정 함수에는 넘기지 않는다."""
    return pd.read_csv(path or TRUTH_PATH)


def wafer_values(row) -> dict:
    return {m: np.asarray(row[COLS[m]], dtype=float) for m in METRICS}


# ---------------------------------------------------------------------------
# 판정 (pvd_core 호출만)
# ---------------------------------------------------------------------------
def judge_all(wafers: pd.DataFrame, crit: dict):
    check = pc.rule_check(crit)
    results = []
    for _, row in wafers.iterrows():
        v = wafer_values(row)
        results.append(pc.judge_with_rule_check(v["thickness"], v["resistance"], crit, row["equipment"], check=check))
    return results, check


def rule_demo_criteria(crit: dict) -> dict:
    """규칙 지문 불일치 시연용 criteria: copy.deepcopy 한 메모리 사본에서 rule_fingerprint 값만 바꾼다.
    원본 dict 와 기준 파일은 바꾸지 않는다. 판정은 이 사본으로 judge_all 을 부르면 된다."""
    demo = copy.deepcopy(crit)
    demo.setdefault("rule_fingerprint", {})["value"] = RULE_DEMO_FINGERPRINT
    return demo


def summary_table(wafers: pd.DataFrame, results: list) -> pd.DataFrame:
    return pd.DataFrame({
        "wafer_id": wafers["wafer_id"].to_numpy(),
        "equipment": wafers["equipment"].to_numpy(),
        "두께 판정": [r["thickness"]["decision"] for r in results],
        "면저항 판정": [r["resistance"]["decision"] for r in results],
        "웨이퍼 판정": [r["wafer_decision"] for r in results],
        "장비 경고": [bool(r["equipment_warning"]) for r in results],
        "사람 검토 대상": [pc.needs_human_review(r["wafer_decision"]) for r in results],
    })


def filter_table(df: pd.DataFrame, decisions=None, warn_only=False, review_only=False) -> pd.DataFrame:
    out = df
    if decisions:
        out = out[out["웨이퍼 판정"].isin(decisions)]
    if warn_only:
        out = out[out["장비 경고"]]
    if review_only:
        out = out[out["사람 검토 대상"]]
    return out


def demo_targets(truth: pd.DataFrame) -> dict:
    """버튼 이름 → 케이스별 첫 웨이퍼(wafer_id 순). 정답 파일은 선택에만 쓰고 판정에는 쓰지 않는다."""
    out = {}
    for label, case in DEMO_BUTTONS:
        ids = sorted(truth.loc[truth["case_type"] == case, "wafer_id"])
        out[label] = ids[0] if ids else None
    return out


# ---------------------------------------------------------------------------
# 성적표
# ---------------------------------------------------------------------------
def real_scorecard(crit: dict) -> dict:
    """영역 A: criteria.json 의 real_data_judgement, alert_comparison, triage 에서 읽기만 한다."""
    rj, ac, tr = crit["real_data_judgement"], crit["alert_comparison"], crit["triage"]
    n = int(ac["n"])
    a_alarm = int(ac["method_A"]["alarm_count"])
    cross = ac["method_A_alarms_by_method_B_decision"]
    both = sum(v for d, v in cross.items() if pc.needs_human_review(d))
    a_only = a_alarm - both
    to_human = int(ac["method_B"]["to_human_count"])
    b_only = to_human - both
    neither = n - a_alarm - b_only
    return {
        "n": n,
        "decision_counts": rj["wafer_decision"]["counts"],
        "a_alarm": a_alarm,
        "a_per_metric": {m: ac["method_A"]["per_metric"][m]["exceed_count"] for m in METRICS},
        "to_human": to_human,
        "anomaly": int(ac["method_B"]["anomaly_count"]),
        "review_count": int(tr["review_count"]),
        "review_ratio": float(tr["review_ratio"]),
        "crosstab": pd.DataFrame(
            {"우리 규칙: 사람 검토": [both, b_only], "우리 규칙: 정상": [a_only, neither]},
            index=["일반 3σ 경보 O", "일반 3σ 경보 X"]),
        "why": pd.DataFrame({
            "구분": ["일반 3σ만 검토 대상", "둘 다 검토 대상", "우리 규칙만 검토 대상"],
            "웨이퍼 수": [a_only, both, b_only],
            "설명": [WHY_TEXT["a_only"], WHY_TEXT["both"], WHY_TEXT["b_only"]],
        }),
    }


def sample_scorecard(wafers: pd.DataFrame, results: list, truth: pd.DataFrame, check: dict) -> dict | None:
    """영역 B: 정답 파일로 채점. 규칙 지문 불일치면 채점하지 않고 None.
    합계(total_*)는 케이스별 표의 건수(결과 칸의 k/n)를 더한 값이다. 판정을 다시 세지 않는다."""
    if not check["match"]:
        return None
    case = wafers["wafer_id"].map(truth.set_index("wafer_id")["case_type"])
    dec = pd.Series([r["wafer_decision"] for r in results], index=wafers.index)
    rows, counts = [], []
    for c, exp in EXPECTED_DECISION.items():
        sel = case == c
        n = int(sel.sum())
        k = int((dec[sel] == exp).sum())
        rows.append({"케이스": c, "기대 판정": exp, "결과": match_text(k, n)})
        counts.append((k, n))
    total_k = sum(k for k, _ in counts)
    total_n = sum(n for _, n in counts)
    hold_sel = case.isin(HOLD_TARGET_CASES)
    n_hold = int(hold_sel.sum())
    held = int(dec[hold_sel].isin(pc.HOLD_DECISIONS).sum())
    wrong_anomaly = int((dec[hold_sel] == "anomaly").sum())
    return {"per_case": pd.DataFrame(rows), "case_counts": counts,
            "total_matched": total_k, "total_n": total_n, "total_text": match_text(total_k, total_n),
            "n_hold_targets": n_hold, "held": held,
            "held_text": match_text(held, n_hold), "hold_as_anomaly": wrong_anomaly}


def match_text(k: int, n: int) -> str:
    """영역 B 표기: 비율(%) 대신 건수."""
    return f"{k}/{n}건 일치"


def load_eval_scores(path=None) -> dict | None:
    """영역 C: score_eval.py 가 만든 runs/eval_scores.json. 없으면 None(평가 기록 없음)."""
    p = Path(path) if path else Path(RUNS_DIR) / EVAL_SCORES_NAME
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("채점 파일이 JSON 객체가 아님")
    return data


def count_text(c) -> str:
    """항목 × 시나리오 칸: 통과 건수/실행 건수."""
    return f"{c.get('passed', 0)}/{c.get('total', 0)}" if isinstance(c, dict) else "-"


def eval_scorecard(scores: dict) -> dict:
    """영역 C: eval_scores.json 을 건수표로 옮긴다(다시 채점하지 않음). 항목 이름은 score_eval.ITEMS 를 쓴다."""
    check = scores.get("scenario_check") or {}
    cols = {s: f"{s} ({(check.get(s) or {}).get('eval_wafer') or se.SCENARIO_WAFERS[s]})" for s in se.SCENARIOS}
    counts = scores.get("counts") or {}
    items = pd.DataFrame([{"항목": f"{i}. {name}", **{cols[s]: count_text((counts.get(k) or {}).get(s))
                                                     for s in se.SCENARIOS}}
                          for i, (k, name) in enumerate(se.ITEMS, 1)])
    oc = scores.get("validation_outcomes") or {}
    extra = sorted({g for s in se.SCENARIOS for g in (oc.get(s) or {}) if g not in EVAL_OUTCOME_COLUMNS})
    outcome_cols = [*EVAL_OUTCOME_COLUMNS, *extra]
    outcomes = pd.DataFrame([{"시나리오": cols[s], **{g: int((oc.get(s) or {}).get(g, 0)) for g in outcome_cols}}
                             for s in se.SCENARIOS], columns=["시나리오", *outcome_cols])
    hc = scores.get("hash_check") or {}
    changed = sorted({f for v in hc.values() if isinstance(v, dict) for f in (v.get("changed") or [])})
    return {"items": items, "outcomes": outcomes,
            "outcome_totals": {g: int(outcomes[g].sum()) for g in outcome_cols},
            "n_runs": len(scores.get("runs") or []),
            "created_at": _time_text(scores.get("created_at")),
            "frozen_at": _time_text((scores.get("frozen") or {}).get("frozen_at")),
            "hash_changed": changed,
            "failed_runs": [(r.get("run_id"), ", ".join(r.get("failed_items") or []))
                            for r in (scores.get("runs_with_failed_items") or [])]}


# ---------------------------------------------------------------------------
# 웨이퍼 상세
# ---------------------------------------------------------------------------
def _fmt(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{nd}f}"


def metric_reason(m: str, r: dict, crit: dict) -> str:
    """judge_wafer 결과 값을 문장으로 옮긴다(판정을 다시 하지 않음)."""
    d = r["decision"]
    band = crit[m]["final_threshold"]["hold_band"]
    if d == pc.RULE_MISMATCH:
        return "규칙 불일치로 판정 중단"
    if d == "hold_missing":
        return f"결측 {r['n_missing']}점(기준: {pc.JUDGE_MISSING_HOLD}점 이상이면 보류)"
    if d == "hold_measurement":
        return (f"최대 |z| {_fmt(r['max_abs_z'], 2)}(위치 {r['max_abs_z_position']}) ≥ {pc.JUDGE_Z_OUTLIER:g}이고, "
                f"그 점을 뺀 B {_fmt(r['B_without_max'])} < 보류 하한 {_fmt(band['lower'])}")
    if d == "anomaly":
        return f"B {_fmt(r['B'])} > 보류 상한 {_fmt(band['upper'])}"
    if d == "hold_borderline":
        return f"B {_fmt(r['B'])}, 보류 구간 [{_fmt(band['lower'])}, {_fmt(band['upper'])}] 안"
    text = f"B {_fmt(r['B'])} < 보류 하한 {_fmt(band['lower'])}"
    return text + (f", {r['note']}" if r.get("note") else "")


def human_input(result: dict, values: dict, crit: dict, equipment) -> dict:
    """판정별로 사람이 확인할 입력값 한 가지."""
    d = result["wafer_decision"]
    mets = [m for m in METRICS if result[m]["decision"] == d]
    if d == pc.RULE_MISMATCH:
        return {"title": "규칙 지문", "items": [f"저장 {result['rule_check']['stored']} / 현재 코드 "
                                                f"{result['rule_check']['current']}"]}
    if d == "anomaly":
        items = []
        if not result["equipment_warning"]:
            items.append(f"{equipment}: 장비 경고 없음")
        else:
            for m in mets:
                row = next((p for p in crit["equipment_check_final"][m]["per_equipment"]
                            if p["equipment"] == equipment), None)
                if row:
                    items.append(f"{METRIC_KO[m]}: {equipment} {EQUIP_WARN_P} 초과 비율 "
                                 f"{row['p95_exceed_count']}/{row['n']}장 = {row['p95_exceed_ratio']:.1%}, "
                                 "실데이터 equipment_check_final")
        return {"title": f"해당 장비의 {EQUIP_WARN_P} 초과 비율", "items": items}
    if d == "hold_borderline":
        return {"title": "B값과 보류 구간", "items": [
            f"{METRIC_KO[m]}: B {_fmt(result[m]['B'])}, 보류 하한 "
            f"{_fmt(crit[m]['final_threshold']['hold_band']['lower'])}, 상한 "
            f"{_fmt(crit[m]['final_threshold']['hold_band']['upper'])}" for m in mets]}
    if d == "hold_missing":
        return {"title": "결측 위치 번호", "items": [
            f"{METRIC_KO[m]}: " + ", ".join(str(i + 1) for i in np.flatnonzero(~np.isfinite(values[m])))
            for m in mets]}
    if d == "hold_measurement":
        return {"title": "튄 점의 위치와 |z|, 그 점을 뺀 B", "items": [
            f"{METRIC_KO[m]}: 위치 {result[m]['max_abs_z_position']}, |z| {_fmt(result[m]['max_abs_z'], 2)}, "
            f"그 점을 뺀 B {_fmt(result[m]['B_without_max'])}" for m in mets]}
    return {"title": "없음", "items": []}


def z_table(values: dict, crit: dict) -> pd.DataFrame:
    rows = []
    for m in METRICS:
        z = pc.z_scores(values[m], crit[m]["position_stats"])
        for i, v in enumerate(z):
            rows.append({"지표": METRIC_KO[m], "위치": i + 1, "z": float(v) if np.isfinite(v) else None,
                         "결측": not np.isfinite(values[m][i])})
    return pd.DataFrame(rows)


def decision_ko(decision) -> str:
    """판정 코드의 한국어 이름(화면 표시용). 모르는 코드는 그대로."""
    return DECISION_KO.get(decision, str(decision))


_CHECKPOINT_ID = re.compile(r"^(H\d+)\b")


def checkpoint_short(checkpoints) -> list[str]:
    """사람 확인 지점의 짧은 표기: 'H4 측정 오류/장비 문제 판단' → 'H4'. H 번호가 없으면 문장 그대로."""
    out = []
    for c in checkpoints or []:
        m = _CHECKPOINT_ID.match(str(c))
        out.append(m.group(1) if m else str(c))
    return out


def verdict_text(decision, checkpoints) -> str:
    """화면 2 맨 위 판정 표시: 한국어 이름 + 사람 확인 지점(예: '측정 오류 의심 보류 · H4'). 지점이 없으면 이름만."""
    short = checkpoint_short(checkpoints)
    return decision_ko(decision) + (" · " + ", ".join(short) if short else "")


def threshold_rows(result: dict, crit: dict) -> pd.DataFrame:
    rows = []
    for m in METRICS:
        ft = crit[m]["final_threshold"]
        d = result[m]["decision"]
        rows.append({"지표": METRIC_KO[m], "판정": decision_ko(d), "판정 코드": d, "B": result[m]["B"],
                     "확정 기준(로그 3σ UCL)": ft["ucl"], "보류 하한": ft["hold_band"]["lower"],
                     "보류 상한": ft["hold_band"]["upper"], "사용 점수": result[m]["n_points_used"]})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 화면 3: 에이전트 조사 기록 (runs/ 기록 재생, 검증기 직접 해 보기)
# ---------------------------------------------------------------------------
SUMMARY_SUFFIX = "_summary.json"
EVAL_RUN_PREFIX = "agent_eval_"
DEMO_RUN_PREFIX = "agent_" + se.DEMO_LABEL_PREFIX     # scripts/rewrite_live_demo.py 기록 (라벨 rewrite_demo_*)
DEFAULT_RUN_ID = "agent_eval_A1_20261209-144629"     # 9회 평가 A 첫 실행
BLOCKED_CASE_NAME = "validator_blocked_case_A.json"
RUN_KIND_DEV = "개발 실행"
RUN_KIND_EVAL = "평가 실행"
RUN_KIND_DEMO = "시연(주입)"
RUN_KIND_ORDER = (RUN_KIND_DEV, RUN_KIND_EVAL, RUN_KIND_DEMO)
RUN_KIND_HELP = (f"{RUN_KIND_EVAL}은 run_eval.py로 실행한 평가 기록(eval_*)입니다. "
                 f"{RUN_KIND_DEMO}은 scripts/rewrite_live_demo.py가 첫 보고서에 수치 오류를 일부러 넣어 "
                 "재작성 루프를 보인 기록(rewrite_demo_*)이며, 채점에 넣지 않습니다.")
DEMO_NOTICE = "시연 기록입니다. 첫 보고서의 수치 오류는 시연 스크립트가 일부러 넣은 것이며 에이전트가 만든 것이 아닙니다."
REPLAY_BADGE = "기록 재생"
REPLAY_NOTICE = "이 화면은 로컬에서 실행한 기록을 다시 보여 줍니다. 배포 앱에서 에이전트를 새로 실행하지 않습니다."
AGENT_SAMPLE_NOTE = ("조사 대상 웨이퍼와 도구 결과의 웨이퍼 값은 가상 샘플 데이터입니다. "
                     "판정 기준값은 실데이터로 정한 기준(criteria.json)입니다.")
LIVE_BADGE = "지금 실행"
LIVE_NOTICE = "이 부분은 기록 재생이 아니라 지금 실행됩니다"
TRY_HELP = ("판정과 used_values는 기록 그대로 두고 본문(report_text)만 바꿔, 이 기록의 도구 결과로 "
            "validate_report를 실행합니다.")
BLOCKED_CASE_BADGE = "의도적으로 만든 시연 사례"
BLOCKED_CASE_NOTICE = ("의도적으로 만든 시연 사례입니다. 에이전트가 쓴 보고서가 아니라, 검증을 통과한 기록의 "
                       "보고서 숫자 하나를 일부러 바꿔 검증기가 막는지 보입니다.")
OUTCOME_LEGACY = "기록 없음(재작성 루프 이전 기록)"
SOURCE_FINAL = "최종 보고서"
SOURCE_BLOCKED = "마지막 시도의 보고서(검증 차단. 담당자에게는 폴백 문구가 전달됨)"
SOURCE_LEGACY = "REPORT_JSON(재작성 루프 이전 기록)"
NONE_TEXT = "없음"
PRIORITY_KO = {"high": "높음(먼저 검토)", "normal": "보통"}
FINDING_KO = {   # 표시용 풀이. 태그와 쓰는 경우는 시스템 프롬프트의 findings 표를 따른다.
    "repeat_position": "같은 위치 반복 이탈",
    "conflicting_evidence": "도구 결과가 서로 다른 해석을 가리킴",
    "rising_trend": "이웃 웨이퍼에서 증가 추세",
    "single_outlier": "한 위치만 크게 튐",
    "edge_pattern": "이탈 위치가 가장자리 정의 위치에 모임(가상 샘플 설계 기준)",
    "equipment_warning_active": "장비 경고 켜짐",
    "insufficient_data": "판단할 근거 부족",
    "none": "해당 없음",
}
TOOL_TABLE_COLUMNS = ("순서", "시도", "도구", "고른 이유", "결과 요약")
MISMATCH_COLUMNS = ("종류", "보고서 값", "가장 가까운 도구 값(원래 값)", "도구", "설명")
NEAREST_PLACES = 4             # 설명 문장의 '가장 가까운 값'은 소수 넷째 자리로 반올림(표의 원래 값 칸은 그대로)
EXCERPT_MAX = 300              # 차단 사례 본문 일부: 바뀐 값이 든 줄이 이보다 길면 문장 경계에서 자른다
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")    # 숫자 안의 소수점(0.4776)은 문장 끝이 아님
_SPACE = re.compile(r"\s")


def run_kind(run_id: str) -> str:
    if run_id.startswith(EVAL_RUN_PREFIX):
        return RUN_KIND_EVAL
    if run_id.startswith(DEMO_RUN_PREFIX):
        return RUN_KIND_DEMO
    return RUN_KIND_DEV


def list_runs(runs_dir=None) -> list[dict]:
    """runs/*_summary.json 목록. 개발 실행, 평가 실행, 시연(주입) 순(각각 이름 순). 파일 내용은 읽지 않는다."""
    d = Path(runs_dir or RUNS_DIR)
    rows = [{"run_id": p.name[:-len(SUMMARY_SUFFIX)], "path": p} for p in d.glob("*" + SUMMARY_SUFFIX)]
    for r in rows:
        r["kind"] = run_kind(r["run_id"])
    return sorted(rows, key=lambda r: (RUN_KIND_ORDER.index(r["kind"]), r["run_id"]))


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~$:])")
SECTION_MARK = "■"
SECTION_TITLE_MAX = 60          # '■ 소제목: 내용'에서 콜론까지가 이보다 길면 소제목으로 보지 않는다
_SECTION_SPLIT = re.compile(r"(?m)^[ \t]*■[ \t]*")
_TITLE_END = re.compile(r":(?=\s|$)")    # 소제목 끝 콜론: 뒤가 공백이나 줄 끝(14:46, https:// 의 콜론은 아님)


def md_escape(text) -> str:
    """에이전트 문장 등을 st.markdown 에 그대로 보이게(마크다운·수식·이모지 기호를 이스케이프)."""
    return _MD_SPECIAL.sub(r"\\\1", str(text))


def report_sections(text: str) -> dict:
    """보고서 본문을 '■'로 시작하는 줄마다 나눈다. 문장은 바꾸지 않는다.
    반환: intro(첫 ■ 앞의 글), sections([{title, body}]). title 은 ■ 뒤 첫 줄에서
    공백·줄 끝이 뒤따르는 첫 콜론 앞 구절(없거나 길면 None). ■ 가 없으면 intro 에 본문 전체."""
    parts = _SECTION_SPLIT.split(text or "")
    sections = []
    for p in parts[1:]:
        p = p.strip()
        end = _TITLE_END.search(p.split("\n", 1)[0])
        i = end.start() if end else -1
        if 0 < i <= SECTION_TITLE_MAX:
            sections.append({"title": p[:i].strip(), "body": p[i + 1:].strip()})
        else:
            sections.append({"title": None, "body": p})
    return {"intro": parts[0].strip(), "sections": sections}


def outcome_color(outcome) -> str:
    """검증 결과 색: 통과(1차 통과, 재작성 후 통과)=초록, 최종 차단=빨강, 기록 없음 등=회색."""
    if outcome == ra.OUTCOME_BLOCKED:
        return "red"
    if isinstance(outcome, str) and "통과" in outcome:
        return "green"
    return "gray"


def run_count_text(runs: list[dict]) -> str:
    """종류별 기록 수: '개발 실행 4건 · 평가 실행 9건 · 시연(주입) 1건'. 0건인 종류도 보인다."""
    return " · ".join(f"{k} {sum(r['kind'] == k for r in runs)}건" for k in RUN_KIND_ORDER)


def runs_by_wafer(runs_dir=None) -> dict[str, list[dict]]:
    """웨이퍼 ID → 그 웨이퍼를 조사한 실행 기록(개발·평가·시연, list_runs 순서). summary 의 wafer_id 만 쓴다.
    읽지 못한 파일(쓰는 중 등)은 건너뛴다."""
    out: dict[str, list[dict]] = {}
    for r in list_runs(runs_dir):
        try:
            wid = load_run(r["path"]).get("wafer_id")
        except (OSError, ValueError):
            continue
        if wid:
            out.setdefault(str(wid), []).append(r)
    return out


def preferred_run(runs: list[dict]) -> str:
    """화면 2에서 화면 3으로 넘어갈 때 미리 고를 기록: 기본 기록이 있으면 그것, 없으면 첫 평가 실행, 없으면 첫 항목."""
    ids = [r["run_id"] for r in runs]
    if DEFAULT_RUN_ID in ids:
        return DEFAULT_RUN_ID
    evals = [r["run_id"] for r in runs if r["kind"] == RUN_KIND_EVAL]
    return evals[0] if evals else ids[0]


def run_option_label(run: dict) -> str:
    return f"{run['kind']} · {run['run_id']}"


def default_run_index(runs: list[dict]) -> int:
    """기본 선택: 9회 평가 A 첫 실행. 목록에 없으면 첫 항목."""
    ids = [r["run_id"] for r in runs]
    return ids.index(DEFAULT_RUN_ID) if DEFAULT_RUN_ID in ids else 0


def load_run(path) -> dict:
    """실행 요약 하나. 평가가 도는 중이면 쓰는 중인 파일일 수 있어, JSON 오류(ValueError)는 부른 쪽이 처리한다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("실행 요약이 JSON 객체가 아님")
    return data


def _time_text(s) -> str:
    try:
        return datetime.fromisoformat(s).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return str(s) if s else NONE_TEXT


def _duration_text(sec) -> str:
    if not isinstance(sec, (int, float)) or isinstance(sec, bool):
        return NONE_TEXT
    if sec < 60:
        return f"{sec:.1f}초"
    m, s = divmod(int(round(sec)), 60)
    return f"{m}분 {s}초"


def run_header(summary: dict, run_id: str) -> dict:
    attempts = summary.get("attempts") or []
    return {"run_id": run_id, "kind": run_kind(run_id), "wafer_id": summary.get("wafer_id"),
            "label": summary.get("label"), "run_at": _time_text(summary.get("run_at")),
            "duration": _duration_text(summary.get("duration_sec")),
            "validation_outcome": summary.get("validation_outcome") or OUTCOME_LEGACY,
            "attempt_count": len(attempts) or 1,
            "demo": demo_view(summary)}


def demo_view(summary: dict) -> dict | None:
    """시연(주입) 기록이면 기록에 적힌 note 와 주입 내용(원래 값 → 바꾼 값, 도구). 아니면 None."""
    inj = summary.get("injected")
    if not isinstance(inj, dict):
        return None
    change = (f"{inj.get('original_text_value')} → {inj.get('injected_text_value')} "
              f"(도구 {inj.get('tool')}, 시도 {inj.get('attempt', 1)})" if inj.get("applied") else
              f"주입하지 못함: {inj.get('reason') or NONE_TEXT}")
    return {"note": summary.get("note") or NONE_TEXT, "change": change}


def _value_text(x) -> str:
    return NONE_TEXT if x is None else str(x)


def _join(xs) -> str:
    xs = [str(x) for x in (xs or [])]
    return ", ".join(xs) if xs else NONE_TEXT


def _str_list(x) -> list[str]:
    return [str(v) for v in x] if isinstance(x, list) else []


def _metric_pair(d, fn) -> str:
    d = d if isinstance(d, dict) else {}
    return ", ".join(f"{METRIC_KO[m]} {fn(d.get(m))}" for m in METRICS)


def _repeat_text(xs) -> str:
    return _join(f"위치 {x.get('position')}({x.get('count')}장)" for x in (xs or []) if isinstance(x, dict))


def tool_result_summary(call: dict) -> str:
    """도구 결과 한 줄 요약(판정·위치·문서 위주). 값은 기록에 있는 그대로 옮기고 새로 계산하지 않는다."""
    r = call.get("result")
    if isinstance(r, dict) and "error" in r:
        return "오류: " + str(r["error"])[:200]
    if call.get("is_error"):
        return "오류: " + str(r)[:200]
    if not isinstance(r, dict):
        return "결과 없음" if r is None else "JSON이 아닌 결과: " + str(r)[:200]
    tool = call.get("tool")
    if tool == "get_judgement":
        return (f"웨이퍼 판정 {r.get('wafer_decision')} · "
                + _metric_pair(r.get("metrics"), lambda x: (x or {}).get("decision"))
                + f" · 사람 확인 {_join(r.get('human_checkpoints'))}"
                + f" · 장비 경고 {'있음' if r.get('equipment_warning') else '없음'}")
    if tool == "get_position_pattern":
        thr = r.get("z_outlier_threshold")
        head = f"|z| ≥ {thr:g} 위치: " if isinstance(thr, (int, float)) else "이탈 위치: "
        return (head + _metric_pair(r.get("outlier_positions"), _join)
                + f" · 두 지표 같은 위치 {_join(r.get('co_outlier_positions'))}"
                + " · 결측 위치: " + _metric_pair(r.get("missing_positions"), _join))
    if tool == "get_neighbor_trend":
        return (f"직전 웨이퍼 {r.get('n_previous_found')}장(요청 {r.get('n_requested')}) · 반복 이탈: "
                + _metric_pair(r.get("repeat_positions"), _repeat_text)
                + " · 연속 증가: " + _metric_pair(r.get("consecutive_rise_count"), _value_text))
    if tool == "get_equipment_profile":
        real = r.get("real_data_criteria") or {}
        syn = r.get("synthetic_sample") or {}
        counts = {k: v for k, v in (syn.get("wafer_decision_counts") or {}).items() if v}
        real_text = ("실데이터 장비 기록 없음" if not real.get("found")
                     else f"실데이터 장비 경고 {'있음' if real.get('warning') else '없음'}")
        return (f"{r.get('equipment')} · {real_text} · 가상 샘플 {syn.get('n_wafers')}장 판정: "
                + _join(f"{k} {v}" for k, v in counts.items()))
    if tool == "search_process_docs":
        docs = [d for d in (r.get("results") or []) if isinstance(d, dict)]
        return f"검색어 '{r.get('query')}' → " + _join(f"{d.get('doc_id')} {d.get('title')}" for d in docs)
    return "필드: " + _join(k for k in r if k not in ("tool", "reason"))


def attempt_text(n) -> str:
    n = n or 1
    return "1차" if n == 1 else f"{n}차(재작성 {n - 1}회째)"


def tool_call_rows(summary: dict) -> list[dict]:
    """도구 호출 표. 재작성 시도에서 부른 호출은 '시도'에 시도 번호가 나온다. 'result'는 원본 JSON(표에는 안 넣음)."""
    rows = []
    for c in summary.get("tool_calls") or []:
        rows.append({"순서": c.get("order"), "시도": attempt_text(c.get("attempt")),
                     "도구": c.get("tool") or "(허용 밖 명령)", "고른 이유": c.get("reason") or NONE_TEXT,
                     "결과 요약": tool_result_summary(c), "result": c.get("result")})
    return rows


def nearest_text(x) -> str:
    """설명 문장용 '가장 가까운 값': 소수 넷째 자리로 반올림(자릿수가 그 이하면 그대로). 숫자가 아니면 그대로."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return _value_text(x)
    d = Decimal(str(x))
    if not d.is_finite() or d.as_tuple().exponent >= -NEAREST_PLACES:
        return str(x)
    return str(d.quantize(Decimal(1).scaleb(-NEAREST_PLACES), rounding=ROUND_HALF_UP))


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def mismatch_sentence(m: dict) -> str:
    """불일치 설명 문장. 검증기의 detail 문자열을 쓰지 않고 필드(kind, text_value, nearest_tool_value, tool)로
    새로 만든다. 값 뒤에 조사를 붙이지 않도록 '항목 값: 설명' 형식으로 쓴다."""
    kind, tool = m.get("kind"), m.get("tool")
    text, near = _value_text(m.get("text_value")), m.get("nearest_tool_value")
    if kind == "report_number":
        head = f"보고서 숫자 {text}: 도구 결과(used_values)에 같은 값이 없습니다."
        if near is None:
            return head + " 비교할 used_values 값이 없습니다."
        return head + f" 가장 가까운 값은 {nearest_text(near)}" + (f"({tool})" if tool else "") + "입니다."
    if kind == "used_value":
        head = f"used_values 값 {text}: "
        if not _is_number(m.get("text_value")):
            return head + "숫자가 아닙니다."
        if not tool:
            return head + "출처 도구가 적혀 있지 않습니다."
        if near is None:
            return head + f"{tool} 결과에서 비교할 숫자를 찾지 못했습니다(호출하지 않았거나 결과에 숫자가 없음)."
        return head + f"{tool} 결과에 같은 값이 없습니다. 가장 가까운 값은 {nearest_text(near)}입니다."
    if kind == "judgement":
        if near is None:
            return f"보고서 판정 {text}: get_judgement 결과가 없어 판정을 대조할 수 없습니다."
        return f"보고서 판정 {text}: get_judgement 판정({near})과 다릅니다."
    return f"{_value_text(kind)} {text}: 도구 결과와 맞지 않습니다."


def mismatch_rows(mismatches) -> list[dict]:
    """검증 불일치를 표 행으로: 종류, 보고서 값, 가장 가까운 도구 값(원래 값), 도구, 설명(필드로 만든 문장)."""
    return [{"종류": ra.MISMATCH_KIND_KO.get(m.get("kind"), str(m.get("kind"))),
             "보고서 값": _value_text(m.get("text_value")),
             "가장 가까운 도구 값(원래 값)": _value_text(m.get("nearest_tool_value")),
             "도구": _value_text(m.get("tool")), "설명": mismatch_sentence(m)}
            for m in (mismatches or []) if isinstance(m, dict)]


def attempt_row(a: dict) -> dict:
    v = a.get("validation") or {}
    return {"attempt": a.get("attempt"), "kind": "첫 시도" if a.get("kind") == "first" else "재작성",
            "passed": bool(v.get("passed")), "mismatches": mismatch_rows(v.get("mismatches")),
            "parse_error": a.get("report_parse_error"),
            "tools_added": [t.get("tool") for t in (a.get("tool_calls_added") or [])]}


def report_view(summary: dict) -> dict:
    """화면 3 '최종 보고서'. 최종 차단이면 담당자에게 간 폴백 문구와 함께 마지막 시도의 보고서를 보인다."""
    outcome = summary.get("validation_outcome")
    attempts = summary.get("attempts") or []
    blocked = outcome == ra.OUTCOME_BLOCKED
    if blocked:
        report = attempts[-1].get("report_json") if attempts else summary.get("report_json")
        source = SOURCE_BLOCKED
    elif "final_report" in summary:
        report, source = summary.get("final_report"), SOURCE_FINAL
    else:
        report, source = summary.get("report_json"), SOURCE_LEGACY
    report = report if isinstance(report, dict) else None
    rep = report or {}
    jc = ra.judgement_check(summary.get("tool_calls") or [], report, summary.get("wafer_id"))
    findings = rep.get("findings") if isinstance(rep.get("findings"), list) else []
    priority = rep.get("review_priority")
    return {
        "report": report, "source": source, "blocked": blocked,
        "final_text": summary.get("final_report") if blocked else None,
        "parse_error": summary.get("report_parse_error"),
        "validation_outcome": outcome,
        "judgement": {"tool": jc["get_judgement"], "call_order": jc["get_judgement_call_order"],
                      "report": jc["report_json"], "same": jc["judgement_unchanged"]},
        "findings": [(str(f), FINDING_KO.get(f, "허용 목록에 없는 태그")) for f in findings],
        "review_priority": PRIORITY_KO.get(priority, _value_text(priority)),
        "cause_candidates": _str_list(rep.get("cause_candidates")),
        "citations": _str_list(rep.get("citations")),
        "report_text": rep.get("report_text") if isinstance(rep.get("report_text"), str) else "",
        "attempts": [attempt_row(a) for a in attempts],
    }


def try_validator(summary: dict, report_text: str) -> dict:
    """'검증기 직접 해 보기': 화면의 보고서에서 본문만 바꿔 이 기록의 도구 결과로 validate_report 를 지금 실행한다."""
    base = report_view(summary)["report"]
    if base is None:
        raise ValueError("이 기록에는 해석된 REPORT_JSON이 없어 검증할 수 없음")
    res = vr.validate_report({**base, "report_text": report_text}, summary.get("tool_calls") or [])
    return {"passed": bool(res["passed"]), "mismatches": mismatch_rows(res["mismatches"]),
            "fallback": None if res["passed"] else vr.FALLBACK_MESSAGE, "report_text": report_text}


def load_blocked_case(runs_dir=None) -> dict | None:
    p = Path(runs_dir or RUNS_DIR) / BLOCKED_CASE_NAME
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _first_space(text: str, a: int, b: int) -> int:
    m = _SPACE.search(text, a, b)
    return m.start() if m else -1


def _last_space(text: str, a: int, b: int) -> int:
    found = -1
    for m in _SPACE.finditer(text, a, b):
        found = m.start()
    return found


def _sentence_span(text: str, ls: int, le: int, start: int, end: int, max_len: int) -> tuple[int, int]:
    """줄 [ls, le) 안에서 바뀐 값이 든 문장부터, 길이가 max_len을 넘지 않는 동안 앞뒤 문장을 하나씩 붙인다."""
    cuts = sorted({ls, le, *(m.end() for m in _SENTENCE_END.finditer(text, ls, le))})
    k = max(i for i in range(len(cuts) - 1) if cuts[i] <= start)

    def span(lo, hi):
        a, b = cuts[lo], cuts[hi + 1]
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        return a, b

    def fits(lo, hi):
        a, b = span(lo, hi)
        return b - a <= max_len

    lo = hi = k
    last = len(cuts) - 2                        # 마지막 문장 번호
    while True:
        grown = False
        if lo > 0 and fits(lo - 1, hi):
            lo, grown = lo - 1, True
        if hi < last and fits(lo, hi + 1):
            hi, grown = hi + 1, True
        if not grown:
            return span(lo, hi)


def _word_span(text: str, s: int, e: int, start: int, end: int, max_len: int) -> tuple[int, int]:
    """한 문장도 max_len보다 길면 바뀐 값 앞뒤로 공백(단어 경계)에서 자른다."""
    room = max(0, max_len - (end - start)) // 2
    a, b = max(s, start - room), min(e, end + room)
    if a > s:
        j = _first_space(text, a, start)
        j = j if j >= 0 else _last_space(text, s, a)
        a = j + 1 if j >= 0 else s
    if b < e:
        j = _last_space(text, end, b)
        j = j if j >= 0 else _first_space(text, b, e)
        b = j if j >= 0 else e
    return a, b


def line_excerpt(text: str, start: int, end: int, max_len: int = EXCERPT_MAX) -> dict:
    """text[start:end](바뀐 값)가 든 줄을 줄 처음부터 끝까지. 줄이 max_len보다 길면 값 앞뒤의 문장 경계
    (마침표·줄바꿈)에서 자르고, 한 문장도 길면 공백에서 자른다. 단어 중간에서 자르지 않는다.
    반환: before, value, after(이어 붙이면 보이는 본문 일부), cut_start, cut_end(줄 처음·끝에서 잘렸는지)."""
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    le = len(text) if le < 0 else le
    s, e = ls, le
    if e - s > max_len:
        s, e = _sentence_span(text, ls, le, start, end, max_len)
    if e - s > max_len:
        s, e = _word_span(text, s, e, start, end, max_len)
    return {"before": text[s:start], "value": text[start:end], "after": text[end:e],
            "cut_start": s > ls, "cut_end": e < le}


def excerpt_plain(ex: dict) -> str:
    return ("… " if ex["cut_start"] else "") + ex["before"] + ex["value"] + ex["after"] + (" …" if ex["cut_end"] else "")


def excerpt_html(ex: dict) -> str:
    """st.html 용. 본문은 모두 HTML 이스케이프하고, 바뀐 값만 <b>로 굵게 한다."""
    e = html.escape
    return ("<div>" + ("… " if ex["cut_start"] else "") + e(ex["before"]) + "<b>" + e(ex["value"]) + "</b>"
            + e(ex["after"]) + (" …" if ex["cut_end"] else "") + "</div>")


def _stored_excerpt(stored, value) -> dict | None:
    """바탕 기록을 읽지 못했을 때: 사례 파일의 본문 일부(글자 수로 자른 창)를 단어 경계까지 줄여 쓴다."""
    if not isinstance(stored, str) or not value or value not in stored:
        return None
    i = stored.find(value)
    end = i + len(value)
    ex = line_excerpt(stored, i, end)
    if not ex["cut_start"] and "\n" not in stored[:i]:          # 창의 처음은 줄 처음인지 알 수 없다
        j = _first_space(ex["before"], 0, len(ex["before"]))
        ex["before"], ex["cut_start"] = (ex["before"][j + 1:] if j >= 0 else ""), True
    if not ex["cut_end"] and "\n" not in stored[end:]:          # 창의 끝도 마찬가지
        j = _last_space(ex["after"], 0, len(ex["after"]))
        ex["after"], ex["cut_end"] = (ex["after"][:j] if j >= 0 else ""), True
    return ex


def _base_report_text(case: dict, runs_dir) -> str | None:
    """사례의 바탕 기록 요약에서 make_blocked_case 가 쓴 보고서 본문(report_json.report_text)."""
    name = case.get("source_summary") or (f"{case.get('base_run')}{SUMMARY_SUFFIX}" if case.get("base_run") else None)
    if not name:
        return None
    try:
        summary = load_run(Path(runs_dir or RUNS_DIR) / Path(str(name)).name)
    except (OSError, ValueError):
        return None
    rep = summary.get("report_json")
    text = rep.get("report_text") if isinstance(rep, dict) else None
    return text if isinstance(text, str) else report_view(summary)["report_text"] or None


def blocked_excerpts(case: dict, runs_dir=None) -> dict:
    """바꾸기 전·후 본문 일부. 바탕 기록 본문에서 바뀐 값이 든 줄을 다시 잘라 보이고, 바탕 기록을 읽지 못하거나
    위치가 맞지 않으면 사례 파일의 본문 일부를 단어 경계까지 줄여 쓴다(source 가 'case_file')."""
    inj = case.get("injected_change") or {}
    old, new, off = inj.get("original_text_value"), inj.get("injected_text_value"), inj.get("report_text_offset")
    text = _base_report_text(case, runs_dir)
    if (isinstance(text, str) and isinstance(old, str) and isinstance(new, str) and isinstance(off, int)
            and text[off:off + len(old)] == old):
        after_text = text[:off] + new + text[off + len(old):]
        return {"before": line_excerpt(text, off, off + len(old)),
                "after": line_excerpt(after_text, off, off + len(new)), "source": "base_run"}
    return {"before": _stored_excerpt(inj.get("excerpt_before"), old),
            "after": _stored_excerpt(inj.get("excerpt_after"), new), "source": "case_file"}


def blocked_case_view(case: dict, runs_dir=None) -> dict:
    """차단 시연 사례: 바꾼 값(원래 값 → 바꾼 값)과 차단 결과. 파일에 적힌 내용을 옮기고, 본문 일부만
    바탕 기록에서 바뀐 값이 든 줄로 다시 자른다."""
    changes = [{"원래 값 → 바꾼 값": f"{c.get('original_text_value')} → {c.get('written_value')}",
                "도구": _value_text(c.get("tool")), "호출 순서": _value_text(c.get("call_order")),
                "도구 결과 필드": _value_text(c.get("field_path")), "도구 값": _value_text(c.get("original_value"))}
               for c in (case.get("changes") or [])]
    ex = blocked_excerpts(case, runs_dir)
    return {"note": case.get("note"), "base_run": case.get("base_run"), "wafer_id": case.get("wafer_id"),
            "created_at": _time_text(case.get("created_at")), "changes": changes,
            "excerpt_before": ex["before"], "excerpt_after": ex["after"], "excerpt_source": ex["source"],
            "original_passed": bool((case.get("original_result") or {}).get("passed")),
            "blocked": bool(case.get("blocked")),
            "mismatches": mismatch_rows((case.get("blocked_result") or {}).get("mismatches")),
            "fallback": case.get("fallback_message")}
