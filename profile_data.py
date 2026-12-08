"""실데이터 프로파일 + 균일도 지표·3σ 기준 확정.

python profile_data.py --csv data/apc_spc_AlCu_inputs_outputs.csv --out outputs [--force]

출력: <out>/data_profile.md, <out>/criteria.json, <out>/roles.json(없을 때만, --force 로 덮어씀)
주의: 이 스크립트는 실데이터 전용. 테스트용 합성 데이터는 tests/ 에서만 다룬다.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import pvd_core as pc

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except AttributeError:
        pass


def fmt(x, nd=4):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "NA"
    if isinstance(x, float):
        return f"{x:.{nd}g}"
    return str(x)


def basic_profile(df, cols, md5, md5_ok):
    miss = df.isna().mean().sort_values(ascending=False)
    const = [c for c in df.columns if df[c].nunique(dropna=False) <= 1]
    labels = {k: df[c].value_counts(dropna=False).to_dict() for k, c in cols["labels"].items()}
    meta = {}
    for n in pc.ID_NAMES:
        c = pc.find_col(df, n)
        if c is not None:
            meta[c] = int(df[c].nunique(dropna=True))
    wcol = pc.find_col(df, "wafer_id")
    dup = None
    if wcol is not None:
        dup = {
            "duplicated_rows": int(df[wcol].duplicated(keep=False).sum()),
            "duplicated_ids": int(df[wcol][df[wcol].duplicated(keep=False)].nunique()),
        }
    return {
        "n_rows": int(len(df)), "n_cols": int(df.shape[1]),
        "md5": md5, "md5_matches_zenodo": md5_ok,
        "missing_top10": {str(k): float(v) for k, v in miss.head(10).items()},
        "constant_columns": [str(c) for c in const],
        "label_distribution_raw": {k: {str(a): int(b) for a, b in v.items()} for k, v in labels.items()},
        "meta_nunique": meta,
        "wafer_id_duplicates": dup,
    }


def save_roles(df, cols, out: Path, force: bool) -> tuple[dict, str]:
    path = out / "roles.json"
    if path.exists() and not force:
        roles = json.loads(path.read_text(encoding="utf-8"))
        status = "기존 roles.json 유지 (덮어쓰려면 --force)"
    else:
        roles = pc.propose_roles(df, cols)
        path.write_text(json.dumps(roles, ensure_ascii=False, indent=2), encoding="utf-8")
        status = "roles.json 새로 저장 (confirmed=false, 사람 확인 필요)"
    pc.leakage_check(roles)
    return roles, status


def label_encoding(raw: pd.Series) -> str:
    vals = set(raw.dropna().unique().tolist())
    if vals and all(isinstance(v, str) for v in vals):
        return f"문자열 {sorted(vals)}"
    return f"숫자 {sorted(map(str, vals))} → 1=Bad 로 가정 (데이터 문서에 인코딩 명시 없음)"


def analyze_target(key, df, cols, scal, win, equip_col, label_col):
    X = pc.points(df, cols[key])
    verdict = scal["verdict"]
    metric = pc.select_metric(verdict)
    m = pc.compute_metric(metric, X, win["train_mask"])
    th = pc.threshold_check(m, win["train_mask"], win["test_mask"])
    ucl = th.get("ucl")
    if equip_col is not None and ucl is not None:
        eq = pc.equipment_check(m, win["train_mask"], df[equip_col], ucl)
        eq["column"] = equip_col
    else:
        eq = {"per_equipment_review": False, "note": "equipment/machine 컬럼 없음 또는 UCL 없음"}
    th["per_equipment_review"] = eq["per_equipment_review"]
    if label_col is not None and ucl is not None:
        la = pc.label_agreement(m, pc.to_bad(df[label_col]), ucl)
        la["label_column"] = label_col
        la["label_encoding"] = label_encoding(df[label_col])
        la["n_label_uninterpretable"] = int(pc.to_bad(df[label_col]).isna().sum() - df[label_col].isna().sum())
    else:
        la = {"roc_auc": None, "note": pc.LABEL_NOTE, "reason": "라벨 컬럼 없음"}
    prof = scal["profile"][key]
    return {
        "scaling_verdict": verdict,
        "metric": metric,
        "metric_definition": ("A_cv: 웨이퍼별 17점 std(ddof=1)/|mean|" if metric == "A_cv" else
                              "B_rel: 위치별 학습 구간 평균·표준편차로 표준화 후 웨이퍼별 std(ddof=1)"),
        "evidence": {
            "ratio_median_by_pos": scal["ratio_median_by_pos"],
            "ratio_rel_std_by_pos": scal["ratio_rel_std_by_pos"],
            "ratio_rel_std_max": scal["ratio_rel_std_max"],
            "ratio_median_max_min": scal["ratio_median_max_min"],
            "ratio_rel_iqr_by_pos_reference": scal.get("ratio_rel_iqr_by_pos_reference"),
            "profile_mean_by_pos": prof["mean_by_pos"],
            "profile_max_min_ratio": prof["profile_max_min_ratio"],
            "scaling_rule": scal["rule"],
            "limitations": scal["limitations"],
        },
        "missing": {"n_insufficient_points": pc.insufficient_count(X),
                    "n_metric_nan": int(np.isnan(np.asarray(m, float)).sum())},
        "metric_summary": {
            "train_quantiles": {q: float(np.nanquantile(np.asarray(m, float)[win["train_mask"]], q))
                                for q in (0.5, 0.9, 0.99, 0.999)} if win["n_train"] else None,
        },
        "threshold": th,
        "equipment": eq,
        "label_agreement": la,
        "position_stats": pc.position_stats(X, win["train_mask"]),
    }


def build_equipment_check_final(df, cols, win, crit, equip_col):
    """final_threshold 가 있는 대상만 규칙 A/B 장비별 점검. 지표는 criteria.json 에 기록된 지표 그대로."""
    out = {
        "rules": pc.EQF_RULES,
        "constants": {
            "EXPECTED_RATE": pc.EQF_EXPECTED_RATE, "MIN_EXPECTED": pc.EQF_MIN_EXPECTED,
            "WARN_QUANTILE": pc.EQF_WARN_QUANTILE, "BINOM_P0": pc.EQF_BINOM_P0,
            "ALPHA_FAMILY": pc.EQF_ALPHA_FAMILY,
        },
        "equipment_column": equip_col,
        "train_window": win["method"],
    }
    for key in ("thickness", "resistance"):
        ft = crit[key].get("final_threshold")
        if ft is None or equip_col is None:
            continue
        metric = crit[key]["metric"]
        m = pc.compute_metric(metric, pc.points(df, cols[key]), win["train_mask"])
        res = pc.equipment_check_final(m, win["train_mask"], win["test_mask"], df[equip_col], ft["ucl"])
        res["metric"] = metric
        out[key] = res
    if "thickness" in out:
        out["constants"]["N_EQUIPMENT"] = out["thickness"]["n_equipment"]
    return out


HUMAN_TARGET_FIELDS = ("final_threshold",)
HUMAN_TOP_FIELDS = ("notes",)


def carry_over_human_fields(prev: dict, crit: dict) -> list[str]:
    """사람이 정한 필드(final_threshold, notes)를 재실행 시 유지한다. 근거 값이 바뀌었으면 경고."""
    warns = []
    for f in HUMAN_TOP_FIELDS:
        if f in prev:
            crit[f] = prev[f]
    for key in ("thickness", "resistance"):
        for f in HUMAN_TARGET_FIELDS:
            ft = prev.get(key, {}).get(f)
            if ft is None:
                continue
            crit[key][f] = ft
            alt = crit[key]["threshold"].get("alternatives", {}).get(ft.get("method"), {})
            for k in ("ucl", "log_mean", "log_std"):
                if k in ft and k in alt and not np.isclose(ft[k], alt[k], rtol=1e-12, atol=0):
                    warns.append(f"{key}.{f}.{k}={ft[k]} 가 재계산 값 {alt[k]} 과 다름 — 사람 재확인 필요")
    return warns


def write_md(path: Path, prof, roles_status, roles, win, crit, csv):
    L = [f"# 데이터 프로파일: {Path(csv).name}", "",
         f"생성 시각: {crit['created_at']}", "",
         "> 공정 입력 변수(APC)는 변수별 무작위 배율로 스케일됨. 절대값·단위·물리적 크기를 해석하지 말 것.", "",
         "## 1. 기본 프로파일", "",
         f"- 행 {prof['n_rows']} / 열 {prof['n_cols']}",
         f"- md5 `{prof['md5']}` — Zenodo 표기와 {'일치' if prof['md5_matches_zenodo'] else '**불일치**'}",
         "", "### 결측률 상위 10", "", "| 컬럼 | 결측률 |", "|---|---|"]
    L += [f"| {k} | {v:.2%} |" for k, v in prof["missing_top10"].items()]
    L += ["", f"### 상수 컬럼 ({len(prof['constant_columns'])}개)", "",
          ", ".join(prof["constant_columns"]) or "(없음)", "", "### 라벨 분포 (원값)", ""]
    for k, v in prof["label_distribution_raw"].items():
        L.append(f"- {k}: {v}")
    L += ["", "### 메타 고유값 수", ""] + [f"- {k}: {v}" for k, v in prof["meta_nunique"].items()]
    L += ["", f"- wafer_id 중복: {prof['wafer_id_duplicates']}", "",
          "## 2. 역할 제안", "", f"- {roles_status}"]
    L += [f"- {k}: {len(roles.get(k, []))}개" for k in ("inputs", "targets", "labels", "derived", "ids", "time", "unassigned")]
    if roles.get("unassigned"):
        L.append(f"- unassigned 목록: {', '.join(map(str, roles['unassigned']))}")
    L += ["", "## 3. 학습 구간", "", f"- 방법: {win['method']}",
          f"- n_train {win['n_train']} / n_test {win['n_test']}"]
    if win.get("train_range"):
        L.append(f"- 학습 {win['train_range'][0]} ~ {win['train_range'][1]}")
    if win.get("test_range"):
        L.append(f"- 평가 {win['test_range'][0]} ~ {win['test_range'][1]}")
    L += [f"- 한계: {x}" for x in win["limitations"]]
    for key, name in (("thickness", "두께"), ("resistance", "면저항")):
        t = crit[key]
        ev, th, eq, la = t["evidence"], t["threshold"], t["equipment"], t["label_agreement"]
        L += ["", f"## 4~7. {name}", "",
              f"### 스케일링 판정: **{t['scaling_verdict']}** → 지표 **{t['metric']}**", "",
              f"- 비율 상대표준편차 최대 {fmt(ev['ratio_rel_std_max'])}, 비율 중앙값 최대/최소 {fmt(ev['ratio_median_max_min'])}",
              f"- 평균 프로파일 최대/최소 {fmt(ev['profile_max_min_ratio'])}", "",
              "| 위치 | 비율 중앙값 | 비율 상대표준편차 | 비율 IQR/중앙값(참고) |", "|---|---|---|---|"]
        med = ev["ratio_median_by_pos"] or [None] * pc.N_POINTS
        rs = ev["ratio_rel_std_by_pos"] or [None] * pc.N_POINTS
        iq = ev["ratio_rel_iqr_by_pos_reference"] or [None] * pc.N_POINTS
        for i in range(pc.N_POINTS):
            L.append(f"| {i + 1} | {fmt(med[i], 6)} | {fmt(rs[i])} | {fmt(iq[i])} |")
        L += [f"- 결측 규칙으로 제외: {t['missing']['n_insufficient_points']}행, 지표 NaN 총 {t['missing']['n_metric_nan']}행", "",
              f"### 3σ 판정: **{th['decision']}**", "",
              f"- UCL {fmt(th.get('ucl'))}, 학습 왜도 {fmt(th.get('skew_train'))}",
              f"- 초과율 학습 {fmt(th.get('exceed_rate_train'))} ({th.get('exceed_count_train')}건) / "
              f"평가 {fmt(th.get('exceed_rate_test'))} ({th.get('exceed_count_test')}건)",
              f"- drift_suspected: {th.get('drift_suspected')}"]
        for an, a in (th.get("alternatives") or {}).items():
            L.append(f"- 대안 {an}: {a}")
        L += ["", f"### 장비별 점검 ({eq.get('column', '-')}) — per_equipment_review: {eq['per_equipment_review']}", ""]
        if eq.get("per_equipment"):
            L += ["| 장비 | n | 학습 평균 | 초과율 | 플래그 |", "|---|---|---|---|---|"]
            for p in eq["per_equipment"]:
                L.append(f"| {p['equipment']} | {p['n']} | {fmt(p['train_mean'])} | {fmt(p['exceed_rate'])} | {p['flag']} |")
        L += ["", "### 라벨 정합 (참고용)", "", f"- {la['note']}",
              f"- 라벨: {la.get('label_column')} / 인코딩: {la.get('label_encoding')}",
              f"- ROC-AUC: {fmt(la.get('roc_auc'))}", f"- 교차표: {la.get('crosstab')}"]
    L += ["", "## 판정 규칙", ""] + [f"- {k}: {v}" for k, v in pc.RULES.items()]
    L += ["", f"- 표현 규칙: {pc.WORDING_RULE}", "",
          "데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; "
          "Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)", ""]
    path.write_text("\n".join(L), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--force", action="store_true", help="roles.json 덮어쓰기")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    md5 = pc.md5_of(a.csv)
    df, load_info = pc.load_csv(a.csv, return_info=True)
    print(f"[0] 로드: 구분자 {load_info['sep']!r}, 건너뛴 제목 줄 {load_info['title_line']!r}")
    try:
        cols = pc.find_columns(df)
    except pc.ColumnError:
        return 3

    prof = basic_profile(df, cols, md5, md5 == pc.ZENODO_MD5)
    print(f"[1] {prof['n_rows']}행 {prof['n_cols']}열, md5 일치={prof['md5_matches_zenodo']}")
    print(f"    라벨 컬럼: {cols['labels']}")
    print(f"    비저항 17점: {'있음' if cols['resistivity'] else '없음'}")

    roles, roles_status = save_roles(df, cols, out, a.force)
    print(f"[2] {roles_status}; leakage_check 통과")

    win = pc.train_window(df)
    print(f"[3] 학습 구간: {win['method']} (train {win['n_train']}, test {win['n_test']}) 한계={win['limitations']}")

    scal = pc.scaling_check(df, cols)
    print(f"[4] 스케일링 판정: {scal['verdict']} (비율 상대표준편차 최대 {fmt(scal['ratio_rel_std_max'])}, "
          f"중앙값 최대/최소 {fmt(scal['ratio_median_max_min'])})")

    equip_col = pc.find_col(df, "equipment") or pc.find_col(df, "machine")
    crit = {
        "source": {
            "csv": str(Path(a.csv).as_posix()), "md5": md5,
            "md5_matches_zenodo": md5 == pc.ZENODO_MD5, "zenodo_md5": pc.ZENODO_MD5,
            "license": "CC BY 4.0",
            "citation": "Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482",
            "zenodo_doi": "10.5281/zenodo.23442538",
            "load": load_info,
        },
        "train_window": {k: v for k, v in win.items() if not k.endswith("_mask")},
        "missing_rule": pc.RULES["missing"],
        "constants": pc.CONSTANTS,
        "rules": pc.RULES,
    }
    for key, lab in (("thickness", "thickness"), ("resistance", "resistance")):
        crit[key] = analyze_target(key, df, cols, scal, win, equip_col, cols["labels"].get(lab))
        th = crit[key]["threshold"]
        print(f"[5-7] {key}: 지표 {crit[key]['metric']}, {th['decision']}, UCL {fmt(th.get('ucl'))}, "
              f"왜도 {fmt(th.get('skew_train'))}, 초과율 학습 {fmt(th.get('exceed_rate_train'))} / "
              f"평가 {fmt(th.get('exceed_rate_test'))}, drift={th.get('drift_suspected')}, "
              f"장비검토={th.get('per_equipment_review')}, AUC={fmt(crit[key]['label_agreement'].get('roc_auc'))}")
    crit["wording_rule"] = pc.WORDING_RULE
    crit["created_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    prev_path = out / "criteria.json"
    if prev_path.exists():
        prev = json.loads(prev_path.read_text(encoding="utf-8"))
        for w in carry_over_human_fields(prev, crit):
            print(f"[경고] {w}")
    for key in ("thickness", "resistance"):
        ft = crit[key].get("final_threshold")
        if ft is not None and ft.get("method") == "log_3sigma":
            m = pc.compute_metric(crit[key]["metric"], pc.points(df, cols[key]), win["train_mask"])
            ft["hold_band"] = pc.bootstrap_hold_band(m, win["train_mask"])
            print(f"[hold_band] {key}: {fmt(ft['hold_band']['lower'])} ~ {fmt(ft['hold_band']['upper'])}")
    if any("final_threshold" in crit[k] for k in ("thickness", "resistance")):
        crit["equipment_check_final"] = build_equipment_check_final(df, cols, win, crit, equip_col)
    if all("hold_band" in crit[k].get("final_threshold", {}) for k in ("thickness", "resistance")):
        sel = np.asarray(win["train_mask"], bool) | np.asarray(win["test_mask"], bool)
        scope = f"학습+평가 구간 전체 ({win['method']} 분할의 합집합)"
        results = pc.judge_many(
            pc.points(df, cols["thickness"]).to_numpy()[sel],
            pc.points(df, cols["resistance"]).to_numpy()[sel],
            crit,
            df[equip_col].to_numpy()[sel] if equip_col is not None else None,
        )
        rj = pc.summarize_judgements(results)
        crit["real_data_judgement"] = {
            "scope": scope,
            "rule": pc.RULES["judge_wafer"],
            "equipment_column": equip_col,
            **rj,
        }
        print(f"[real_data_judgement] n={rj['n']} {rj['wafer_decision']['counts']}")
        b_by_metric = {k: np.asarray(pc.compute_metric(crit[k]["metric"], pc.points(df, cols[k]),
                                                       win["train_mask"]), float)[sel]
                       for k in ("thickness", "resistance")}
        ac = pc.alert_comparison(b_by_metric, np.asarray(win["train_mask"], bool)[sel], results)
        crit["alert_comparison"] = {"scope": scope, **ac}
        crit["triage"] = {"scope": scope, **pc.triage(results)}
        print(f"[alert_comparison] A 경보 {ac['method_A']['alarm_count']}, "
              f"B 사람에게 {ac['method_B']['to_human_count']}")

    crit["rule_fingerprint"] = pc.rule_fingerprint()
    (out / "criteria.json").write_text(json.dumps(pc.jsonable(crit), ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    write_md(out / "data_profile.md", prof, roles_status, roles, win, crit, a.csv)
    print(f"저장: {out / 'criteria.json'}, {out / 'data_profile.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
