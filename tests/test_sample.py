"""make_sample.py 검증. 가상 샘플은 pytest 임시 폴더에만 생성한다 (samples/, outputs/, data/ 에 쓰지 않음)."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import make_sample as ms  # noqa: E402
import pvd_core as pc  # noqa: E402

CRITERIA = ROOT / "outputs" / "criteria.json"
DATA_DIR = ROOT / "data"

EXPECTED = {
    "normal": "normal",
    "anomaly_edge": "anomaly",
    "borderline": "hold_borderline",
    "measurement_suspect": "hold_measurement",
    "missing_ok": "normal",
    "missing_fail": "hold_missing",
    "repeat_spike": "hold_measurement",
    "rising_trend": "normal",
}

pytestmark = pytest.mark.skipif(not CRITERIA.exists(), reason="outputs/criteria.json 없음")


def _data_md5s():
    return {p.name: pc.md5_of(p) for p in sorted(DATA_DIR.glob("*.csv"))}


@pytest.fixture(scope="module")
def crit():
    return ms.load_criteria(CRITERIA)


@pytest.fixture(scope="module")
def generated(tmp_path_factory, crit):
    before = _data_md5s()
    out = tmp_path_factory.mktemp("sample_a")
    ms.write_outputs(out, crit, ms.SEED)
    after = _data_md5s()
    wafers = pc.load_sample(out / ms.WAFERS_NAME)
    truth = pd.read_csv(out / ms.TRUTH_NAME)
    return {"dir": out, "wafers": wafers, "truth": truth, "md5_before": before, "md5_after": after}


def _judge_all(wafers, crit):
    res = []
    for _, row in wafers.iterrows():
        res.append(pc.judge_wafer(row[ms.T_COLS].to_numpy(float), row[ms.R_COLS].to_numpy(float),
                                  crit, row["equipment"]))
    return res


def test_case_counts(generated):
    counts = generated["truth"]["case_type"].value_counts().to_dict()
    assert counts == {"normal": 165, "anomaly_edge": 10, "borderline": 6,
                      "measurement_suspect": 4, "missing_ok": 4, "missing_fail": 3,
                      "repeat_spike": 3, "rising_trend": 5}
    assert len(generated["wafers"]) == 200
    assert generated["wafers"]["wafer_id"].tolist() == [f"S{i:04d}" for i in range(1, 201)]
    assert "case_type" not in generated["wafers"].columns


def test_expected_decision_match_100pct(generated, crit):
    w, t = generated["wafers"], generated["truth"].set_index("wafer_id")
    results = _judge_all(w, crit)
    mismatches = []
    for wid, r in zip(w["wafer_id"], results):
        case = t.loc[wid, "case_type"]
        ok = r["wafer_decision"] == EXPECTED[case]
        if case == "missing_ok":
            ok = ok and all(r[m]["note"] == "결측 2점 포함 계산" for m in ("thickness", "resistance"))
        if not ok:
            mismatches.append((wid, case, r["wafer_decision"]))
    rate = 1 - len(mismatches) / len(w)
    assert rate == 1.0, f"일치율 {rate:.3f}, 불일치 {mismatches}"


def test_warned_equipment_anomalies(generated, crit):
    w, t = generated["wafers"], generated["truth"].set_index("wafer_id")
    results = dict(zip(w["wafer_id"], _judge_all(w, crit)))
    anomaly = w[w["wafer_id"].map(t["case_type"]) == "anomaly_edge"]
    on_warned = anomaly[anomaly["equipment"].isin(["equipment_15", "equipment_12", "equipment_14"])]
    assert on_warned["equipment"].value_counts().to_dict() == {"equipment_15": 4, "equipment_12": 1, "equipment_14": 1}
    assert all(results[wid]["equipment_warning"] for wid in on_warned["wafer_id"])
    for wid in on_warned["wafer_id"]:
        assert "H4 장비 점검 여부" in results[wid]["human_checkpoints"]


def test_same_seed_same_files(generated, tmp_path, crit):
    ms.write_outputs(tmp_path, crit, ms.SEED)
    for name in (ms.WAFERS_NAME, ms.TRUTH_NAME, "README.md"):
        assert (tmp_path / name).read_bytes() == (generated["dir"] / name).read_bytes(), name


def test_data_md5_unchanged(generated):
    if not generated["md5_before"]:
        pytest.skip("data/ 에 CSV 없음")
    assert generated["md5_before"] == generated["md5_after"]


# ---------------------------------------------------------------------------
# 설계 시나리오 A, B, C
# ---------------------------------------------------------------------------
SCENARIO_SPEC = {
    "A": {"equipment": "equipment_6", "n": 3, "findings": "repeat_position"},
    "B": {"equipment": "equipment_15", "n": 6, "findings": "conflicting_evidence"},
    "C": {"equipment": "equipment_9", "n": 6, "findings": "rising_trend"},
}


def _merged(generated):
    m = generated["wafers"].merge(generated["truth"], on="wafer_id", how="left", validate="one_to_one")
    assert m["runstart"].is_monotonic_increasing and m["runstart"].is_unique
    return m


def _scenario_rows(generated, crit, sid):
    m = _merged(generated)
    sc = m[m["scenario_id"] == sid].sort_values("runstart")
    res = _judge_all(sc, crit)
    return sc, res


def test_scenario_columns(generated):
    t = generated["truth"]
    for col in ("scenario_id", "scenario_role", "expected_findings"):
        assert col in t.columns
    assert t["scenario_id"].value_counts().to_dict() == {k: v["n"] for k, v in SCENARIO_SPEC.items()}
    non = t[t["scenario_id"].isna()]
    assert non["scenario_role"].isna().all() and non["expected_findings"].isna().all()
    for sid, spec in SCENARIO_SPEC.items():
        sc = t[t["scenario_id"] == sid]
        assert sc["scenario_role"].value_counts().to_dict() == {"member": spec["n"] - 1, "target": 1}
        assert sc.loc[sc["scenario_role"] == "target", "expected_findings"].tolist() == [spec["findings"]]
        assert sc.loc[sc["scenario_role"] == "member", "expected_findings"].isna().all()


@pytest.mark.parametrize("sid", list(SCENARIO_SPEC))
def test_scenario_span_has_no_other_same_equipment_wafer(generated, sid):
    m = _merged(generated)
    spec = SCENARIO_SPEC[sid]
    pos = m.index[m["scenario_id"] == sid].tolist()
    assert len(pos) == spec["n"]
    assert (m.loc[pos, "equipment"] == spec["equipment"]).all()
    span = m.loc[pos[0]:pos[-1]]
    assert span.index[span["equipment"] == spec["equipment"]].tolist() == pos
    # target 의 이웃(같은 장비 직전 웨이퍼 n-1장) = member
    same = m[m["equipment"] == spec["equipment"]]
    k = same.index.get_loc(pos[-1])
    assert same.index[k - (spec["n"] - 1):k].tolist() == pos[:-1]
    assert m.loc[pos[-1], "scenario_role"] == "target"
    assert (m.loc[pos[:-1], "scenario_role"] == "member").all()


def test_scenario_A_repeat_position(generated, crit):
    sc, res = _scenario_rows(generated, crit, "A")
    assert (sc["case_type"] == "repeat_spike").all()
    for (_, row), r in zip(sc.iterrows(), res):
        assert r["wafer_decision"] == "hold_measurement"
        assert r["resistance"]["decision"] == "hold_measurement"
        assert r["resistance"]["max_abs_z_position"] == 9
        assert r["resistance"]["max_abs_z"] == pytest.approx(6.0, abs=1e-6)
        z = pc.z_scores(row[ms.R_COLS].to_numpy(float), crit["resistance"]["position_stats"])
        assert z[8] == pytest.approx(+6.0, abs=1e-6)   # 이탈 방향 + 로 통일
        assert r["thickness"]["decision"] == "normal"
        assert row["spike_position"] == 9


def test_scenario_B_conflicting_evidence(generated, crit):
    sc, res = _scenario_rows(generated, crit, "B")
    assert (sc["case_type"].iloc[:5] == "normal").all()
    assert [r["wafer_decision"] for r in res[:5]] == ["normal"] * 5
    last, row = res[-1], sc.iloc[-1]
    assert (row["case_type"], row["affected_metric"]) == ("anomaly_edge", "both")
    assert last["wafer_decision"] == "anomaly"
    assert last["thickness"]["decision"] == "anomaly" and last["resistance"]["decision"] == "anomaly"
    assert last["equipment_warning"] is True
    assert "H4 장비 점검 여부" in last["human_checkpoints"]


def test_scenario_C_rising_trend(generated, crit):
    sc, res = _scenario_rows(generated, crit, "C")
    band = crit["thickness"]["final_threshold"]["hold_band"]
    assert (sc["case_type"].iloc[:5] == "rising_trend").all()
    assert [r["thickness"]["B"] for r in res[:5]] == pytest.approx([0.8, 1.0, 1.2, 1.4, 1.55], abs=1e-9)
    assert [r["wafer_decision"] for r in res[:5]] == ["normal"] * 5
    assert all(r["resistance"]["decision"] == "normal" for r in res)
    last, row = res[-1], sc.iloc[-1]
    assert (row["case_type"], row["affected_metric"]) == ("borderline", "thickness")
    assert last["wafer_decision"] == "hold_borderline"
    assert last["thickness"]["decision"] == "hold_borderline"
    assert band["lower"] <= last["thickness"]["B"] <= band["upper"]
    bs = [r["thickness"]["B"] for r in res]
    assert all(a < b for a, b in zip(bs, bs[1:]))


def test_load_sample_rejects_non_synthetic(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("wafer_id,RAW_VALUE_t_1\nA,1.0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        pc.load_sample(p)
