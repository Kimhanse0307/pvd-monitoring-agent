"""민감도 분석(보고용): 학습 구간의 측정 오류 의심 웨이퍼를 빼고 기준을 다시 만들면 평가 구간 판정이 어떻게 되는가.

    python scripts/sensitivity_training_outliers.py

채택한 기준(outputs/criteria.json)은 읽기만 하고 바꾸지 않는다. data/ 는 읽기 전용이다.
1. 실데이터를 읽고 학습 구간(시간순 앞 70%, pvd_core.train_window)을 나눈다. md5 가 criteria.json 과 다르면 멈춘다.
2. 재현 확인: 원래 학습 구간으로 같은 절차를 돌려 criteria.json 의 position_stats, 로그 3σ, hold_band,
   실데이터 판정 분포가 그대로 나오는지 본다. 하나라도 다르면 멈추고 파일을 쓰지 않는다.
3. 원래 기준으로 학습 구간을 판정해 웨이퍼 판정이 hold_measurement 인 웨이퍼를 뺀다.
4. 남은 학습 구간으로 같은 절차(position_stats, 지표 B, 로그 3σ, bootstrap_hold_band 1,000회 시드 42)로 기준을 다시 만든다.
5. 평가 구간을 원래 기준과 다시 만든 기준으로 각각 judge_many 로 판정해 비교한다.
6. outputs/sensitivity_training_outliers.json, .md 에 저장한다. 해석은 미리 고정한 문장만 쓴다.
"""
from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pvd_core as pc  # noqa: E402

DATA_CSV = ROOT / "data" / pc.CSV_NAME
CRITERIA_PATH = ROOT / "outputs" / "criteria.json"
OUT_JSON = ROOT / "outputs" / "sensitivity_training_outliers.json"
OUT_MD = ROOT / "outputs" / "sensitivity_training_outliers.md"
METRICS = ("thickness", "resistance")
METRIC_NAMES = {"thickness": "두께", "resistance": "면저항"}
EXCLUDE_DECISION = "hold_measurement"
REPRO_RTOL = 1e-12

# 해석 문장(미리 고정). 결과를 보고 바꾸지 않는다.
INTERPRETATION_ZERO = "학습 구간의 측정 오류 의심 웨이퍼는 실데이터 자동 이상 0장이라는 결론을 바꾸지 않았다."
INTERPRETATION_NONZERO_TAIL = "채택한 기준은 사전 고정에 따라 바꾸지 않으며 한계에 기록한다."
NOTE = "보고용 민감도 분석. 채택한 기준(outputs/criteria.json)은 바꾸지 않는다."
SOURCE = ("데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; "
          "Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)")
SCOPE_NOTES = (
    "제외 대상 = 원래 기준으로 학습 구간을 판정했을 때 웨이퍼 판정(wafer_decision)이 hold_measurement 인 웨이퍼.",
    "제외는 한 번만 했다(다시 만든 기준으로 학습 구간을 다시 판정해 반복 제외하지 않았다).",
    "다시 판정한 범위는 평가 구간뿐이다.",
    "장비 경고(equipment_check_final)는 다시 계산하지 않았다. 웨이퍼 판정(wafer_decision)에는 쓰이지 않는다.",
    "지표 B와 기준값은 스케일 여부 미확정 값이라 절대값을 해석하지 않는다.",
)


class AnalysisError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 같은 절차로 기준 만들기
# ---------------------------------------------------------------------------
def log_3sigma(metric, train_mask) -> dict:
    """학습 구간 지표의 로그 3σ UCL. pvd_core.threshold_check 의 log_3sigma 대안과 같은 식."""
    m = np.asarray(metric, float)
    tr = m[np.asarray(train_mask, bool) & np.isfinite(m)]
    if np.any(tr <= 0):
        raise AnalysisError("학습 구간 지표에 0 이하 값이 있어 로그 변환 불가")
    lt = np.log(tr)
    lm, ls = float(lt.mean()), float(lt.std(ddof=1))
    return {"ucl": float(np.exp(lm + pc.SIGMA_K * ls)), "log_mean": lm, "log_std": ls, "n_train": int(len(tr))}


