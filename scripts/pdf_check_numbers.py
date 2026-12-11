"""PDF(제출 문서)에 적은 숫자를 실데이터에서 다시 계산한다(보고용, 기준은 바꾸지 않음).

    python scripts/pdf_check_numbers.py

data/ 와 outputs/criteria.json 은 읽기만 한다. 결과는 outputs/pdf_check_numbers.json, .md 에 저장한다.
멈추는 경우: 실데이터 md5 나 학습/평가 구간 크기, 실데이터 판정 건수(real_data_judgement), 일반 3σ 경보 수,
사람 검토 수가 criteria.json 과 다를 때(파일을 쓰지 않음).

계산하는 것
  a. 웨이퍼 판정이 hold_measurement 인 웨이퍼에서 '한 점 이탈' 규칙(judge_metric 의 두 번째 규칙: 최대 |z| ≥
     JUDGE_Z_OUTLIER 이고 그 점을 뺀 B < 보류 하한 → hold_measurement)이 없다면 판정이 무엇이 되는지.
     지표별로 지표 B 와 보류 구간(hold_band)만으로 다시 판정한다(결측 규칙은 그대로). 웨이퍼 판정은 judge_wafer 처럼
     두 지표 중 심각도가 높은 쪽.
  b. 학습 구간, 평가 구간, 전체(학습+평가) 각각에서 우리 규칙(needs_human_review)과 일반 3σ(alert_comparison 의
     method_A 정의) 교차: 우리 규칙만 / 둘 다 / 일반 3σ만 / 둘 다 아님의 장수와, 그중 규격 Bad 장수.
     규격 Bad = quality_overall 라벨이 Bad. 참고로 두께·면저항 라벨 중 하나라도 Bad 인 장수도 함께 적는다.
  c. 비저항 ÷ (두께 × 면저항)의 상대 표준편차(표준편차(ddof=1) ÷ |평균|), 17점 전체를 한데 모아서.
     대상은 scaling_check 와 같이 파일의 모든 행이고, 위치별 최대값도 함께 적는다.
  d. hold_measurement 의 장비별 장수, 그리고 equipment_5·6·10 의 장수와 그중 학습 구간 장수.
  e. 지표별 최종 기준 UCL(final_threshold.ucl) 초과 웨이퍼 수를 학습/평가 구간으로 나눠 센다. criteria.json 의
     threshold.alternatives.log_3sigma 의 exceed_rate_train × threshold.n_train, exceed_rate_test × threshold.n_test 와
     다르면 멈춘다(파일을 쓰지 않음).
라벨은 규격 이탈 기준이지 균일도가 아니므로 참고용이다. 스케일된 값의 단위·절대값은 해석하지 않는다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pvd_core as pc  # noqa: E402

DATA_CSV = ROOT / "data" / pc.CSV_NAME
CRITERIA_PATH = ROOT / "outputs" / "criteria.json"
OUT_JSON = ROOT / "outputs" / "pdf_check_numbers.json"
OUT_MD = ROOT / "outputs" / "pdf_check_numbers.md"
METRICS = ("thickness", "resistance")
TARGET = "hold_measurement"
FOCUS_EQUIPMENT = ("equipment_5", "equipment_6", "equipment_10")
GROUPS = ("ours_only", "both", "sigma_only", "neither")
GROUP_KO = {"ours_only": "우리 규칙만", "both": "둘 다", "sigma_only": "일반 3σ만", "neither": "둘 다 아님"}
SCOPES = ("train", "test", "all")
SCOPE_KO = {"train": "학습 구간", "test": "평가 구간", "all": "전체(학습+평가)"}
NOTE = "보고용 계산. 채택한 기준(outputs/criteria.json)과 판정 규칙은 바꾸지 않는다."
SOURCE = ("데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; "
          "Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)")


class CheckError(RuntimeError):
    pass


def decision_without_outlier_rule(metric_result: dict, band: dict) -> str:
    """judge_metric 결과에서 '한 점 이탈' 규칙만 없을 때의 지표 판정(지표 B 와 보류 구간, 결측 규칙은 그대로)."""
    if metric_result["decision"] == "hold_missing":
        return "hold_missing"
    B = metric_result["B"]
    if B > band["upper"]:
        return "anomaly"
    if band["lower"] <= B <= band["upper"]:
        return "hold_borderline"
    return "normal"


def wafer_without_outlier_rule(res: dict, crit: dict) -> dict:
    per = {k: decision_without_outlier_rule(res[k], crit[k]["final_threshold"]["hold_band"]) for k in METRICS}
    return {"per_metric": per, "wafer": max(per.values(), key=lambda d: pc.SEVERITY[d])}


def sigma_alarm(b_by_metric: dict, train: np.ndarray) -> np.ndarray:
    """alert_comparison 의 method_A 와 같은 정의: 지표별 학습 구간 B 평균 + ALERT_SIGMA_K×표준편차(ddof=1) 초과."""
    alarm = np.zeros(len(train), bool)
    for b in b_by_metric.values():
        tr = b[train & np.isfinite(b)]
        limit = tr.mean() + pc.ALERT_SIGMA_K * tr.std(ddof=1)
        alarm |= np.isfinite(b) & (b > limit)
    return alarm


def crosstab(ours: np.ndarray, sigma: np.ndarray, bad: np.ndarray, bad_tr: np.ndarray, mask: np.ndarray) -> dict:
    groups = {"ours_only": ours & ~sigma, "both": ours & sigma, "sigma_only": ~ours & sigma, "neither": ~ours & ~sigma}
    return {g: {"n": int((m & mask).sum()), "bad_overall": int((m & mask & (bad == 1)).sum()),
                "bad_thickness_or_resistance": int((m & mask & bad_tr).sum())} for g, m in groups.items()}


def analyze(df, cols: dict, crit: dict) -> dict:
    win = pc.train_window(df)
    train_all, test_all = np.asarray(win["train_mask"], bool), np.asarray(win["test_mask"], bool)
    if (int(train_all.sum()), int(test_all.sum())) != (crit["train_window"]["n_train"], crit["train_window"]["n_test"]):
        raise CheckError("학습/평가 구간 크기가 criteria.json 과 다르다")
    sel = train_all | test_all
    equip_col = pc.find_col(df, "equipment") or pc.find_col(df, "machine")
    id_col = pc.find_col(df, "wafer_id")
    T = pc.points(df, cols["thickness"]).to_numpy()[sel]
    R = pc.points(df, cols["resistance"]).to_numpy()[sel]
    eq = df[equip_col].to_numpy()[sel] if equip_col is not None else None
    ids = df[id_col].astype(str).to_numpy()[sel] if id_col is not None else np.arange(int(sel.sum())).astype(str)
    train = train_all[sel]
    results = pc.judge_many(T, R, crit, eq)

    # 재현 확인: criteria.json 의 실데이터 판정·경보·검토 수와 같아야 한다
    counts = pc.summarize_judgements(results)["wafer_decision"]["counts"]
    if counts != crit["real_data_judgement"]["wafer_decision"]["counts"]:
        raise CheckError(f"실데이터 판정 건수가 criteria.json 과 다르다: {counts}")
    b_by_metric = {k: np.asarray(pc.compute_metric(crit[k]["metric"], pc.points(df, cols[k]), win["train_mask"]),
                                 float)[sel] for k in METRICS}
    sigma = sigma_alarm(b_by_metric, train)
    if int(sigma.sum()) != crit["alert_comparison"]["method_A"]["alarm_count"]:
        raise CheckError(f"일반 3σ 경보 수가 criteria.json 과 다르다: {int(sigma.sum())}")
    ours = np.array([pc.needs_human_review(r["wafer_decision"]) for r in results], bool)
    if int(ours.sum()) != crit["triage"]["review_count"]:
        raise CheckError(f"사람 검토 수가 criteria.json 과 다르다: {int(ours.sum())}")

    # '한 점 이탈' 규칙을 뺀 다시 판정이 이 규칙과 무관한 지표 판정을 그대로 재현하는지(구현 확인)
    for r in results:
        for k in METRICS:
            if r[k]["decision"] != "hold_measurement":
                got = decision_without_outlier_rule(r[k], crit[k]["final_threshold"]["hold_band"])
                if got != r[k]["decision"]:
                    raise CheckError(f"다시 판정 구현 확인 실패: {k} {r[k]['decision']} -> {got}")

    # a. hold_measurement 웨이퍼: 한 점 이탈 규칙이 없다면
    hm = [i for i, r in enumerate(results) if r["wafer_decision"] == TARGET]
    a_rows = []
    for i in hm:
        alt = wafer_without_outlier_rule(results[i], crit)
        a_rows.append({"wafer_id": ids[i], "equipment": None if eq is None else str(eq[i]),
                       "window": "train" if train[i] else "test",
                       "original": {k: results[i][k]["decision"] for k in METRICS},
                       "without_rule": alt["per_metric"], "without_rule_wafer": alt["wafer"]})
    a_counts = {d: sum(1 for x in a_rows if x["without_rule_wafer"] == d) for d in pc.DECISIONS}

    # b. 교차(학습/평가/전체), 규격 Bad
    labels = cols["labels"]
    bad = pc.to_bad(df[labels["overall"]]).to_numpy()[sel]
    bad_tr = np.zeros(len(bad), bool)
    for k in METRICS:
        bad_tr |= pc.to_bad(df[labels[k]]).to_numpy()[sel] == 1
    masks = {"train": train, "test": ~train, "all": np.ones(len(train), bool)}
    b_tab = {s: {"n": int(m.sum()), **crosstab(ours, sigma, bad, bad_tr, m)} for s, m in masks.items()}

    # c. 비저항 ÷ (두께 × 면저항): 파일의 모든 행, 17점 전체를 한데 모아
    c_res = None
    if cols.get("resistivity"):
        P = pc.points(df, cols["resistivity"]).to_numpy()
        TT, RR = pc.points(df, cols["thickness"]).to_numpy(), pc.points(df, cols["resistance"]).to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = P / (TT * RR)
        ratio[~np.isfinite(ratio)] = np.nan
        flat = ratio[np.isfinite(ratio)]
        by_pos = np.nanstd(ratio, axis=0, ddof=1) / np.abs(np.nanmean(ratio, axis=0))
        c_res = {"n_values": int(flat.size), "n_rows": int(len(ratio)),
                 "rel_std_all_points": float(flat.std(ddof=1) / abs(flat.mean())),
                 "rel_std_by_position_max": float(np.nanmax(by_pos)),
                 "rel_std_by_position_min": float(np.nanmin(by_pos))}

    # d. hold_measurement 장비별, 5·6·10번 장비 중 학습 구간
    by_eq = pc.summarize_judgements(results)["hold_measurement_by_equipment"]
    focus = [x for x in a_rows if x["equipment"] in FOCUS_EQUIPMENT]
    d_res = {"by_equipment": by_eq, "total": len(a_rows), "focus_equipment": list(FOCUS_EQUIPMENT),
             "focus_n": len(focus), "focus_train_n": sum(1 for x in focus if x["window"] == "train"),
             "focus_by_equipment": {e: {"n": sum(1 for x in focus if x["equipment"] == e),
                                        "train": sum(1 for x in focus if x["equipment"] == e and x["window"] == "train")}
                                    for e in FOCUS_EQUIPMENT}}

    # e. 최종 기준 UCL 초과 웨이퍼 수(지표별, 학습/평가 구간). criteria.json 의 log_3sigma 초과 비율 × 표본 수와 대조
    e_res = {}
    for k in METRICS:
        b, fin = b_by_metric[k], np.isfinite(b_by_metric[k])
        ucl = crit[k]["final_threshold"]["ucl"]
        th, alt = crit[k]["threshold"], crit[k]["threshold"]["alternatives"]["log_3sigma"]
        row = {"ucl": ucl, "ucl_equals_log_3sigma": ucl == alt["ucl"]}
        for w, mask, n_key, r_key in (("train", train, "n_train", "exceed_rate_train"),
                                      ("test", ~train, "n_test", "exceed_rate_test")):
            vals = b[mask & fin]
            count, n = int((vals > ucl).sum()), int(vals.size)
            expected = alt[r_key] * th[n_key]
            if n != th[n_key] or abs(expected - round(expected)) > 1e-6 or count != round(expected):
                raise CheckError(f"e. {k} {w} UCL 초과 {count}/{n}가 criteria.json "
                                 f"({r_key} {alt[r_key]} × {n_key} {th[n_key]} = {expected})과 다르다")
            row[w] = {"exceed": count, "n": n, "criteria_rate": alt[r_key], "criteria_n": th[n_key],
                      "criteria_count": int(round(expected))}
        e_res[k] = row

    return {
        "note": NOTE,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "criteria_rule_fingerprint": crit["rule_fingerprint"]["value"],
        "scope": f"학습+평가 구간 {int(sel.sum())}장 ({crit['train_window']['method']}, 학습 {int(train.sum())} / "
                 f"평가 {int((~train).sum())})",
        "reproduction_check": {"wafer_decision_counts": counts, "sigma_alarm_count": int(sigma.sum()),
                               "review_count": int(ours.sum()), "passed": True},
        "a_hold_measurement_without_outlier_rule": {
            "rule_removed": (f"judge_metric 두 번째 규칙: 최대 |z| ≥ {pc.JUDGE_Z_OUTLIER:g} 이고 그 점을 뺀 B < "
                             "hold_band.lower → hold_measurement"),
            "rejudge": "지표 B 와 hold_band 로만 다시 판정(B > upper: anomaly, lower ≤ B ≤ upper: hold_borderline, "
                       "B < lower: normal, 결측 3점 이상 hold_missing 은 그대로). 웨이퍼 = 두 지표 중 심각도 높은 쪽",
            "n": len(a_rows), "counts": a_counts, "wafers": a_rows},
        "b_crosstab": {"definition": {"ours": "needs_human_review(웨이퍼 판정)", "sigma": pc.ALERT_DEFINITIONS["method_A"],
                                      "bad_overall": "quality_overall 라벨 Bad(참고용, 규격 이탈 기준)",
                                      "bad_thickness_or_resistance": "quality_thickness 나 quality_resistance 가 Bad"},
                       **b_tab},
        "c_resistivity_ratio": c_res,
        "d_hold_measurement_equipment": d_res,
        "e_final_ucl_exceed": {
            "definition": ("지표 B 가 최종 기준 UCL(criteria.json final_threshold.ucl)보다 큰 웨이퍼 수. B 가 있는 웨이퍼만 셈. "
                           "criteria.json threshold.alternatives.log_3sigma 의 exceed_rate × threshold.n_train·n_test 와 대조"),
            **e_res},
        "source": SOURCE,
    }


def write_md(res: dict, path: Path) -> None:
    a, b, c, d = (res["a_hold_measurement_without_outlier_rule"], res["b_crosstab"], res["c_resistivity_ratio"],
                  res["d_hold_measurement_equipment"])
    L = ["# PDF 숫자 다시 계산(실데이터)", "", f"> {res['note']}", "",
         f"- 생성 시각: {res['created_at']}", f"- 기준 파일 규칙 지문: {res['criteria_rule_fingerprint']}",
         f"- 범위: {res['scope']}",
         f"- 재현 확인(criteria.json 과 같음): 판정 {res['reproduction_check']['wafer_decision_counts']}, "
         f"일반 3σ 경보 {res['reproduction_check']['sigma_alarm_count']}장, 사람 검토 {res['reproduction_check']['review_count']}장",
         "", "## a. hold_measurement 웨이퍼에서 '한 점 이탈' 규칙이 없다면", "",
         f"- 뺀 규칙: {a['rule_removed']}", f"- 다시 판정: {a['rejudge']}", "",
         f"- 대상 {a['n']}장 → " + ", ".join(f"{k} {v}장" for k, v in a["counts"].items() if v), "",
         "| 웨이퍼 | 장비 | 구간 | 원래(두께/면저항) | 규칙 없이(두께/면저항) | 규칙 없이 웨이퍼 |", "|---|---|---|---|---|---|"]
    for x in a["wafers"]:
        L.append(f"| {x['wafer_id']} | {x['equipment']} | {SCOPE_KO[x['window']]} | "
                 f"{x['original']['thickness']} / {x['original']['resistance']} | "
                 f"{x['without_rule']['thickness']} / {x['without_rule']['resistance']} | {x['without_rule_wafer']} |")
    L += ["", "## b. 우리 규칙과 일반 3σ 교차, 규격 Bad", "",
          f"- 우리 규칙: {b['definition']['ours']}", f"- 일반 3σ: {b['definition']['sigma']}",
          f"- 규격 Bad: {b['definition']['bad_overall']}. 괄호는 {b['definition']['bad_thickness_or_resistance']}인 장수", "",
          "| 구간 | 장수 | " + " | ".join(GROUP_KO[g] for g in GROUPS) + " |", "|---|---|" + "---|" * len(GROUPS)]
    for s in SCOPES:
        L.append(f"| {SCOPE_KO[s]} | {b[s]['n']} | " + " | ".join(
            f"{b[s][g]['n']}장 (Bad {b[s][g]['bad_overall']}, 두께·면저항 Bad {b[s][g]['bad_thickness_or_resistance']})"
            for g in GROUPS) + " |")
    L += ["", "## c. 비저항 ÷ (두께 × 면저항)의 상대 표준편차", ""]
    if c is None:
        L.append("- 비저항 17점 칼럼이 없어 계산하지 않음")
    else:
        L += [f"- 17점 전체를 한데 모아: {c['rel_std_all_points']:.6f} ({c['rel_std_all_points'] * 100:.4f}%), "
              f"값 {c['n_values']}개({c['n_rows']}행)",
              f"- 참고: 위치별 상대 표준편차 최소 {c['rel_std_by_position_min']:.6f}, 최대 {c['rel_std_by_position_max']:.6f}"]
    L += ["", "## d. hold_measurement 장비별", "", "| 장비 | 장수 |", "|---|---|"]
    L += [f"| {e} | {n} |" for e, n in d["by_equipment"].items()]
    L += ["", f"- 합계 {d['total']}장. {', '.join(d['focus_equipment'])}: {d['focus_n']}장, "
              f"그중 학습 구간 {d['focus_train_n']}장",
          "- 장비별: " + ", ".join(f"{e} {v['n']}장(학습 {v['train']})" for e, v in d["focus_by_equipment"].items())]
    e = res["e_final_ucl_exceed"]
    L += ["", "## e. 최종 기준 UCL 초과 웨이퍼 수", "", f"- {e['definition']}", "",
          "| 지표 | UCL | 학습 구간 | 평가 구간 | criteria.json(학습 / 평가) |", "|---|---|---|---|---|"]
    for k in METRICS:
        r = e[k]
        L.append(f"| {k} | {r['ucl']:.6f} | {r['train']['exceed']}/{r['train']['n']:,} | {r['test']['exceed']}/{r['test']['n']:,} | "
                 f"{r['train']['criteria_rate']} × {r['train']['criteria_n']} / {r['test']['criteria_rate']} × "
                 f"{r['test']['criteria_n']} |")
    L += ["", res["source"], ""]
    path.write_text("\n".join(L), encoding="utf-8")


def main() -> int:
    crit = json.loads(CRITERIA_PATH.read_text(encoding="utf-8"))
    if pc.md5_of(DATA_CSV) != crit["source"]["md5"]:
        print("오류: 실데이터 md5 가 criteria.json 기록과 다르다", file=sys.stderr)
        return 1
    df = pc.load_csv(DATA_CSV)
    try:
        res = analyze(df, pc.find_columns(df), crit)
    except (CheckError, pc.ColumnError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    OUT_JSON.write_text(json.dumps(pc.jsonable(res), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(res, OUT_MD)
    a, b, c, d = (res["a_hold_measurement_without_outlier_rule"], res["b_crosstab"], res["c_resistivity_ratio"],
                  res["d_hold_measurement_equipment"])
    print(f"재현 확인: {res['reproduction_check']}")
    print(f"a. hold_measurement {a['n']}장, 한 점 이탈 규칙 없이: {a['counts']}")
    for s in SCOPES:
        print(f"b. {SCOPE_KO[s]} {b[s]['n']}장: " + ", ".join(
            f"{GROUP_KO[g]} {b[s][g]['n']}(Bad {b[s][g]['bad_overall']}, 두께·면저항 Bad "
            f"{b[s][g]['bad_thickness_or_resistance']})" for g in GROUPS))
    if c is not None:
        print(f"c. 상대 표준편차(17점 전체) {c['rel_std_all_points']:.6f} = {c['rel_std_all_points'] * 100:.4f}%, "
              f"위치별 최소 {c['rel_std_by_position_min']:.6f} 최대 {c['rel_std_by_position_max']:.6f}")
    print(f"d. 장비별 {d['by_equipment']}; {d['focus_equipment']} {d['focus_n']}장, 학습 구간 {d['focus_train_n']}장 "
          f"{d['focus_by_equipment']}")
    e = res["e_final_ucl_exceed"]
    print("e. 최종 기준 UCL 초과(criteria.json 과 같음): " + "; ".join(
        f"{k} UCL {e[k]['ucl']:.6f} 학습 {e[k]['train']['exceed']}/{e[k]['train']['n']:,} "
        f"평가 {e[k]['test']['exceed']}/{e[k]['test']['n']:,}" for k in METRICS))
    print(f"-> {OUT_JSON}, {OUT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
