"""앱 표시용 데이터 구성 (Streamlit 비의존, 테스트 가능).

- 판정은 pvd_core.judge_with_rule_check (→ judge_wafer) 결과만 쓴다. 판정 로직을 다시 구현하지 않는다.
- 입력: samples/sample_wafers_SYNTHETIC.csv (pvd_core.load_sample), outputs/criteria.json. data/ 는 읽지 않는다.
- 정답 파일(samples/sample_truth_SYNTHETIC.csv)은 데모 선택(demo_targets)과 채점(sample_scorecard)에서만 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import pvd_core as pc

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "samples" / "sample_wafers_SYNTHETIC.csv"
TRUTH_PATH = ROOT / "samples" / "sample_truth_SYNTHETIC.csv"
CRITERIA_PATH = ROOT / "outputs" / "criteria.json"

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
DEMO_BUTTONS = (("기준 초과", "anomaly_edge"), ("경계", "borderline"),
                ("결측", "missing_fail"), ("측정 오류 의심", "measurement_suspect"))

REAL_LABEL = "실데이터 기준 (Zenodo PVD AlCu, 5,208장)"
REAL_TEXT = ("실데이터에서는 자동 이상 판정이 0장이었고, 사람에게 넘긴 건은 경계 보류와 측정 오류 의심이 중심이었습니다. "
             "이 영역은 자동 경보 성능이 아니라, 경보 수와 사람 검토 부담을 보여 줍니다.")
REAL_FOOTNOTE = "정답 라벨이 없는 실데이터에서의 비교입니다."
WHY_TEXT = {
    "a_only": "정규 가정 한계 안에서는 경보였지만 로그정규 기준으로는 평소 범위 안",
    "both": "기준 근처(경계)이거나 한 점 이탈",
    "b_only": "웨이퍼 전체 편차는 평범하지만 한 점만 크게 튐 (일반 3σ로는 안 보임)",
}
SAMPLE_LABEL = "규칙 로직 단위 테스트 (가상 샘플 200장, 실데이터 분포 반영)"
SAMPLE_TEXT = ("이상(anomaly) 케이스는 시연을 위해 만든 합성 케이스입니다. 이 영역의 수치는 판정 규칙이 설계대로 "
               "작동하는지 확인한 건수이며, 실제 공정에서 이상을 얼마나 잘 찾는지를 뜻하지 않습니다.")
PENDING_TEXT = "보고서 수치 일치율(validate_report), 근거 인용 정확도: 12/11~12/12 연결 예정"
SCORING_STOPPED = "규칙 불일치로 채점 중단"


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
        "triage_note": tr["note"],
        "crosstab": pd.DataFrame(
            {"우리 규칙: 사람에게 감": [both, b_only], "우리 규칙: 정상": [a_only, neither]},
            index=["일반 3σ 경보 O", "일반 3σ 경보 X"]),
        "why": pd.DataFrame({
            "구분": ["일반 3σ만 검토 대상", "둘 다 검토 대상", "우리 규칙만 검토 대상"],
            "웨이퍼 수": [a_only, both, b_only],
            "설명": [WHY_TEXT["a_only"], WHY_TEXT["both"], WHY_TEXT["b_only"]],
        }),
    }


def sample_scorecard(wafers: pd.DataFrame, results: list, truth: pd.DataFrame, check: dict) -> dict | None:
    """영역 B: 정답 파일로 채점. 규칙 지문 불일치면 채점하지 않고 None."""
    if not check["match"]:
        return None
    case = wafers["wafer_id"].map(truth.set_index("wafer_id")["case_type"])
    dec = pd.Series([r["wafer_decision"] for r in results], index=wafers.index)
    rows = []
    for c, exp in EXPECTED_DECISION.items():
        sel = case == c
        n = int(sel.sum())
        k = int((dec[sel] == exp).sum())
        rows.append({"케이스": c, "기대 판정": exp, "결과": match_text(k, n)})
    hold_sel = case.isin(HOLD_TARGET_CASES)
    n_hold = int(hold_sel.sum())
    held = int(dec[hold_sel].isin(pc.HOLD_DECISIONS).sum())
    wrong_anomaly = int((dec[hold_sel] == "anomaly").sum())
    return {"per_case": pd.DataFrame(rows), "n_hold_targets": n_hold, "held": held,
            "held_text": match_text(held, n_hold), "hold_as_anomaly": wrong_anomaly}


def match_text(k: int, n: int) -> str:
    """영역 B 표기: 비율(%) 대신 건수."""
    return f"{k}/{n}건 일치"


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
        return f"결측 {r['n_missing']}점 (기준: {pc.JUDGE_MISSING_HOLD}점 이상이면 보류)"
    if d == "hold_measurement":
        return (f"최대 |z| {_fmt(r['max_abs_z'], 2)} (위치 {r['max_abs_z_position']}) ≥ {pc.JUDGE_Z_OUTLIER:g} 이고, "
                f"그 점을 뺀 B {_fmt(r['B_without_max'])} < 보류 하한 {_fmt(band['lower'])}")
    if d == "anomaly":
        return f"B {_fmt(r['B'])} > 보류 상한 {_fmt(band['upper'])}"
    if d == "hold_borderline":
        return f"B {_fmt(r['B'])} 가 보류 구간 [{_fmt(band['lower'])}, {_fmt(band['upper'])}] 안"
    text = f"B {_fmt(r['B'])} < 보류 하한 {_fmt(band['lower'])}"
    return text + (f" ({r['note']})" if r.get("note") else "")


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
                    items.append(f"{METRIC_KO[m]}: {equipment} P95 초과 비율 {row['p95_exceed_count']}/{row['n']}장 "
                                 f"= {row['p95_exceed_ratio']:.1%} (실데이터 equipment_check_final)")
        return {"title": "해당 장비의 P95 초과 비율", "items": items}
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


def threshold_rows(result: dict, crit: dict) -> pd.DataFrame:
    rows = []
    for m in METRICS:
        ft = crit[m]["final_threshold"]
        rows.append({"지표": METRIC_KO[m], "판정": result[m]["decision"], "B": result[m]["B"],
                     "확정 기준(로그 3σ UCL)": ft["ucl"], "보류 하한": ft["hold_band"]["lower"],
                     "보류 상한": ft["hold_band"]["upper"], "사용 점수": result[m]["n_points_used"]})
    return pd.DataFrame(rows)