def build_criteria(X_by_metric: dict, train_mask, base: dict) -> dict:
    """base(criteria.json) 사본에서 지표별 position_stats 와 final_threshold(ucl, log_mean, log_std, hold_band)만
    train_mask 로 다시 계산해 바꾼다. 장비 경고는 다시 계산하지 않으므로 equipment_check_final 은 뺀다."""
    new = copy.deepcopy(base)
    new.pop("equipment_check_final", None)
    for k in METRICS:
        X = X_by_metric[k]
        m = pc.compute_metric(base[k]["metric"], X, train_mask)
        lg = log_3sigma(m, train_mask)
        new[k]["position_stats"] = pc.position_stats(X, train_mask)
        new[k]["final_threshold"] = {
            **base[k]["final_threshold"],
            "ucl": lg["ucl"], "log_mean": lg["log_mean"], "log_std": lg["log_std"],
            "hold_band": pc.bootstrap_hold_band(m, train_mask, pc.HOLD_N_BOOT, pc.HOLD_SEED),
        }
    return new


def threshold_summary(crit: dict, k: str) -> dict:
    ft = crit[k]["final_threshold"]
    return {"ucl": ft["ucl"], "log_mean": ft["log_mean"], "log_std": ft["log_std"],
            "hold_band_lower": ft["hold_band"]["lower"], "hold_band_upper": ft["hold_band"]["upper"],
            "n_train": ft["hold_band"]["n_train"]}


def _close(a, b) -> bool:
    return bool(np.allclose(np.asarray(a, float), np.asarray(b, float), rtol=REPRO_RTOL, atol=0, equal_nan=True))


def reproduction_check(rebuilt: dict, stored: dict, judged_counts: dict) -> dict:
    """원래 학습 구간으로 다시 만든 기준이 criteria.json 과 같은지. 항목별 True/False."""
    items = {}
    for k in METRICS:
        for s in ("mean", "std"):
            items[f"{k}.position_stats.{s}"] = _close(rebuilt[k]["position_stats"][s], stored[k]["position_stats"][s])
        a, b = rebuilt[k]["final_threshold"], stored[k]["final_threshold"]
        for f in ("ucl", "log_mean", "log_std"):
            items[f"{k}.final_threshold.{f}"] = _close(a[f], b[f])
        for f in ("lower", "upper"):
            items[f"{k}.hold_band.{f}"] = _close(a["hold_band"][f], b["hold_band"][f])
    items["real_data_judgement.wafer_decision.counts"] = (
        judged_counts == stored["real_data_judgement"]["wafer_decision"]["counts"])
    return {"passed": all(items.values()), "items": items}


