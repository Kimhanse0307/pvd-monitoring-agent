"""에이전트 도구 5개 (CLI).

사용: python agent_tools.py <도구이름> [인자] --reason "<이 도구를 고른 이유>"
  get_judgement         --wafer <ID>
  get_neighbor_trend    --wafer <ID> [--n N]          (N 기본 5, 1~20)
  get_equipment_profile --equipment <ID>
  get_position_pattern  --wafer <ID>
  search_process_docs   --query "<검색어>" [--k 3]    (k 1~10)
  --reason 은 모든 도구에 필수다. 비어 있거나 없으면 오류. 출력 JSON 의 "reason" 에 그대로 담는다.

- 출력: UTF-8 JSON 한 개를 stdout 으로. 오류도 {"error": "..."} JSON, 종료 코드 1.
- 읽는 파일: 아래 SAMPLE_PATH, CRITERIA_PATH, DOCS_DIR/DOCS_PATTERN 뿐이다. 다른 경로는 열지 않는다.
- 판정은 pvd_core.judge_with_rule_check 결과만 쓴다. 판정 로직을 새로 만들지 않고,
  장비 문제·측정 오류·재가동 여부도 정하지 않는다.
- 웨이퍼 값은 가상 샘플(synthetic_sample), 기준값은 실데이터로 정한 기준(real_data_criteria)이다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

import pvd_core as pc
from make_sample import EDGE_POSITIONS   # 가장자리 위치: 기존 상수 재사용 (중심 정의는 없음)

# ---------------------------------------------------------------------------
# 읽기 허용 경로 (이 셋 외에는 열지 않는다)
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "samples" / "sample_wafers_SYNTHETIC.csv"
CRITERIA_PATH = ROOT / "outputs" / "criteria.json"
DOCS_DIR = ROOT / "docs"
DOCS_PATTERN = "DOC-0*.md"

# 도구 인자 범위 (판정 규칙이 아님)
NEIGHBOR_N_DEFAULT = 5
NEIGHBOR_N_MAX = 20
SEARCH_K_DEFAULT = 3
SEARCH_K_MAX = 10
REASON_ERROR = "--reason에 이 도구를 고른 이유를 한 줄로 적어 다시 호출하세요"
# 점수에서 빼는 조사·어미 bigram
SEARCH_STOP_BIGRAMS = frozenset({
    "에서", "으로", "에게", "부터", "까지", "이다", "한다", "하는", "하다", "있다", "된다", "이나", "거나",
    "하지", "않는", "는다",
})

# 출력 주석 (도구 출력에 그대로 넣는다)
EDGE_DEFINITION = {
    "positions": sorted(int(p) for p in EDGE_POSITIONS),
    "source": "synthetic_sample_design",
    "note": "가상 샘플 설계 기준이며 실제 측정점 배치로 확인하지 않음",
}
CONSECUTIVE_RISE_NOTE = "크기와 무관한 증가 횟수다. 추세 근거로 쓸 때는 B 값 수준과 판정을 함께 본다."

METRICS = ("thickness", "resistance")
COLS = {"thickness": [f"RAW_VALUE_t_{i}" for i in range(1, pc.N_POINTS + 1)],
        "resistance": [f"RAW_VALUE_r_{i}" for i in range(1, pc.N_POINTS + 1)]}
Z_OUTLIER = pc.JUDGE_Z_OUTLIER     # |z| ≥ 이 값인 위치를 이탈 위치로 표시 (judge_wafer 와 같은 값)
SRC_SAMPLE = "synthetic_sample"
SRC_CRITERIA = "real_data_criteria"


class ToolError(Exception):
    pass


# ---------------------------------------------------------------------------
# 입력 (허용 경로 확인 후 읽기)
# ---------------------------------------------------------------------------
def _allowed(path) -> Path:
    p = Path(path).resolve()
    fixed = {SAMPLE_PATH.resolve(), CRITERIA_PATH.resolve()}
    if p in fixed or (p.parent == DOCS_DIR.resolve() and p.match(DOCS_PATTERN)):
        return p
    raise ToolError(f"읽기 허용 목록 밖의 경로: {p.name}")


@lru_cache(maxsize=1)
def _criteria() -> dict:
    with open(_allowed(CRITERIA_PATH), encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _wafers() -> pd.DataFrame:
    df = pc.load_sample(_allowed(SAMPLE_PATH))
    df["_time"] = pd.to_datetime(df["runstart"])
    return df.sort_values(["_time", "wafer_id"], kind="stable").reset_index(drop=True)


@lru_cache(maxsize=1)
def _rule_check() -> dict:
    return pc.rule_check(_criteria())


@lru_cache(maxsize=1)
def _judged() -> dict:
    """wafer_id → pvd_core.judge_with_rule_check 결과."""
    crit, check = _criteria(), _rule_check()
    out = {}
    for _, row in _wafers().iterrows():
        v = _values(row)
        out[row["wafer_id"]] = pc.judge_with_rule_check(v["thickness"], v["resistance"], crit,
                                                        row["equipment"], check=check)
    return out


@lru_cache(maxsize=1)
def _docs() -> list:
    return [_parse_doc(_allowed(p).read_text(encoding="utf-8")) for p in sorted(DOCS_DIR.glob(DOCS_PATTERN))]


def clear_cache() -> None:
    for f in (_criteria, _wafers, _rule_check, _judged, _docs):
        f.cache_clear()


def _values(row) -> dict:
    return {m: row[COLS[m]].to_numpy(float) for m in METRICS}


def _row(wafer_id: str):
    df = _wafers()
    hit = df[df["wafer_id"] == wafer_id]
    if hit.empty:
        raise ToolError(f"wafer_id {wafer_id!r} 가 가상 샘플에 없음")
    return hit.iloc[0]


def _z(values, m: str) -> np.ndarray:
    return pc.z_scores(values, _criteria()[m]["position_stats"])


def _outlier_positions(z) -> list:
    return [i + 1 for i, v in enumerate(z) if np.isfinite(v) and abs(v) >= Z_OUTLIER]


def _rule_fp() -> dict:
    c = _rule_check()
    out = {"match": c["match"], "stored": c["stored"], "current": c["current"]}
    if not c["match"]:
        out["message"] = pc.RULE_MISMATCH_MESSAGE
    return out


def _reason(m: str, r: dict) -> str:
    """judge_wafer 결과 값을 문장으로 옮긴다(판정을 다시 하지 않음)."""
    d = r["decision"]
    band = _criteria()[m]["final_threshold"]["hold_band"]

    def f(x, nd=4):
        return "-" if x is None else f"{x:.{nd}f}"

    if d == pc.RULE_MISMATCH:
        return "규칙 불일치로 판정 중단"
    if d == "hold_missing":
        return f"결측 {r['n_missing']}점 (기준: {pc.JUDGE_MISSING_HOLD}점 이상이면 보류)"
    if d == "hold_measurement":
        return (f"최대 |z| {f(r['max_abs_z'], 2)} (위치 {r['max_abs_z_position']}) ≥ {pc.JUDGE_Z_OUTLIER:g} 이고, "
                f"그 점을 뺀 B {f(r['B_without_max'])} < 보류 하한 {f(band['lower'])}")
    if d == "anomaly":
        return f"B {f(r['B'])} > 보류 상한 {f(band['upper'])}"
    if d == "hold_borderline":
        return f"B {f(r['B'])} 가 보류 구간 [{f(band['lower'])}, {f(band['upper'])}] 안"
    text = f"B {f(r['B'])} < 보류 하한 {f(band['lower'])}"
    return text + (f" ({r['note']})" if r.get("note") else "")


# ---------------------------------------------------------------------------
# 도구 1: get_judgement
# ---------------------------------------------------------------------------
def get_judgement(wafer: str) -> dict:
    row = _row(wafer)
    res = _judged()[wafer]
    crit = _criteria()
    metrics = {}
    for m in METRICS:
        r = res[m]
        metrics[m] = {k: r[k] for k in ("decision", "B", "n_points_used", "n_missing", "max_abs_z",
                                        "max_abs_z_position", "B_without_max", "note")}
        metrics[m]["reason"] = _reason(m, r)
    return {
        "tool": "get_judgement",
        "data_source": SRC_SAMPLE,
        "wafer_id": wafer,
        "equipment": row["equipment"],
        "runstart": row["runstart"],
        "wafer_decision": res["wafer_decision"],
        "needs_human_review": pc.needs_human_review(res["wafer_decision"]),
        "equipment_warning": res["equipment_warning"],
        "human_checkpoints": res["human_checkpoints"],
        "metrics": metrics,
        "criteria": {
            "source": SRC_CRITERIA,
            **{m: {"ucl": crit[m]["final_threshold"]["ucl"],
                   "hold_band": {k: crit[m]["final_threshold"]["hold_band"][k] for k in ("lower", "upper")}}
               for m in METRICS},
        },
        "rules": _judge_rules(),
        "rule_fingerprint": _rule_fp(),
    }


def _judge_rules() -> dict:
    """판정 규칙 상수. 값은 pvd_core.CONSTANTS 에서 그대로 읽는다(여기서 숫자를 새로 정하지 않음)."""
    c = pc.CONSTANTS
    return {
        "source": "pvd_core.CONSTANTS",
        "z_outlier_threshold": c["JUDGE_Z_OUTLIER"],          # 측정 오류 의심 |z| 기준
        "missing_hold_min_points": c["JUDGE_MISSING_HOLD"],   # 결측 보류 최소 점 수
        "n_points": c["N_POINTS"],                            # 측정점 수
    }


# ---------------------------------------------------------------------------
# 도구 2: get_neighbor_trend
# ---------------------------------------------------------------------------
def _rise_count(bs: list) -> int:
    """마지막(대상) 웨이퍼에서 끝나는, B 가 직전보다 계속 커진 구간의 웨이퍼 수. 대상 B 가 없으면 0."""
    if bs[-1] is None:
        return 0
    count = 1
    for i in range(len(bs) - 1, 0, -1):
        if bs[i - 1] is None or not (bs[i] > bs[i - 1]):
            break
        count += 1
    return count


def get_neighbor_trend(wafer: str, n: int = NEIGHBOR_N_DEFAULT) -> dict:
    if not (1 <= n <= NEIGHBOR_N_MAX):
        raise ToolError(f"n 은 1~{NEIGHBOR_N_MAX} 이어야 함 (받은 값 {n})")
    row = _row(wafer)
    df = _wafers()
    same = df[df["equipment"] == row["equipment"]].reset_index(drop=True)
    k = int(same.index[same["wafer_id"] == wafer][0])
    window = same.iloc[max(0, k - n):k + 1]
    judged = _judged()
    items = []
    outliers = {m: [] for m in METRICS}
    for _, w in window.iterrows():
        res = judged[w["wafer_id"]]
        v = _values(w)
        mets = {}
        for m in METRICS:
            pos = _outlier_positions(_z(v[m], m))
            outliers[m].append(pos)
            mets[m] = {"B": res[m]["B"], "decision": res[m]["decision"], "outlier_positions": pos}
        items.append({"wafer_id": w["wafer_id"], "runstart": w["runstart"], "is_target": w["wafer_id"] == wafer,
                      "wafer_decision": res["wafer_decision"], "metrics": mets})
    rise = {m: _rise_count([it["metrics"][m]["B"] for it in items]) for m in METRICS}
    repeat = {}
    for m in METRICS:
        c = Counter(p for pos in outliers[m] for p in pos)
        repeat[m] = [{"position": p, "count": c[p]} for p in sorted(c) if c[p] >= 2]
    return {
        "tool": "get_neighbor_trend",
        "data_source": SRC_SAMPLE,
        "wafer_id": wafer,
        "equipment": row["equipment"],
        "n_requested": n,
        "n_previous_found": len(items) - 1,
        "wafers": items,
        "consecutive_rise_count": rise,
        "consecutive_rise_note": CONSECUTIVE_RISE_NOTE,
        "repeat_positions": repeat,
        "definitions": {
            "neighbors": "같은 장비에서 runstart 기준 대상 직전 웨이퍼들 (시간순, 마지막이 대상)",
            "outlier_positions": f"위치별 z(학습 구간 position_stats 기준)의 |z| ≥ {Z_OUTLIER:g} 인 위치 (1부터)",
            "consecutive_rise_count": "대상 웨이퍼에서 끝나는, B 가 직전 웨이퍼보다 계속 커진 구간의 웨이퍼 수 "
                                      "(대상 포함, 이 목록 안에서만 셈. 대상 B 가 없으면 0)",
            "repeat_positions": f"이 목록 안에서 |z| ≥ {Z_OUTLIER:g} 가 2장 이상 나온 위치와 장수",
        },
        "rule_fingerprint": _rule_fp(),
    }


# ---------------------------------------------------------------------------
# 도구 3: get_equipment_profile
# ---------------------------------------------------------------------------
def get_equipment_profile(equipment: str) -> dict:
    crit = _criteria()
    eqf = crit.get("equipment_check_final", {})
    per_metric, found = {}, False
    for m in METRICS:
        row = next((p for p in eqf.get(m, {}).get("per_equipment", []) if p["equipment"] == equipment), None)
        if row is not None:
            found = True
            per_metric[m] = {
                "warning": bool(equipment in eqf[m].get("warning_equipment", [])),
                **{k: row[k] for k in ("n", "p95_exceed_count", "p95_exceed_ratio", "p_value",
                                       "final_ucl_exceed_count")},
                "p95": eqf[m]["p95"], "alpha": eqf[m]["alpha"],
            }
    df = _wafers()
    mine = df[df["equipment"] == equipment]
    if not found and mine.empty:
        raise ToolError(f"equipment {equipment!r} 가 기준 파일과 가상 샘플 어디에도 없음")
    judged = _judged()
    decisions = list(pc.DECISIONS) + [pc.RULE_MISMATCH]
    wafer_counts = Counter(judged[w]["wafer_decision"] for w in mine["wafer_id"])
    metric_counts = {m: Counter(judged[w][m]["decision"] for w in mine["wafer_id"]) for m in METRICS}

    def full(c):
        return {d: int(c.get(d, 0)) for d in decisions if d != pc.RULE_MISMATCH or c.get(d)}

    return {
        "tool": "get_equipment_profile",
        "equipment": equipment,
        SRC_CRITERIA: {
            "source": "outputs/criteria.json equipment_check_final (실데이터로 정한 장비 점검 결과)",
            "found": found,
            "warning": any(v["warning"] for v in per_metric.values()) if found else None,
            "per_metric": per_metric,
        },
        SRC_SAMPLE: {
            "source": "samples/sample_wafers_SYNTHETIC.csv (가상 샘플) 를 judge_with_rule_check 로 판정한 건수",
            "n_wafers": int(len(mine)),
            "wafer_decision_counts": full(wafer_counts),
            "metric_decision_counts": {m: full(metric_counts[m]) for m in METRICS},
        },
        "rule_fingerprint": _rule_fp(),
    }


# ---------------------------------------------------------------------------
# 도구 4: get_position_pattern
# ---------------------------------------------------------------------------
def get_position_pattern(wafer: str) -> dict:
    row = _row(wafer)
    v = _values(row)
    z = {m: _z(v[m], m) for m in METRICS}
    out_pos = {m: _outlier_positions(z[m]) for m in METRICS}
    co = sorted(set(out_pos["thickness"]) & set(out_pos["resistance"]))
    edge = EDGE_DEFINITION["positions"]
    return {
        "tool": "get_position_pattern",
        "data_source": SRC_SAMPLE,
        "wafer_id": wafer,
        "equipment": row["equipment"],
        "positions": list(range(1, pc.N_POINTS + 1)),
        "z": {m: [float(x) if np.isfinite(x) else None for x in z[m]] for m in METRICS},
        "missing_positions": {m: [i + 1 for i, x in enumerate(v[m]) if not np.isfinite(x)] for m in METRICS},
        "z_outlier_threshold": Z_OUTLIER,
        "outlier_positions": out_pos,
        "co_outlier_positions": co,
        "co_outlier": bool(co),
        "edge_definition": dict(EDGE_DEFINITION, positions=list(edge)),
        "outlier_in_edge_positions": {m: [p for p in out_pos[m] if p in edge] for m in METRICS},
        "rule_fingerprint": _rule_fp(),
    }


# ---------------------------------------------------------------------------
# 도구 5: search_process_docs
# ---------------------------------------------------------------------------
def _parse_doc(text: str) -> dict:
    lines = text.splitlines()
    m = re.match(r"^#\s+(DOC-\d+)\s+(.+)$", lines[0].strip()) if lines else None
    if not m:
        raise ToolError("문서 첫 줄이 '# DOC-0x 제목' 형식이 아님")
    sections, cur = {}, None
    for line in lines[1:]:
        if line.startswith("## "):
            cur = line[3:].strip()
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(line)
    body = {k: "\n".join(v).strip() for k, v in sections.items()}
    checks = [ln.strip()[2:].strip() for ln in sections.get("확인할 것", []) if ln.strip().startswith("- ")]
    return {"doc_id": m.group(1), "title": m.group(2).strip(), "summary": body.get("요약", ""),
            "check_items": checks, "project_usage": body.get("이 프로젝트에서의 쓰임")}


def _bigrams(text: str) -> set:
    """띄어쓰기로 나눈 어절마다 문장부호를 지우고(글자·숫자만) 만든 두 글자 단위 집합.

    어절을 넘는 bigram 은 만들지 않고, SEARCH_STOP_BIGRAMS 는 뺀다.
    """
    out = set()
    for word in text.lower().split():
        s = "".join(ch for ch in word if ch.isalnum())
        out |= {s[i:i + 2] for i in range(len(s) - 1)}
    return out - SEARCH_STOP_BIGRAMS


def _doc_bigrams(d: dict) -> set:
    out = set()
    for field in (d["title"], d["summary"], d["project_usage"] or "", *d["check_items"]):
        out |= _bigrams(field)
    return out


def search_process_docs(query: str, k: int = SEARCH_K_DEFAULT) -> dict:
    if not query or not query.strip():
        raise ToolError("검색어가 비어 있음")
    if not (1 <= k <= SEARCH_K_MAX):
        raise ToolError(f"k 는 1~{SEARCH_K_MAX} 이어야 함 (받은 값 {k})")
    q = _bigrams(query)
    hits = []
    for d in _docs():
        matched = q & _doc_bigrams(d)
        if matched:
            hits.append({**d, "score": len(matched), "matched_bigrams": sorted(matched)})
    hits.sort(key=lambda h: (-h["score"], h["doc_id"]))
    return {
        "tool": "search_process_docs",
        "query": query,
        "k": k,
        "query_bigrams": sorted(q),
        "scoring": ("검색어와 문서(제목·요약·쓰임·확인할 것)를 띄어쓰기로 나눈 어절 안에서만 문장부호를 지우고 "
                    "두 글자 단위(bigram) 집합을 만든 뒤, 조사·어미 bigram(SEARCH_STOP_BIGRAMS)을 빼고 "
                    "교집합 크기를 점수로 씀. 점수 0 문서 제외, 동점은 문서 ID 순"),
        "results": hits[:k],
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ToolError(f"인자 오류: {message}")


def _parser() -> argparse.ArgumentParser:
    p = _Parser(prog="agent_tools.py", add_help=False)
    sub = p.add_subparsers(dest="tool", required=True, parser_class=_Parser)
    s = sub.add_parser("get_judgement", add_help=False)
    s.add_argument("--wafer", required=True)
    s = sub.add_parser("get_neighbor_trend", add_help=False)
    s.add_argument("--wafer", required=True)
    s.add_argument("--n", type=int, default=NEIGHBOR_N_DEFAULT)
    s = sub.add_parser("get_equipment_profile", add_help=False)
    s.add_argument("--equipment", required=True)
    s = sub.add_parser("get_position_pattern", add_help=False)
    s.add_argument("--wafer", required=True)
    s = sub.add_parser("search_process_docs", add_help=False)
    s.add_argument("--query", required=True)
    s.add_argument("--k", type=int, default=SEARCH_K_DEFAULT)
    for s in sub.choices.values():
        # 값 없이 --reason 만 쓴 경우도 '비어 있음'으로 보고 같은 안내를 낸다
        s.add_argument("--reason", nargs="?", const="", default=None)
    return p


def _dispatch(a) -> dict:
    """--reason 을 확인한 뒤 도구를 부르고, 출력에 reason 을 그대로 담는다."""
    if a.reason is None or not a.reason.strip():
        raise ToolError(REASON_ERROR)
    out = _call_tool(a)
    return {"tool": out["tool"], "reason": a.reason, **{k: v for k, v in out.items() if k != "tool"}}


def _call_tool(a) -> dict:
    if a.tool == "get_judgement":
        return get_judgement(a.wafer)
    if a.tool == "get_neighbor_trend":
        return get_neighbor_trend(a.wafer, a.n)
    if a.tool == "get_equipment_profile":
        return get_equipment_profile(a.equipment)
    if a.tool == "get_position_pattern":
        return get_position_pattern(a.wafer)
    if a.tool == "search_process_docs":
        return search_process_docs(a.query, a.k)
    raise ToolError(f"알 수 없는 도구: {a.tool}")


def run(argv) -> tuple[str, int]:
    """(JSON 문자열, 종료 코드). 모든 오류를 {"error": ...} 로 돌려준다."""
    try:
        payload, code = _dispatch(_parser().parse_args(list(argv))), 0
    except ToolError as e:
        payload, code = {"error": str(e)}, 1
    except Exception as e:  # noqa: BLE001 — CLI 는 어떤 오류든 JSON 으로 낸다
        payload, code = {"error": f"{type(e).__name__}: {e}"}, 1
    return json.dumps(pc.jsonable(payload), ensure_ascii=False, allow_nan=False), code


def main(argv=None) -> int:
    text, code = run(sys.argv[1:] if argv is None else argv)
    data = (text + "\n").encode("utf-8")
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.flush()
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
