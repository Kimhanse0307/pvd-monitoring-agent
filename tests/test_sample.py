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
    assert counts == {"normal": 173, "anomaly_edge": 10, "borderline": 6,
                      "measurement_suspect": 4, "missing_ok": 4, "missing_fail": 3}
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


def test_load_sample_rejects_non_synthetic(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("wafer_id,RAW_VALUE_t_1\nA,1.0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        pc.load_sample(p)