def interpretation(anomaly_ids: list) -> str:
    """미리 고정한 문장. anomaly 가 0장이면 ZERO, 생기면 건수와 웨이퍼 ID 를 그대로 적고 고정 문장을 붙인다."""
    if not anomaly_ids:
        return INTERPRETATION_ZERO
    return f"평가 구간 anomaly {len(anomaly_ids)}장: {', '.join(map(str, anomaly_ids))}. {INTERPRETATION_NONZERO_TAIL}"


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------
def analyze(df, cols: dict, crit: dict) -> dict:
    win = pc.train_window(df)
    train = np.asarray(win["train_mask"], bool)
    test = np.asarray(win["test_mask"], bool)
    if (int(train.sum()), int(test.sum())) != (crit["train_window"]["n_train"], crit["train_window"]["n_test"]):
        raise AnalysisError("학습/평가 구간 크기가 criteria.json 과 다르다")
    equip_col = pc.find_col(df, "equipment") or pc.find_col(df, "machine")
    id_col = pc.find_col(df, "wafer_id")
    X = {k: pc.points(df, cols[k]) for k in METRICS}
    T, R = X["thickness"].to_numpy(), X["resistance"].to_numpy()
    eq = df[equip_col].to_numpy() if equip_col is not None else None
    ids = df[id_col].astype(str).to_numpy()

    def judge(mask, c):
        return pc.judge_many(T[mask], R[mask], c, None if eq is None else eq[mask])

    # 재현 확인
    sel = train | test
    repro = reproduction_check(build_criteria(X, train, crit), crit,
                               pc.summarize_judgements(judge(sel, crit))["wafer_decision"]["counts"])
    if not repro["passed"]:
        bad = [k for k, ok in repro["items"].items() if not ok]
        raise AnalysisError(f"재현 확인 실패(같은 절차로 criteria.json 값이 나오지 않음): {bad}")

    # 학습 구간에서 hold_measurement 웨이퍼 빼기
    train_idx = np.flatnonzero(train)
    train_res = judge(train, crit)
    drop = np.array([r["wafer_decision"] == EXCLUDE_DECISION for r in train_res], bool)
    excluded_idx = train_idx[drop]
    new_train = train.copy()
    new_train[excluded_idx] = False
    by_eq = pc.summarize_judgements(train_res)["hold_measurement_by_equipment"]

    # 다시 만든 기준으로 평가 구간 판정
    new_crit = build_criteria(X, new_train, crit)
    test_ids = ids[test]
    orig_res, new_res = judge(test, crit), judge(test, new_crit)
    changed_wafers = [{"wafer_id": w, "original": a["wafer_decision"], "recomputed": b["wafer_decision"]}
                      for w, a, b in zip(test_ids, orig_res, new_res) if a["wafer_decision"] != b["wafer_decision"]]
    changed = Counter(f"{c['original']} -> {c['recomputed']}" for c in changed_wafers)
    anomaly_ids = [w for w, r in zip(test_ids, new_res) if r["wafer_decision"] == "anomaly"]
    orig_anomaly_ids = [w for w, r in zip(test_ids, orig_res) if r["wafer_decision"] == "anomaly"]

    return {
        "note": NOTE,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "criteria_rule_fingerprint": crit["rule_fingerprint"]["value"],
        "train_window": crit["train_window"]["method"],
        "procedure": {
            "exclude": f"원래 기준으로 학습 구간을 judge_many 로 판정해 wafer_decision == {EXCLUDE_DECISION} 인 웨이퍼를 뺌",
            "rebuild": ("남은 학습 구간으로 지표별 position_stats, 지표 B, 로그 3σ(UCL = exp(log_mean + "
                        f"{pc.SIGMA_K:g}×log_std)), bootstrap_hold_band({pc.HOLD_N_BOOT}회, 시드 {pc.HOLD_SEED})"),
            "judge": "평가 구간을 원래 기준과 다시 만든 기준으로 각각 judge_many 판정",
        },
        "reproduction_check": repro,
        "excluded": {
            "n": int(len(excluded_idx)),
            "by_equipment": by_eq,
            "wafer_ids": ids[excluded_idx].tolist(),
        },
        "n_train_original": int(train.sum()),
        "n_train_recomputed": int(new_train.sum()),
        "n_test": int(test.sum()),
        "thresholds": {k: {"original": threshold_summary(crit, k), "recomputed": threshold_summary(new_crit, k)}
                       for k in METRICS},
        "evaluation_judgement": {
            "original": pc.summarize_judgements(orig_res),
            "recomputed": pc.summarize_judgements(new_res),
            "changed_wafer_decision": dict(sorted(changed.items())),
            "changed_wafers": changed_wafers,
        },
        "anomaly": {"original": len(orig_anomaly_ids), "recomputed": len(anomaly_ids),
                    "original_wafer_ids": orig_anomaly_ids, "recomputed_wafer_ids": anomaly_ids},
        "interpretation": interpretation(anomaly_ids),
        "scope_notes": list(SCOPE_NOTES),
        "source": SOURCE,
    }


def _f(x, nd=6):
    return "-" if x is None else (f"{x:.{nd}f}" if isinstance(x, float) else str(x))


