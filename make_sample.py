"""데모 입력용 가상 샘플 웨이퍼 생성 (SYNTHETIC).

python make_sample.py [--criteria outputs/criteria.json] [--out samples] [--seed 42]

- 입력은 outputs/criteria.json 뿐이다. 실데이터(data/)는 읽지도 쓰지도 않는다.
- 출력: <out>/sample_wafers_SYNTHETIC.csv, <out>/sample_truth_SYNTHETIC.csv, <out>/README.md
- 실데이터 분포(위치별 평균·표준편차, 지표 B 로그 분포, 보류 구간)를 반영한 가상 데이터다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import pvd_core as pc

# ---------------------------------------------------------------------------
# 생성 규칙 상수 (결과를 보고 바꾸지 말 것)
# ---------------------------------------------------------------------------
SEED = 42
N_TOTAL = 200
# (case_type, affected_metric, 장수, 결측 점 수)
CASE_PLAN = [
    ("normal", "none", 173, 0),
    ("anomaly_edge", "thickness", 4, 0),
    ("anomaly_edge", "both", 6, 0),
    ("borderline", "thickness", 3, 0),
    ("borderline", "resistance", 3, 0),
    ("measurement_suspect", "thickness", 2, 0),
    ("measurement_suspect", "resistance", 2, 0),
    ("missing_ok", "both", 4, 2),
    ("missing_fail", "both", 2, 3),
    ("missing_fail", "both", 1, 4),
]
COMMON_SD = 0.5                  # 웨이퍼 공통 성분 c ~ N(0, 0.5²), 17점 z에 똑같이 더함
NORMAL_MAX_ABS_Z = pc.JUDGE_Z_OUTLIER   # normal·borderline: 최대 |z| < 4
SPIKE_Z = 6.0                    # measurement_suspect: 한 점의 z를 ±6으로
ANOMALY_FACTOR = 1.2             # anomaly_edge: B ≥ hold_band.upper × 1.2
EDGE_POSITIONS = (13, 14, 15, 16, 17)   # anomaly_edge 이동 위치 (1부터)
SHIFT_STEP = 0.05                # anomaly_edge 이동량 증가 폭
MAX_SHIFT_STEPS = 10000
MAX_RETRY = 100                  # 조건 불충족 시 웨이퍼 재생성 최대 횟수
EQUIPMENTS = [f"equipment_{i}" for i in range(1, 17)]
ANOMALY_FIXED_EQUIP = ["equipment_15"] * 4 + ["equipment_12", "equipment_14"]
RUNSTART_ORIGIN = "2026-12-01 00:00:00"
RUNSTART_INTERVAL_MIN = 30

METRICS = ("thickness", "resistance")
T_COLS = [f"RAW_VALUE_t_{i}" for i in range(1, pc.N_POINTS + 1)]
R_COLS = [f"RAW_VALUE_r_{i}" for i in range(1, pc.N_POINTS + 1)]
COLS = {"thickness": T_COLS, "resistance": R_COLS}

WAFERS_NAME = "sample_wafers_SYNTHETIC.csv"
TRUTH_NAME = "sample_truth_SYNTHETIC.csv"


class GenerationError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 입력
# ---------------------------------------------------------------------------
def load_criteria(path) -> dict:
    path = Path(path)
    if not path.exists():
        raise GenerationError(f"{path} 없음")
    crit = json.loads(path.read_text(encoding="utf-8"))
    missing = []
    for m in METRICS:
        t = crit.get(m, {})
        ps = t.get("position_stats", {})
        ft = t.get("final_threshold", {})
        hb = ft.get("hold_band", {})
        for k in ("mean", "std"):
            if k not in ps:
                missing.append(f"{m}.position_stats.{k}")
        for k in ("log_mean", "log_std", "ucl"):
            if k not in ft:
                missing.append(f"{m}.final_threshold.{k}")
        for k in ("lower", "upper"):
            if k not in hb:
                missing.append(f"{m}.final_threshold.hold_band.{k}")
        if "warning_equipment" not in crit.get("equipment_check_final", {}).get(m, {}):
            missing.append(f"equipment_check_final.{m}.warning_equipment")
    if missing:
        raise GenerationError("criteria.json 에 필요한 값 없음: " + ", ".join(missing))
    return crit


def metric_params(crit: dict, m: str) -> dict:
    t = crit[m]
    ft = t["final_threshold"]
    return {
        "mean": np.asarray(t["position_stats"]["mean"], float),
        "std": np.asarray(t["position_stats"]["std"], float),
        "log_mean": float(ft["log_mean"]),
        "log_std": float(ft["log_std"]),
        "lower": float(ft["hold_band"]["lower"]),
        "upper": float(ft["hold_band"]["upper"]),
    }


def warned_equipment(crit: dict) -> set:
    out = set()
    for m in METRICS:
        out.update(crit["equipment_check_final"][m]["warning_equipment"])
    return out


# ---------------------------------------------------------------------------
# z 생성
# ---------------------------------------------------------------------------
def _sd(z) -> float:
    return float(np.std(z, ddof=1))   # uniformity_rel 과 같은 ddof=1


def base_z(rng, target_b: float) -> np.ndarray:
    """표준정규 17개 → 평균 0 → 표준편차(ddof=1)가 target_b 가 되도록 배율 → 공통 성분 c 더함."""
    e = rng.standard_normal(pc.N_POINTS)
    e = e - e.mean()
    e = e * (target_b / _sd(e))
    c = rng.normal(0.0, COMMON_SD)
    return e + c


def sample_normal_b(rng, p) -> float:
    for _ in range(100000):
        b = float(np.exp(rng.normal(p["log_mean"], p["log_std"])))
        if b < p["lower"]:
            return b
    raise GenerationError("normal 목표 B 추출 실패")


def make_metric(rng, kind: str, p: dict) -> dict:
    """kind: normal | borderline | anomaly | measurement. z, 목표 B, 스파이크 위치를 반환."""
    spike = None
    if kind == "borderline":
        target = float(rng.uniform(p["lower"], p["upper"]))
        z = base_z(rng, target)
    else:
        target = sample_normal_b(rng, p)
        z = base_z(rng, target)
    base = z.copy()
    if kind == "anomaly":
        sign = float(rng.choice([-1.0, 1.0]))
        idx = np.asarray(EDGE_POSITIONS) - 1
        for step in range(MAX_SHIFT_STEPS):
            shifted = z.copy()
            shifted[idx] += sign * SHIFT_STEP * step
            if _sd(shifted) >= ANOMALY_FACTOR * p["upper"]:
                break
        else:
            raise GenerationError("anomaly 이동량 탐색 실패")
        z = shifted
        target = _sd(z)
    elif kind == "measurement":
        spike = int(rng.integers(pc.N_POINTS))
        z = z.copy()
        z[spike] = float(rng.choice([-1.0, 1.0])) * SPIKE_Z
    return {"z": z, "base_z": base, "target": target, "spike": spike}


def to_values(z, p) -> np.ndarray:
    return p["mean"] + p["std"] * z


# ---------------------------------------------------------------------------
# 재계산 검증 (pvd_core 의 지표 B 함수와 judge_wafer 사용)
# ---------------------------------------------------------------------------
def recompute_b(values, m: str, crit: dict, drop_pos=None) -> float:
    x = np.asarray(values, float).copy()
    if drop_pos is not None:
        x[drop_pos] = np.nan
    X = pd.DataFrame([x], columns=COLS[m])
    return float(pc.uniformity_rel_fixed(X, crit[m]["position_stats"]).iloc[0])


def check_metric(kind, info, values, base_values, m, crit, p, judged) -> str | None:
    """조건을 만족하면 None, 아니면 실패 사유."""
    B = recompute_b(values, m, crit)
    maxz = judged["max_abs_z"]
    if kind in ("normal", "missing_ok"):
        if not (B < p["lower"]):
            return f"{m} normal B={B} ≥ lower"
        if not (maxz < NORMAL_MAX_ABS_Z):
            return f"{m} normal 최대|z|={maxz} ≥ {NORMAL_MAX_ABS_Z}"
    elif kind == "missing_fail":
        if not np.isnan(B):
            return f"{m} missing_fail 인데 B 계산됨"
        base_judged = pc.judge_metric(base_values, crit[m])
        if not (recompute_b(base_values, m, crit) < p["lower"] and base_judged["max_abs_z"] < NORMAL_MAX_ABS_Z):
            return f"{m} missing_fail 의 결측 전 normal 조건 불충족"
    elif kind == "borderline":
        if not (p["lower"] < B < p["upper"]):
            return f"{m} borderline B={B} 가 hold_band 밖"
        if not (maxz < NORMAL_MAX_ABS_Z):
            return f"{m} borderline 최대|z|={maxz} ≥ {NORMAL_MAX_ABS_Z}"
    elif kind == "anomaly":
        if not (B >= ANOMALY_FACTOR * p["upper"]):
            return f"{m} anomaly B={B} < upper×{ANOMALY_FACTOR}"
        b_wo = recompute_b(values, m, crit, drop_pos=judged["max_abs_z_position"] - 1)
        if not (b_wo > p["upper"]):
            return f"{m} anomaly 최대|z| 점 제외 B={b_wo} ≤ upper"
    elif kind == "measurement":
        s = info["spike"]
        if judged["max_abs_z_position"] != s + 1:
            return f"{m} measurement 최대|z| 위치가 스파이크 위치와 다름"
        b_wo = recompute_b(values, m, crit, drop_pos=s)
        if not (b_wo < p["lower"]):
            return f"{m} measurement 스파이크 제외 B={b_wo} ≥ lower"
        rest = np.asarray(values, float).copy()
        rest[s] = np.nan
        if not (pc.judge_metric(rest, crit[m])["max_abs_z"] < NORMAL_MAX_ABS_Z):
            return f"{m} measurement 스파이크 외 점의 최대|z| ≥ {NORMAL_MAX_ABS_Z}"
    return None


def kinds_for(case_type: str, affected: str) -> dict:
    special = {"anomaly_edge": "anomaly", "borderline": "borderline",
               "measurement_suspect": "measurement"}.get(case_type)
    out = {}
    for m in METRICS:
        if case_type in ("missing_ok", "missing_fail"):
            out[m] = case_type
        elif special and affected in (m, "both"):
            out[m] = special
        else:
            out[m] = "normal"
    return out


def make_wafer(rng, case_type, affected, n_missing, crit, params) -> dict:
    kinds = kinds_for(case_type, affected)
    last = None
    for attempt in range(1, MAX_RETRY + 1):
        infos, values, base_values = {}, {}, {}
        for m in METRICS:
            gen_kind = kinds[m] if kinds[m] in ("anomaly", "borderline", "measurement") else "normal"
            infos[m] = make_metric(rng, gen_kind, params[m])
            values[m] = to_values(infos[m]["z"], params[m])
            base_values[m] = to_values(infos[m]["base_z"], params[m])
        missing_pos = None
        if n_missing:
            missing_pos = np.sort(rng.choice(pc.N_POINTS, size=n_missing, replace=False))
            for m in METRICS:
                values[m] = values[m].copy()
                values[m][missing_pos] = np.nan
        judged = pc.judge_wafer(values["thickness"], values["resistance"], crit)
        reasons = [r for m in METRICS
                   if (r := check_metric(kinds[m], infos[m], values[m], base_values[m], m, crit,
                                         params[m], judged[m])) is not None]
        if not reasons:
            spike = next((infos[m]["spike"] for m in METRICS if infos[m]["spike"] is not None), None)
            return {
                "case_type": case_type, "affected_metric": affected, "attempts": attempt,
                "values": values,
                "target_B_thickness": infos["thickness"]["target"],
                "target_B_resistance": infos["resistance"]["target"],
                "spike_position": None if spike is None else spike + 1,
                "missing_positions": None if missing_pos is None else "|".join(str(i + 1) for i in missing_pos),
            }
        last = reasons
    raise GenerationError(f"{case_type}/{affected}: {MAX_RETRY}회 재생성 후에도 조건 불충족 — {last}")


# ---------------------------------------------------------------------------
# 전체 생성
# ---------------------------------------------------------------------------
def generate(crit: dict, seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    assert sum(n for _, _, n, _ in CASE_PLAN) == N_TOTAL
    rng = np.random.default_rng(seed)
    params = {m: metric_params(crit, m) for m in METRICS}
    warned = warned_equipment(crit)
    for e in ANOMALY_FIXED_EQUIP:
        if e not in warned:
            raise GenerationError(f"{e} 가 equipment_check_final 경고 대상이 아님")
    not_warned = [e for e in EQUIPMENTS if e not in warned]

    wafers = []
    for case_type, affected, n, n_missing in CASE_PLAN:
        for _ in range(n):
            wafers.append(make_wafer(rng, case_type, affected, n_missing, crit, params))

    anomaly_idx = [i for i, w in enumerate(wafers) if w["case_type"] == "anomaly_edge"]
    order = rng.permutation(len(anomaly_idx))
    for k, j in enumerate(order):
        i = anomaly_idx[j]
        if k < len(ANOMALY_FIXED_EQUIP):
            wafers[i]["equipment"] = ANOMALY_FIXED_EQUIP[k]
        else:
            wafers[i]["equipment"] = str(rng.choice(not_warned))
    for w in wafers:
        if "equipment" not in w:
            w["equipment"] = str(rng.choice(EQUIPMENTS))

    perm = rng.permutation(len(wafers))
    t0 = pd.Timestamp(RUNSTART_ORIGIN)
    rows, truth = [], []
    for k, i in enumerate(perm):
        w = wafers[i]
        wid = f"S{k + 1:04d}"
        row = {"wafer_id": wid, "equipment": w["equipment"],
               "runstart": (t0 + pd.Timedelta(minutes=RUNSTART_INTERVAL_MIN * k)).strftime("%Y-%m-%d %H:%M:%S")}
        row.update(dict(zip(T_COLS, w["values"]["thickness"])))
        row.update(dict(zip(R_COLS, w["values"]["resistance"])))
        row["is_synthetic"] = True
        rows.append(row)
        truth.append({"wafer_id": wid, "case_type": w["case_type"], "affected_metric": w["affected_metric"],
                      "target_B_thickness": w["target_B_thickness"],
                      "target_B_resistance": w["target_B_resistance"],
                      "spike_position": w["spike_position"], "missing_positions": w["missing_positions"]})
    stats = {"attempts_total": int(sum(w["attempts"] for w in wafers)),
             "attempts_max": int(max(w["attempts"] for w in wafers))}
    wafers_df = pd.DataFrame(rows)
    truth_df = pd.DataFrame(truth)
    truth_df["spike_position"] = truth_df["spike_position"].astype("Int64")
    return wafers_df, truth_df, stats


def readme_text(crit: dict, seed: int) -> str:
    p = {m: metric_params(crit, m) for m in METRICS}
    plan_lines = [f"  - {c} / 적용 지표 {a}: {n}장" + (f" (결측 {k}점)" if k else "") for c, a, n, k in CASE_PLAN]
    lines = [
        "# 가상 샘플 데이터 (SYNTHETIC)",
        "",
        "**실데이터 분포를 반영한 가상 데이터**다. 실제 공정에서 측정한 웨이퍼가 아니다. "
        "데모 입력 전용이며, 이 데이터로 얻은 결과를 실데이터 결과처럼 표현하지 않는다.",
        "",
        "**결측 케이스는 실데이터에 없는 설계 시나리오(실데이터 17점 결측률 0)**다.",
        "",
        "## 파일",
        "",
        f"- `{WAFERS_NAME}`: 에이전트 입력. wafer_id, equipment, runstart, RAW_VALUE_t_1~17, RAW_VALUE_r_1~17, "
        "is_synthetic(True). 표준 CSV(쉼표 구분, UTF-8, 제목 줄 없음). `pvd_core.load_sample`로 읽는다.",
        f"- `{TRUTH_NAME}`: 채점 전용 정답. 에이전트에 주지 않는다. case_type, affected_metric, "
        "target_B_thickness, target_B_resistance, spike_position(1부터), missing_positions(1부터, `|` 구분).",
        "",
        "## 실데이터에서 가져온 통계 (outputs/criteria.json)",
        "",
        "- 두께·면저항 각각 위치별 학습 구간 평균·표준편차(`position_stats`): z를 원래 값으로 되돌릴 때 사용",
        "- 지표 B 로그 분포(`final_threshold.log_mean`, `log_std`): normal 목표 B 추출",
        "- 보류 구간(`final_threshold.hold_band.lower`, `upper`): 케이스 경계",
        "- 장비별 경고 대상(`equipment_check_final.*.warning_equipment`): anomaly_edge 장비 배정",
        "",
        "| 지표 | log_mean | log_std | hold_band.lower | hold_band.upper |",
        "|---|---|---|---|---|",
    ]
    for m in METRICS:
        lines.append(f"| {m} | {p[m]['log_mean']} | {p[m]['log_std']} | {p[m]['lower']} | {p[m]['upper']} |")
    lines += [
        "",
        "## 생성 규칙 요약",
        "",
        f"- 총 {N_TOTAL}장, 시드 {seed}. 케이스:",
        *plan_lines,
        "- 두께·면저항 각각 위치별 표준화 값 z(17개)를 만든 뒤 원래 값 = 위치 평균 + 위치 표준편차 × z",
        "- 표준정규 17개를 평균 0으로 맞추고 표준편차(ddof=1)가 목표 B가 되도록 배율 조정, "
        f"웨이퍼 공통 성분 c ~ N(0, {COMMON_SD}²)를 17점에 똑같이 더함(B 불변)",
        f"- normal: 목표 B ~ 로그정규(log_mean, log_std) 중 hold_band.lower 미만, 최대 |z| < {NORMAL_MAX_ABS_Z:g}",
        f"- anomaly_edge: normal 위에 위치 {EDGE_POSITIONS[0]}~{EDGE_POSITIONS[-1]}의 z에 같은 부호 이동량을 "
        f"{SHIFT_STEP}씩 키워 B ≥ hold_band.upper × {ANOMALY_FACTOR}, 최대 |z| 점을 빼도 B > upper. "
        "equipment_15에 4장, equipment_12·14에 1장씩, 나머지 4장은 경고 대상이 아닌 장비",
        f"- borderline: 목표 B ~ 균등(lower, upper), 최대 |z| < {NORMAL_MAX_ABS_Z:g}",
        f"- measurement_suspect: normal 위에 무작위 한 점의 z를 ±{SPIKE_Z:g}로, 그 점을 뺀 16점 B < lower",
        "- missing_ok / missing_fail: normal 위에 무작위 위치를 두 지표 모두 결측(NaN)",
        "- 영향받지 않는 지표는 normal",
        "- 생성 후 `pvd_core.uniformity_rel_fixed`(지표 B)와 `pvd_core.judge_wafer`로 재계산해 조건을 확인하고, "
        f"불충족 웨이퍼만 다시 생성(최대 {MAX_RETRY}회)",
        f"- 행 순서를 섞은 뒤 runstart를 {RUNSTART_ORIGIN}부터 {RUNSTART_INTERVAL_MIN}분 간격으로 부여, wafer_id는 S0001~S{N_TOTAL:04d}",
        "- target_B: normal·borderline은 추출한 목표값, anomaly_edge는 이동 후 B, "
        "measurement_suspect·missing은 스파이크·결측 적용 전 목표값",
        "",
        "## 실데이터 출처",
        "",
        "Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; "
        "Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0). 실데이터 파일 자체는 이 폴더에 없다.",
        "",
    ]
    return "\n".join(lines)


def write_outputs(out_dir, crit: dict, seed: int = SEED) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    wafers_df, truth_df, stats = generate(crit, seed)
    wafers_df.to_csv(out / WAFERS_NAME, index=False, encoding="utf-8", lineterminator="\n")
    truth_df.to_csv(out / TRUTH_NAME, index=False, encoding="utf-8", lineterminator="\n")
    (out / "README.md").write_text(readme_text(crit, seed), encoding="utf-8", newline="\n")
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", default="outputs/criteria.json")
    ap.add_argument("--out", default="samples")
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    try:
        crit = load_criteria(a.criteria)
        stats = write_outputs(a.out, crit, a.seed)
    except GenerationError as e:
        print(f"[중단] {e}")
        return 3
    print(f"저장: {Path(a.out) / WAFERS_NAME}, {Path(a.out) / TRUTH_NAME}, {Path(a.out) / 'README.md'}")
    print(f"재생성 포함 총 시도 {stats['attempts_total']}회, 웨이퍼당 최대 {stats['attempts_max']}회")
    return 0


if __name__ == "__main__":
    sys.exit(main())
