"""scripts/sensitivity_training_outliers.py 검증. 데이터는 테스트 안에서 메모리로만 만든다(실데이터·criteria.json 은 쓰지 않음)."""
import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import pvd_core as pc  # noqa: E402
import sensitivity_training_outliers as sto  # noqa: E402

N = 160
COLS = [f"p{i}" for i in range(1, pc.N_POINTS + 1)]


def _X(seed):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(rng.normal(10.0, 1.0, (N, pc.N_POINTS)) * rng.lognormal(0, 0.2, (N, 1)), columns=COLS)


def _base():
    ft = {"method": "log_3sigma", "selected_by": "human", "ucl": None, "log_mean": None, "log_std": None}
    return {"thickness": {"metric": "B_rel", "final_threshold": dict(ft)},
            "resistance": {"metric": "B_rel", "final_threshold": dict(ft)},
            "equipment_check_final": {"thickness": {"warning_equipment": ["e1"]}},
            "rule_fingerprint": {"value": "x"}}


@pytest.fixture(scope="module")
def data():
    X = {"thickness": _X(1), "resistance": _X(2)}
    mask = np.zeros(N, bool)
    mask[: int(N * pc.TRAIN_FRACTION)] = True
    return X, mask


def test_interpretation_uses_fixed_sentences():
    assert sto.interpretation([]) == "학습 구간의 측정 오류 의심 웨이퍼는 실데이터 자동 이상 0장이라는 결론을 바꾸지 않았다."
    s = sto.interpretation(["W1", "W2"])
    assert s == "평가 구간 anomaly 2장: W1, W2. 채택한 기준은 사전 고정에 따라 바꾸지 않으며 한계에 기록한다."


def test_log_3sigma_matches_threshold_check_alternative():
    rng = np.random.default_rng(3)
    m = rng.lognormal(0, 1, 400)                               # 치우친 분포 -> threshold_check 가 로그 3σ 대안을 계산
    train = np.arange(400) < 280
    alt = pc.threshold_check(m, train, ~train)["alternatives"]["log_3sigma"]
    got = sto.log_3sigma(m, train)
    assert (got["ucl"], got["log_mean"], got["log_std"]) == (alt["ucl"], alt["log_mean"], alt["log_std"])
    assert got["n_train"] == 280


def test_build_criteria_rebuilds_with_same_procedure(data):
    X, mask = data
    base = _base()
    before = copy.deepcopy(base)
    new = sto.build_criteria(X, mask, base)
    assert base == before                                      # 입력(채택 기준)은 바꾸지 않는다
    assert "equipment_check_final" not in new and new["rule_fingerprint"] == base["rule_fingerprint"]
    for k in sto.METRICS:
        m = pc.compute_metric("B_rel", X[k], mask)
        ft = new[k]["final_threshold"]
        assert new[k]["position_stats"] == pc.position_stats(X[k], mask)
        assert ft["hold_band"] == pc.bootstrap_hold_band(m, mask, pc.HOLD_N_BOOT, pc.HOLD_SEED)
        assert (ft["hold_band"]["n_boot"], ft["hold_band"]["seed"]) == (pc.HOLD_N_BOOT, pc.HOLD_SEED)
        assert ft["ucl"] == sto.log_3sigma(m, mask)["ucl"]
        assert (ft["method"], ft["selected_by"]) == ("log_3sigma", "human")   # 다른 필드는 그대로


def test_excluding_wafers_changes_training_set(data):
    X, mask = data
    fewer = mask.copy()
    fewer[:5] = False
    new = sto.build_criteria(X, fewer, _base())
    assert new["thickness"]["final_threshold"]["hold_band"]["n_train"] == int(mask.sum()) - 5
    assert new["thickness"]["position_stats"]["n_train_rows"] == int(mask.sum()) - 5


def test_reproduction_check(data):
    X, mask = data
    stored = sto.build_criteria(X, mask, _base())
    counts = {d: 0 for d in pc.DECISIONS}
    stored["real_data_judgement"] = {"wafer_decision": {"counts": counts}}
    rebuilt = sto.build_criteria(X, mask, _base())
    assert sto.reproduction_check(rebuilt, stored, dict(counts))["passed"] is True
    stored["resistance"]["final_threshold"]["hold_band"]["upper"] += 1e-6
    res = sto.reproduction_check(rebuilt, stored, {**counts, "normal": 1})
    assert res["passed"] is False
    assert [k for k, ok in res["items"].items() if not ok] == ["resistance.hold_band.upper",
                                                              "real_data_judgement.wafer_decision.counts"]


def test_script_writes_only_its_own_outputs():
    src = (ROOT / "scripts" / "sensitivity_training_outliers.py").read_text(encoding="utf-8")
    assert "truth" not in src.lower()
    assert "CRITERIA_PATH.write" not in src and "DATA_CSV.write" not in src
    assert {sto.OUT_JSON.parent, sto.OUT_MD.parent} == {ROOT / "outputs"}
    assert sto.CRITERIA_PATH not in (sto.OUT_JSON, sto.OUT_MD)