def write_md(res: dict, path: Path) -> None:
    L = ["# 민감도 분석: 학습 구간의 측정 오류 의심 웨이퍼 제외", "",
         f"> {res['note']}", "",
         f"- 생성 시각: {res['created_at']}",
         f"- 기준 파일 규칙 지문: {res['criteria_rule_fingerprint']}",
         f"- 학습 구간: {res['train_window']}", "",
         "## 절차", ""]
    L += [f"- {v}" for v in res["procedure"].values()]
    rc = res["reproduction_check"]
    L += ["", f"- 재현 확인(원래 학습 구간으로 같은 절차를 돌려 criteria.json 값과 비교): "
              f"{'통과' if rc['passed'] else '실패'} ({sum(rc['items'].values())}/{len(rc['items'])}항목 일치)", "",
          "## 뺀 웨이퍼", "",
          f"- 학습 구간 {res['n_train_original']}장 중 {res['excluded']['n']}장을 빼서 {res['n_train_recomputed']}장으로 다시 계산",
          "", "| 장비 | 뺀 웨이퍼 수 |", "|---|---|"]
    L += [f"| {e} | {n} |" for e, n in res["excluded"]["by_equipment"].items()]
    L += ["", "## 기준값과 보류 구간 (원래 vs 다시 계산)", "",
          "| 지표 | 항목 | 원래 | 다시 계산 |", "|---|---|---|---|"]
    for k, v in res["thresholds"].items():
        for f in ("ucl", "hold_band_lower", "hold_band_upper", "log_mean", "log_std", "n_train"):
            L.append(f"| {METRIC_NAMES[k]} | {f} | {_f(v['original'][f])} | {_f(v['recomputed'][f])} |")
    ej = res["evaluation_judgement"]
    L += ["", f"## 평가 구간 판정 분포 (원래 vs 다시 계산, {res['n_test']}장)", "",
          "| 웨이퍼 판정 | 원래 | 다시 계산 |", "|---|---|---|"]
    for d in pc.DECISIONS:
        L.append(f"| {d} | {ej['original']['wafer_decision']['counts'][d]} | "
                 f"{ej['recomputed']['wafer_decision']['counts'][d]} |")
    L += ["", "| 지표별 판정 | 원래 | 다시 계산 |", "|---|---|---|"]
    for k in METRICS:
        for d in pc.DECISIONS:
            L.append(f"| {METRIC_NAMES[k]} {d} | {ej['original'][k]['counts'][d]} | {ej['recomputed'][k]['counts'][d]} |")
    L += ["", "### 판정이 바뀐 웨이퍼 (원래 -> 다시 계산)", ""]
    for t, n in ej["changed_wafer_decision"].items():
        ws = [c["wafer_id"] for c in ej["changed_wafers"] if f"{c['original']} -> {c['recomputed']}" == t]
        L.append(f"- {t}: {n}장 ({', '.join(ws)})")
    if not ej["changed_wafer_decision"]:
        L.append("- 없음")
    an = res["anomaly"]
    L += ["", "## anomaly 건수", "",
          f"- 원래 기준: {an['original']}장" + (f" ({', '.join(an['original_wafer_ids'])})" if an["original_wafer_ids"] else ""),
          f"- 다시 만든 기준: {an['recomputed']}장"
          + (f" ({', '.join(an['recomputed_wafer_ids'])})" if an["recomputed_wafer_ids"] else ""),
          "", "## 해석", "", res["interpretation"], "", "## 범위", ""]
    L += [f"- {s}" for s in res["scope_notes"]]
    L += ["", res["source"], ""]
    path.write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    crit = json.loads(CRITERIA_PATH.read_text(encoding="utf-8"))
    if pc.md5_of(DATA_CSV) != crit["source"]["md5"]:
        print("오류: 실데이터 md5 가 criteria.json 기록과 다르다", file=sys.stderr)
        return 1
    df = pc.load_csv(DATA_CSV)
    try:
        cols = pc.find_columns(df)
        res = analyze(df, cols, crit)
    except (AnalysisError, pc.ColumnError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    OUT_JSON.write_text(json.dumps(pc.jsonable(res), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(res, OUT_MD)
    ej = res["evaluation_judgement"]
    print(f"재현 확인: {res['reproduction_check']['passed']}")
    print(f"뺀 웨이퍼: {res['excluded']['n']}장 {res['excluded']['by_equipment']}")
    for k, v in res["thresholds"].items():
        print(f"{k}: UCL {v['original']['ucl']:.6f} -> {v['recomputed']['ucl']:.6f}, "
              f"hold_band [{v['original']['hold_band_lower']:.6f}, {v['original']['hold_band_upper']:.6f}] -> "
              f"[{v['recomputed']['hold_band_lower']:.6f}, {v['recomputed']['hold_band_upper']:.6f}]")
    print(f"평가 구간 원래: {ej['original']['wafer_decision']['counts']}")
    print(f"평가 구간 다시: {ej['recomputed']['wafer_decision']['counts']}")
    print(f"바뀐 판정: {ej['changed_wafer_decision']}")
    print(f"해석: {res['interpretation']}")
    print(f"-> {OUT_JSON}, {OUT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
