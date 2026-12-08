"""합성 데이터로 판정 규칙을 검증한다. 합성 데이터는 메모리에서만 만들고 outputs/에 쓰지 않는다."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pvd_core as pc  # noqa: E402

T_COLS = [f"RAW_VALUE_t_{i}" for i in range(1, 18)]
R_COLS = [f"RAW_VALUE_r_{i}" for i in range(1, 18)]
P_COLS = [f"RAW_VALUE_{i}" for i in range(1, 18)]


def synth(n=300, t_scale=None, r_scale=None, seed=0):
    """비저항 = 두께×면저항 으로 만든 뒤, 두께·면저항에만 위치별 배율을 건다."""
    rng = np.random.default_rng(seed)
    t = 1.0 + 0.02 * rng.standard_normal((n, 17))
    r = 1.0 + 0.02 * rng.standard_normal((n, 17))
    p = t * r
    t = t * (np.ones(17) if t_scale is None else np.asarray(t_scale))
    r = r * (np.ones(17) if r_scale is None else np.asarray(r_scale))
    df = pd.concat([pd.DataFrame(t, columns=T_COLS), pd.DataFrame(r, columns=R_COLS),
                    pd.DataFrame(p, columns=P_COLS)], axis=1)
    df["quality_overall"] = "Good"
    return df


def test_per_position_scale_selects_B():
    df = synth(t_scale=np.linspace(1.0, 2.0, 17))
    res = pc.scaling_check(df, pc.find_columns(df))
    assert res["verdict"] == "per_position_scale"
    assert pc.select_metric(res["verdict"]) == "B_rel"


def test_same_scale_selects_A():
    df = synth()
    res = pc.scaling_check(df, pc.find_columns(df))
    assert res["verdict"] == "same_scale"
    assert pc.select_metric(res["verdict"]) == "A_cv"


def test_constant_ratio_not_one_is_unknown():
    df = synth(t_scale=np.full(17, 10.0))
    assert pc.scaling_check(df, pc.find_columns(df))["verdict"] == "unknown"


def test_normal_small_sample_keeps_3sigma():
    vals = 10 + stats.norm.ppf((np.arange(1, 51) - 0.5) / 50)  # 대칭, n=50
    train = np.ones(50, bool)
    res = pc.threshold_check(vals, train, ~train)
    assert res["exceed_count_train"] == 0
    assert res["decision"] == "keep_3sigma"
    assert res["drift_suspected"] is False


def test_right_skewed_reviews_with_two_alternatives():
    vals = np.random.default_rng(1).lognormal(0, 1.0, 3000)
    train = np.arange(3000) < 2100
    res = pc.threshold_check(vals, train, ~train)
    assert res["decision"] == "review"
    alt = res["alternatives"]
    assert np.isfinite(alt["log_3sigma"]["ucl"])
    assert np.isfinite(alt["quantile_99_865"]["ucl"])


def test_missing_points_rule():
    df = synth(n=50)
    X = pc.points(df, T_COLS)
    X.iloc[0, [1, 5, 9]] = np.nan   # 14점 → NaN
    X.iloc[1, [2, 7]] = np.nan      # 15점 → 계산
    train = np.ones(len(X), bool)
    for m in (pc.uniformity_cv(X), pc.uniformity_rel(X, train)):
        assert np.isnan(m.iloc[0])
        assert np.isfinite(m.iloc[1])
    assert pc.insufficient_count(X) == 1


def test_leakage_quality_overall_in_inputs():
    roles = {"inputs": ["POWER_TARGET_DEP1_A", "quality_overall"], "labels": ["quality_overall"]}
    with pytest.raises(pc.LeakageError):
        pc.leakage_check(roles)


def test_proposed_roles_pass_leakage():
    df = synth(n=5)
    df["POWER_TARGET_DEP1_A"] = 1.0
    df["stable_state"] = 1
    roles = pc.propose_roles(df, pc.find_columns(df))
    pc.leakage_check(roles)
    assert roles["inputs"] == ["POWER_TARGET_DEP1_A"] and roles["confirmed"] is False


def test_no_runstart_falls_back_to_row_order():
    df = synth(n=100)
    win = pc.train_window(df)
    assert win["method"].startswith("행 순서")
    assert win["n_train"] == 70 and win["n_test"] == 30
    assert win["train_mask"][:70].all() and not win["train_mask"][70:].any()
    assert win["limitations"]


def test_runstart_orders_by_time():
    df = synth(n=10)
    df["runstart"] = pd.date_range("2024-01-01", periods=10, freq="h")[::-1].astype(str)
    win = pc.train_window(df)
    assert win["time_column"] == "runstart"
    assert win["train_mask"][3:].all() and not win["train_mask"][:3].any()


def test_missing_columns_stop(capsys):
    df = synth(n=3).drop(columns=["RAW_VALUE_t_5"])
    with pytest.raises(pc.ColumnError):
        pc.find_columns(df)
    assert "실제 컬럼 목록" in capsys.readouterr().out


def test_to_bad():
    s = pd.Series(["Good", "BAD", " ok ", 0, 1, 2, None, "??"], dtype=object)
    out = pc.to_bad(s).tolist()
    assert out[:5] == [0.0, 1.0, 0.0, 0.0, 1.0]
    assert all(np.isnan(v) for v in out[5:])


def test_position_stats_match_metric_B():
    df = synth(n=80, t_scale=np.linspace(1.0, 2.0, 17))
    X = pc.points(df, T_COLS)
    X.iloc[0, [1, 5, 9]] = np.nan
    train = np.arange(80) < 56
    st = pc.position_stats(X, train)
    Z = (X - np.array(st["mean"])) / np.array(st["std"])
    expected = Z.std(axis=1, ddof=1).where(Z.notna().sum(axis=1) >= pc.MIN_VALID_POINTS)
    pd.testing.assert_series_equal(pc.uniformity_rel(X, train), expected)
    assert st["missing_rate"][1] == pytest.approx(1 / 56)


def test_equipment_check_final_rules():
    rng = np.random.default_rng(3)
    n_per = 4000
    eq = np.repeat(["E1", "E2", "E3"], n_per)
    m = rng.normal(1.0, 0.1, 3 * n_per)
    m[eq == "E3"] += 0.2                       # E3만 분포가 위로 이동
    train = np.tile(np.arange(n_per) < 2800, 3)
    res = pc.equipment_check_final(m, train, ~train, pd.Series(eq), final_ucl=2.0)
    assert res["n_equipment"] == 3
    assert res["alpha"] == pytest.approx(0.05 / 3)
    assert res["p95"] == pytest.approx(np.quantile(m[train], 0.95))
    assert res["warning_equipment"] == ["E3"]
    e1 = res["per_equipment"][0]
    assert e1["n_train"] == 2800 and e1["expected_exceed"] == pytest.approx(2800 * 0.00135)
    assert res["per_equipment_threshold_feasible"] is False      # 2800×0.00135 = 3.78 < 5


def test_equipment_check_final_feasible():
    m = np.random.default_rng(4).normal(size=8000)
    train = np.arange(8000) < 4000                # n_train 4000 → 기대 5.4 ≥ 5
    res = pc.equipment_check_final(m, train, ~train, pd.Series(["E1"] * 8000), final_ucl=10.0)
    assert res["per_equipment_threshold_feasible"] is True
    assert res["per_equipment"][0]["final_ucl_exceed_count"] == 0


# ---- judge_wafer (가짜 criteria, 메모리 전용) ----
def _toy_criteria(lower=1.6, upper=1.75, warned=("E15",)):
    tgt = {"position_stats": {"mean": [100.0] * 17, "std": [2.0] * 17},
           "final_threshold": {"hold_band": {"lower": lower, "upper": upper}}}
    eqf = {"warning_equipment": list(warned)}
    return {"thickness": tgt, "resistance": tgt,
            "equipment_check_final": {"thickness": eqf, "resistance": eqf}}


def _wafer_with_B(B, seed=0):
    e = np.random.default_rng(seed).standard_normal(17)
    e = (e - e.mean()) / e.std(ddof=1)
    e = e / max(1.0, np.abs(e).max() / 3.0)      # 최대 |z|를 작게 유지
    e = (e - e.mean()) / e.std(ddof=1)
    return 100.0 + 2.0 * B * e


def test_judge_metric_order():
    c = _toy_criteria()
    j = lambda t, eq=None: pc.judge_wafer(t, _wafer_with_B(0.5), c, eq)
    assert j(_wafer_with_B(0.5))["wafer_decision"] == "normal"
    assert j(_wafer_with_B(1.7))["wafer_decision"] == "hold_borderline"
    r = j(_wafer_with_B(2.5), "E15")
    assert r["wafer_decision"] == "anomaly" and r["equipment_warning"] is True
    assert "H4 장비 점검 여부" in r["human_checkpoints"]
    x = _wafer_with_B(0.5); x[[0, 4, 9]] = np.nan
    assert j(x)["thickness"]["decision"] == "hold_missing"
    x = _wafer_with_B(0.5); x[[0, 4]] = np.nan
    r = j(x)
    assert r["thickness"]["decision"] == "normal" and r["thickness"]["note"] == "결측 2점 포함 계산"
    assert r["thickness"]["n_points_used"] == 15
    x = _wafer_with_B(0.5); x[6] = 100.0 + 2.0 * 6.0
    r = j(x)
    assert r["thickness"]["decision"] == "hold_measurement" and r["thickness"]["max_abs_z_position"] == 7


def test_judge_B_matches_metric_B():
    df = synth(n=60)
    X = pc.points(df, T_COLS)
    train = np.ones(60, bool)
    st = pc.position_stats(X, train)
    crit_t = {"position_stats": st, "final_threshold": {"hold_band": {"lower": 9.0, "upper": 10.0}}}
    B = pc.uniformity_rel(X, train)
    for i in (0, 17, 42):
        assert pc.judge_metric(X.iloc[i].to_numpy(), crit_t)["B"] == pytest.approx(B.iloc[i], rel=1e-12)


def test_bootstrap_hold_band_reproducible():
    m = np.random.default_rng(5).lognormal(-0.6, 0.4, 500)
    train = np.ones(500, bool)
    a, b = pc.bootstrap_hold_band(m, train), pc.bootstrap_hold_band(m, train)
    assert a == b and a["lower"] < a["upper"]


def test_judge_dataset_counts():
    c = _toy_criteria()
    T = np.vstack([_wafer_with_B(0.5, s) for s in range(4)])
    R = np.vstack([_wafer_with_B(0.5, s + 10) for s in range(4)])
    T[1] = _wafer_with_B(2.5, 1)                 # anomaly
    T[2, 6] = 100.0 + 2.0 * 6.0                  # hold_measurement
    T[3, [0, 4, 9]] = np.nan                     # hold_missing
    res = pc.judge_dataset(T, R, c, ["E1", "E15", "E2", "E2"])
    assert res["n"] == 4
    assert res["wafer_decision"]["counts"] == {"anomaly": 1, "hold_borderline": 0, "hold_measurement": 1,
                                                "hold_missing": 1, "normal": 1}
    assert res["wafer_decision"]["ratios"]["normal"] == pytest.approx(0.25)
    assert res["resistance"]["counts"]["normal"] == 4
    assert res["hold_measurement_by_equipment"] == {"E2": 1}


def test_alert_comparison_and_triage():
    b_t = np.array([1.0, 1.0, 1.0, 1.0, 5.0, 1.0])
    b_r = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 5.0])
    b_t[:4] += [0.1, -0.1, 0.2, -0.2]
    b_r[:4] += [0.1, -0.1, 0.2, -0.2]
    train = np.array([True, True, True, True, False, False])
    decisions = ["normal", "normal", "hold_borderline", "normal", "anomaly", "hold_measurement"]
    results = [{"wafer_decision": d} for d in decisions]
    ac = pc.alert_comparison({"thickness": b_t, "resistance": b_r}, train, results)
    lim = b_t[:4].mean() + 3 * b_t[:4].std(ddof=1)
    assert ac["method_A"]["per_metric"]["thickness"]["limit"] == pytest.approx(lim)
    assert ac["method_A"]["per_metric"]["thickness"]["exceed_count"] == 1
    assert ac["method_A"]["alarm_count"] == 2
    assert ac["method_A"]["per_metric"]["resistance"]["expected_count_normal"] == pytest.approx(6 * 0.00135)
    assert ac["method_B"] == {"anomaly_count": 1,
                              "hold_counts": {"hold_borderline": 1, "hold_measurement": 1, "hold_missing": 0},
                              "hold_total": 2, "to_human_count": 3}
    assert ac["method_A_alarms_by_method_B_decision"] == {"anomaly": 1, "hold_borderline": 0,
                                                          "hold_measurement": 1, "hold_missing": 0, "normal": 0}
    tr = pc.triage(results)
    assert (tr["review_count"], tr["normal_count"]) == (3, 3)
    assert tr["review_ratio"] == pytest.approx(0.5)
    assert tr["note"] == "전수 확인 대비 검토 대상 비율이며 실제 업무시간 측정값이 아님"
