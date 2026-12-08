"""PVD 공정 데이터(Zenodo AlCu) 로드·전처리·판정 기준 함수 모음.

주의: 공정 입력 변수(APC)는 변수별 무작위 배율로 스케일되어 있으므로
이 모듈의 어떤 출력도 절대값·단위·물리적 크기를 해석하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 판정 규칙 상수 (결과를 보고 바꾸지 말 것. criteria.json 에 그대로 기록됨)
# ---------------------------------------------------------------------------
N_POINTS = 17                    # 웨이퍼당 측정점 수
MIN_VALID_POINTS = 15            # 17점 중 15점 이상이면 계산, 14점 이하면 NaN
TRAIN_FRACTION = 0.70            # 시간순 앞 70% = 학습 구간
TIME_PARSE_MIN_RATE = 0.90       # 시간 파싱 성공률이 이 이상이어야 시간순 분할 사용

SCALE_REL_STD_MAX = 0.01         # 위치별 비율의 상대표준편차 상한
SAME_SCALE_TOL = 0.01            # 비율 중앙값이 1 ± 이 값 안이면 same_scale
PER_POSITION_MAXMIN = 1.05       # 비율 중앙값 최대/최소가 이 값 초과면 per_position_scale

SIGMA_K = 3.0                    # UCL = 평균 + 3σ
SKEW_MAX = 1.0                   # |왜도| < 1
TRAIN_EXCEED_MAX = 0.005         # 학습 구간 초과율 ≤ 0.5%
ALT_QUANTILE = 0.99865           # 대안: 학습 구간 상위 0.135% 분위수
DRIFT_FACTOR = 3.0               # 평가 초과율 ≥ 학습 초과율 × 3 → drift_suspected
EQUIP_FACTOR = 3.0               # 장비 초과율 ≥ 전체 초과율 × 3 → per_equipment_review

HOLD_N_BOOT = 1000               # 보류 구간: 학습 구간 지표 B 부트스트랩 횟수
HOLD_SEED = 42                   # 부트스트랩 시드
HOLD_Q_LOW, HOLD_Q_HIGH = 0.025, 0.975   # 부트스트랩 로그 3σ UCL 분위수 → hold_band

JUDGE_MISSING_HOLD = 3           # 결측 3점 이상 → hold_missing
JUDGE_MISSING_NOTE = 2           # 결측 2점 → 15점으로 계산하고 note 기록
JUDGE_Z_OUTLIER = 4.0            # 최대 |z| ≥ 4 이고 그 점을 뺀 B < hold_band.lower → hold_measurement

ZENODO_MD5 = "e62fe8e15a1fa330588ef1b30765c5fa"
CSV_NAME = "apc_spc_AlCu_inputs_outputs.csv"

CONSTANTS = {
    "N_POINTS": N_POINTS,
    "MIN_VALID_POINTS": MIN_VALID_POINTS,
    "TRAIN_FRACTION": TRAIN_FRACTION,
    "TIME_PARSE_MIN_RATE": TIME_PARSE_MIN_RATE,
    "SCALE_REL_STD_MAX": SCALE_REL_STD_MAX,
    "SAME_SCALE_TOL": SAME_SCALE_TOL,
    "PER_POSITION_MAXMIN": PER_POSITION_MAXMIN,
    "SIGMA_K": SIGMA_K,
    "SKEW_MAX": SKEW_MAX,
    "TRAIN_EXCEED_MAX": TRAIN_EXCEED_MAX,
    "ALT_QUANTILE": ALT_QUANTILE,
    "DRIFT_FACTOR": DRIFT_FACTOR,
    "EQUIP_FACTOR": EQUIP_FACTOR,
    "HOLD_N_BOOT": HOLD_N_BOOT,
    "HOLD_SEED": HOLD_SEED,
    "HOLD_Q_LOW": HOLD_Q_LOW,
    "HOLD_Q_HIGH": HOLD_Q_HIGH,
    "JUDGE_MISSING_HOLD": JUDGE_MISSING_HOLD,
    "JUDGE_MISSING_NOTE": JUDGE_MISSING_NOTE,
    "JUDGE_Z_OUTLIER": JUDGE_Z_OUTLIER,
}

RULES = {
    "missing": f"17점 중 {MIN_VALID_POINTS}점 이상 있으면 있는 점으로 계산, "
               f"{MIN_VALID_POINTS - 1}점 이하면 NaN",
    "scaling": (
        f"비율 = 비저항/(두께×면저항), 위치별 중앙값과 상대표준편차(std/|mean|). "
        f"모든 위치 상대표준편차 < {SCALE_REL_STD_MAX} 이고 중앙값이 모두 1±{SAME_SCALE_TOL} → same_scale(지표 A); "
        f"모든 위치 상대표준편차 < {SCALE_REL_STD_MAX} 이고 중앙값 최대/최소 > {PER_POSITION_MAXMIN} → per_position_scale(지표 B); "
        f"그 외 → unknown(지표 B, 배율 영향을 받지 않는 쪽을 보수적으로 선택)"
    ),
    "threshold": (
        f"균일도는 클수록 나쁨 → 위쪽 한계만. UCL = 학습 평균 + {SIGMA_K:g}×학습 표준편차(ddof=1). "
        f"|학습 왜도| < {SKEW_MAX:g} 이고 학습 초과율 ≤ {TRAIN_EXCEED_MAX:.1%} → keep_3sigma, 아니면 review "
        f"(대안: 로그 변환 후 3σ, 학습 구간 {ALT_QUANTILE} 분위수). 초과 0건은 정상으로 봄"
    ),
    "drift": (
        f"평가 초과율 ≥ {DRIFT_FACTOR:g} × 학습 초과율 → drift_suspected. "
        f"학습 초과가 0건이면 기준율을 1/n_train 으로 둠(0×3=0 비교로 항상 참이 되는 것을 막기 위함)"
    ),
    "equipment": (
        f"전체 UCL 기준, 장비별 초과율(학습+평가 전체 행) ≥ {EQUIP_FACTOR:g} × 전체 초과율 → per_equipment_review. "
        f"전체 초과가 0건이면 기준율을 1/n 으로 둠"
    ),
    "hold_band": (
        f"학습 구간 지표 B를 복원추출 부트스트랩 {HOLD_N_BOOT}회(numpy default_rng({HOLD_SEED}).integers) "
        f"재표본추출, 매회 로그 3σ UCL = exp(log_mean + 3×log_std(ddof=1)) 계산. "
        f"{HOLD_Q_LOW:.1%}·{HOLD_Q_HIGH:.1%} 분위수를 hold_band lower/upper 로. "
        f"position_stats(표준화 기준)는 고정하고 지표 값만 재표본추출"
    ),
    "judge_wafer": (
        f"두께·면저항 각각 순서대로 먼저 걸리는 것: "
        f"(1) 결측 {JUDGE_MISSING_HOLD}점 이상 → hold_missing; "
        f"(2) 최대 |z| ≥ {JUDGE_Z_OUTLIER:g} 이고 그 점을 뺀 나머지로 다시 계산한 B < hold_band.lower → hold_measurement; "
        f"(3) B > hold_band.upper → anomaly; (4) lower ≤ B ≤ upper → hold_borderline; (5) 그 외 normal. "
        f"z = (값 - position_stats.mean) / position_stats.std, B = 유효 점 z의 표준편차(ddof=1). "
        f"결측 {JUDGE_MISSING_NOTE}점(이하)이면 있는 점으로 계산하고 note 기록. "
        f"웨이퍼 판정 = 두 지표 중 더 무거운 것 (anomaly > hold_* > normal; hold_* 끼리는 "
        f"hold_missing > hold_measurement > hold_borderline 순). "
        f"장비가 equipment_check_final 경고 대상(두께·면저항 목록 합집합)이면 equipment_warning=true"
    ),
}

WORDING_RULE = "보고서에는 '규격 이탈'이 아니라 '평소 분포 대비 이탈'로 표현"
LABEL_NOTE = ("참고용. 품질 라벨은 비공개 허용 한계 기준의 규격 이탈(17점 중 하나라도 벗어나면 Bad)이며 "
              "균일도가 아니다. 낮은 일치도는 균일도 기준의 오류를 뜻하지 않는다.")

# 컬럼 패턴 (실제 CSV에서 확인. 맞지 않으면 추측하지 않고 중단)
PAT_THICK = re.compile(r"^RAW_VALUE_t_(\d+)$", re.IGNORECASE)
PAT_RES = re.compile(r"^RAW_VALUE_r_(\d+)$", re.IGNORECASE)
PAT_RHO = re.compile(r"^RAW_VALUE_(\d+)$", re.IGNORECASE)
PAT_LABEL = re.compile(r"^quality_(thickness|resistance|resistivity|overall)$", re.IGNORECASE)
PAT_INPUT = re.compile(r"_(A_MR|A|S|R|M|I|X)$")

TARGET_EXTRA = ("mean_thickness", "mean_resistance")
DERIVED_NAMES = ("stable_state",)
ID_NAMES = ("bat_id", "wafer_id", "lot", "equipment", "machine", "slot")
TIME_NAMES = ("batchstart", "batchend", "runstart", "runend")


class ColumnError(RuntimeError):
    """예상 컬럼을 찾지 못함. 추측하지 않고 중단한다."""


class LeakageError(ValueError):
    """inputs 역할에 측정값/라벨/ID/시간 등이 섞임."""


# ---------------------------------------------------------------------------
# 로드
# ---------------------------------------------------------------------------
def md5_of(path, chunk=1 << 20) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def sniff_csv(path) -> dict:
    """구분자와 제목 줄 여부를 판별한다.

    Zenodo AlCu 파일은 1행이 파일명만 있는 제목 줄이고 2행이 ';' 구분 헤더다.
    1행에 구분자가 하나도 없고 2행에 있으면 1행을 건너뛴다.
    """
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = [f.readline() for _ in range(2)]
    cands = [",", ";", "\t", "|"]

    def best(line):
        counts = {d: line.count(d) for d in cands}
        d = max(counts, key=counts.get)
        return d, counts[d]

    d0, c0 = best(lines[0])
    d1, c1 = best(lines[1]) if len(lines) > 1 else (",", 0)
    if c0 == 0 and c1 > 0:
        return {"sep": d1, "skiprows": 1, "title_line": lines[0].strip()}
    return {"sep": d0 if c0 else ",", "skiprows": 0, "title_line": None}


def load_csv(path, return_info: bool = False):
    info = sniff_csv(path)
    df = pd.read_csv(path, sep=info["sep"], skiprows=info["skiprows"], low_memory=False)
    df = df.reset_index(drop=True)
    return (df, info) if return_info else df


def find_col(df_or_cols, name: str):
    """대소문자 무시 정확 일치 컬럼명. 없으면 None."""
    cols = df_or_cols.columns if hasattr(df_or_cols, "columns") else df_or_cols
    for c in cols:
        if str(c).lower() == name.lower():
            return c
    return None


def _indexed(cols, pat):
    out = {}
    for c in cols:
        m = pat.match(str(c))
        if m:
            out[int(m.group(1))] = c
    return out


def find_columns(df: pd.DataFrame) -> dict:
    """17점 컬럼과 라벨 컬럼을 정규식으로 찾는다.

    두께/면저항 17개가 모두 없으면 실제 컬럼 목록을 출력하고 ColumnError.
    비저항 17점은 없으면 None (스케일링 판정이 unknown 이 됨).
    """
    cols = list(df.columns)
    need = range(1, N_POINTS + 1)
    t, r, rho = _indexed(cols, PAT_THICK), _indexed(cols, PAT_RES), _indexed(cols, PAT_RHO)
    missing = {k: [i for i in need if i not in d] for k, d in (("thickness", t), ("resistance", r))}
    if any(missing.values()):
        print("[중단] 두께/면저항 17점 컬럼을 모두 찾지 못했습니다.")
        for k, v in missing.items():
            if v:
                print(f"  {k} 누락 위치: {v}")
        print(f"실제 컬럼 목록 ({len(cols)}개):")
        for c in cols:
            print(f"  {c}")
        raise ColumnError(f"17점 컬럼 누락: {missing}")
    labels = {}
    for c in cols:
        m = PAT_LABEL.match(str(c))
        if m:
            labels[m.group(1).lower()] = c
    return {
        "thickness": [t[i] for i in need],
        "resistance": [r[i] for i in need],
        "resistivity": [rho[i] for i in need] if all(i in rho for i in need) else None,
        "labels": labels,
    }


def propose_roles(df: pd.DataFrame, cols: dict) -> dict:
    """컬럼 역할을 '제안'만 한다. 사람이 확인 후 confirmed=true 로 바꿔야 함."""
    assigned = set()
    roles = {k: [] for k in ("inputs", "targets", "labels", "derived", "ids", "time", "unassigned")}

    def put(role, c):
        if c is not None and c not in assigned:
            roles[role].append(c)
            assigned.add(c)

    for key in ("thickness", "resistance", "resistivity"):
        for c in cols.get(key) or []:
            put("targets", c)
    for n in TARGET_EXTRA:
        put("targets", find_col(df, n))
    for c in cols["labels"].values():
        put("labels", c)
    for n in DERIVED_NAMES:
        put("derived", find_col(df, n))
    for n in ID_NAMES:
        put("ids", find_col(df, n))
    for n in TIME_NAMES:
        put("time", find_col(df, n))
    for c in df.columns:
        if c not in assigned and PAT_INPUT.search(str(c)):
            put("inputs", c)
    for c in df.columns:
        put("unassigned", c)
    roles["confirmed"] = False
    roles["note"] = ("자동 제안. inputs는 접미사(_A, _A_MR, _S, _R, _M, _I, _X) 규칙으로만 분류됨. "
                     "사람이 확인 후 confirmed를 true로 바꿀 것.")
    return roles


def leakage_check(roles: dict) -> None:
    """inputs 에 측정값·라벨·stable_state·ID·시간이 섞이면 LeakageError."""
    inputs = list(roles.get("inputs", []))
    forbidden = set()
    for k in ("targets", "labels", "derived", "ids", "time"):
        forbidden.update(roles.get(k, []))
    bad_names = set(ID_NAMES) | set(TIME_NAMES) | set(DERIVED_NAMES) | set(TARGET_EXTRA)
    offenders = []
    for c in inputs:
        s = str(c)
        if (c in forbidden or s.lower() in bad_names or s.upper().startswith("RAW_VALUE")
                or PAT_LABEL.match(s) or s.lower().startswith("quality_")):
            offenders.append(c)
    if offenders:
        raise LeakageError(f"inputs에 누수 컬럼이 섞임: {offenders}")


GOOD_TOKENS = {"good", "g", "ok", "pass", "0", "0.0", "false"}
BAD_TOKENS = {"bad", "b", "ng", "fail", "1", "1.0", "true"}


def to_bad(s: pd.Series) -> pd.Series:
    """라벨을 0(Good)/1(Bad) float 로 통일. 해석 불가 값은 NaN.

    숫자 0/1 은 1=Bad 로 가정한다(데이터 문서에 인코딩 명시 없음 → 호출 측에서 원값 분포를 함께 기록할 것).
    """
    def conv(v):
        if v is None or (not isinstance(v, str) and pd.isna(v)):
            return np.nan
        if isinstance(v, (bool, np.bool_)):
            return float(v)
        if isinstance(v, (int, float, np.integer, np.floating)):
            return float(v) if v in (0, 1) else np.nan
        t = str(v).strip().lower()
        if t in GOOD_TOKENS:
            return 0.0
        if t in BAD_TOKENS:
            return 1.0
        return np.nan

    return s.map(conv).astype(float)


# ---------------------------------------------------------------------------
# 균일도 지표
# ---------------------------------------------------------------------------
def points(df: pd.DataFrame, cols) -> pd.DataFrame:
    return df[list(cols)].apply(pd.to_numeric, errors="coerce").astype(float)


def insufficient_count(X: pd.DataFrame) -> int:
    """결측 규칙으로 NaN 처리되는 웨이퍼 수 (유효 점 14개 이하)."""
    return int((X.notna().sum(axis=1) < MIN_VALID_POINTS).sum())


def uniformity_cv(X: pd.DataFrame) -> pd.Series:
    """지표 A: 웨이퍼별 17점 표준편차(ddof=1) / |평균|."""
    X = X.astype(float)
    ok = X.notna().sum(axis=1) >= MIN_VALID_POINTS
    cv = X.std(axis=1, ddof=1) / X.mean(axis=1).abs()
    cv = cv.replace([np.inf, -np.inf], np.nan)
    return cv.where(ok)


def position_stats(X: pd.DataFrame, train_mask) -> dict:
    """학습 구간 위치별 평균·표준편차(ddof=1)·결측률. 지표 B 표준화에 쓰는 값과 동일.

    평균·표준편차: 학습 구간 중 결측 규칙(15점 이상)을 통과한 행으로 계산 (uniformity_rel 과 같음).
    결측률: 학습 구간 전체 행 기준.
    """
    X = X.astype(float)
    train_mask = np.asarray(train_mask, dtype=bool)
    ok_raw = (X.notna().sum(axis=1) >= MIN_VALID_POINTS).to_numpy()
    ref = X[train_mask & ok_raw]
    return {
        "mean": ref.mean(axis=0).to_numpy().tolist(),
        "std": ref.std(axis=0, ddof=1).to_numpy().tolist(),
        "missing_rate": X[train_mask].isna().mean(axis=0).to_numpy().tolist(),
        "n_train_rows": int(train_mask.sum()),
        "n_rows_used_for_mean_std": int(len(ref)),
        "note": "평균·표준편차는 학습 구간 중 15점 이상 행, 결측률은 학습 구간 전체 행 기준. "
                "std는 ddof=1. 스케일 여부 미확정 값이므로 절대값을 해석하지 말 것",
    }


def uniformity_rel(X: pd.DataFrame, train_mask) -> pd.Series:
    """지표 B: 위치별로 학습 구간 평균·표준편차로 표준화한 뒤 웨이퍼별 표준편차(ddof=1).

    위치별 곱셈 배율(및 덧셈 오프셋)에 영향받지 않는다.
    학습 구간 표준편차가 0인 위치는 표준화 불가 → 그 위치는 결측 취급.
    """
    X = X.astype(float)
    return uniformity_rel_fixed(X, position_stats(X, train_mask))


def uniformity_rel_fixed(X: pd.DataFrame, pos_stats: dict) -> pd.Series:
    """지표 B를 주어진 위치별 기준(position_stats: mean, std)으로 계산.

    uniformity_rel 과 같은 식. 샘플 웨이퍼를 criteria.json 의 실데이터 학습 구간 기준으로
    재계산할 때 쓴다. 유효 점(표준화 가능) 15개 미만이면 NaN.
    """
    X = X.astype(float)
    mu = pd.Series(pos_stats["mean"], index=X.columns, dtype=float)
    sd = pd.Series(pos_stats["std"], index=X.columns, dtype=float)
    sd = sd.where(sd > 0)
    Z = (X - mu) / sd
    ok = Z.notna().sum(axis=1) >= MIN_VALID_POINTS
    return Z.std(axis=1, ddof=1).where(ok)


def load_sample(path) -> pd.DataFrame:
    """데모용 가상 샘플 CSV 로드 (표준 CSV: 쉼표 구분, 제목 줄 없음).

    실데이터용 load_csv 와 분리. is_synthetic 컬럼이 없거나 True 가 아닌 행이 있으면 거부한다.
    """
    df = pd.read_csv(path)
    if "is_synthetic" not in df.columns:
        raise ValueError(f"{path}: is_synthetic 컬럼 없음 — 가상 샘플 파일이 아님")
    flag = df["is_synthetic"].astype(str).str.strip().str.lower()
    if not (flag == "true").all():
        raise ValueError(f"{path}: is_synthetic 이 True 가 아닌 행이 있음")
    return df.reset_index(drop=True)


def select_metric(verdict: str) -> str:
    return "A_cv" if verdict == "same_scale" else "B_rel"


def compute_metric(metric: str, X: pd.DataFrame, train_mask) -> pd.Series:
    return uniformity_cv(X) if metric == "A_cv" else uniformity_rel(X, train_mask)


# ---------------------------------------------------------------------------
# 학습 구간
# ---------------------------------------------------------------------------
def _parse_time(s: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")  # 순서 비교에만 사용
    t = pd.to_datetime(s, errors="coerce")
    if t.notna().mean() < TIME_PARSE_MIN_RATE:
        t2 = pd.to_datetime(s, errors="coerce", format="mixed")
        if t2.notna().mean() > t.notna().mean():
            t = t2
    return t


def train_window(df: pd.DataFrame) -> dict:
    """runstart → batchstart → 행 순서 순으로 시도해 앞 70%를 학습 구간으로."""
    n = len(df)
    limitations = []
    for name in ("runstart", "batchstart"):
        col = find_col(df, name)
        if col is None:
            limitations.append(f"{name} 컬럼 없음")
            continue
        t = _parse_time(df[col])
        rate = float(t.notna().mean()) if n else 0.0
        if rate < TIME_PARSE_MIN_RATE:
            limitations.append(f"{col} 시간 파싱 성공률 {rate:.1%} < {TIME_PARSE_MIN_RATE:.0%}")
            continue
        valid_pos = np.flatnonzero(t.notna().to_numpy())
        key = t.iloc[valid_pos]
        key = key.astype("int64").to_numpy() if pd.api.types.is_datetime64_any_dtype(key) else key.to_numpy()
        order = valid_pos[np.argsort(key, kind="stable")]
        n_train = int(np.floor(len(order) * TRAIN_FRACTION))
        train = np.zeros(n, bool)
        test = np.zeros(n, bool)
        train[order[:n_train]] = True
        test[order[n_train:]] = True
        n_bad = n - len(valid_pos)
        if n_bad:
            limitations.append(f"{col} 파싱 실패 {n_bad}행은 학습/평가 구간에서 제외")
        if pd.api.types.is_numeric_dtype(t):
            limitations.append(f"{col}가 숫자형 → 값 크기 순서로만 정렬(시간 해석 안 함)")
        info = {
            "method": f"{col} 시간순 앞 {TRAIN_FRACTION:.0%}",
            "time_column": col,
            "parse_success_rate": rate,
            "n_train": int(train.sum()),
            "n_test": int(test.sum()),
            "limitations": limitations,
        }
        if n_train and pd.api.types.is_datetime64_any_dtype(t):
            info["train_range"] = [str(t.iloc[order[0]]), str(t.iloc[order[n_train - 1]])]
            if len(order) > n_train:
                info["test_range"] = [str(t.iloc[order[n_train]]), str(t.iloc[order[-1]])]
        info["train_mask"], info["test_mask"] = train, test
        return info
    n_train = int(np.floor(n * TRAIN_FRACTION))
    train = np.zeros(n, bool)
    train[:n_train] = True
    limitations.append(f"시간 정보 사용 불가 → 행 순서 앞 {TRAIN_FRACTION:.0%}를 학습 구간으로 사용 "
                       f"(행 순서가 시간순이라는 보장 없음)")
    return {
        "method": f"행 순서 앞 {TRAIN_FRACTION:.0%}",
        "time_column": None,
        "parse_success_rate": None,
        "n_train": n_train,
        "n_test": n - n_train,
        "limitations": limitations,
        "train_mask": train,
        "test_mask": ~train,
    }


# ---------------------------------------------------------------------------
# 스케일링 판정
# ---------------------------------------------------------------------------
def _max_min(v) -> float:
    v = np.abs(np.asarray(v, float))
    v = v[np.isfinite(v)]
    if len(v) == 0 or v.min() == 0:
        return float("nan")
    return float(v.max() / v.min())


def scaling_verdict(med, rel_std) -> str:
    med = np.asarray(med, float)
    rel_std = np.asarray(rel_std, float)
    if not (np.all(np.isfinite(med)) and np.all(np.isfinite(rel_std))):
        return "unknown"
    if np.all(rel_std < SCALE_REL_STD_MAX):
        if np.all(np.abs(med - 1.0) <= SAME_SCALE_TOL):
            return "same_scale"
        if np.all(med > 0) and med.max() / med.min() > PER_POSITION_MAXMIN:
            return "per_position_scale"
    return "unknown"


def scaling_check(df: pd.DataFrame, cols: dict) -> dict:
    """비저항/(두께×면저항) 위치별 비율로 17점 측정값의 스케일 여부 판정.

    한계: 이 비율은 두께 배율×면저항 배율의 '곱'만 검증하므로 두 변수는 같은 판정을 받는다.
    """
    T = points(df, cols["thickness"])
    R = points(df, cols["resistance"])
    out = {
        "profile": {},
        "rule": RULES["scaling"],
        "limitations": ["비율 검사는 두께·면저항 배율의 곱만 검증함. 두 배율이 서로 상쇄되면 구분 불가"],
    }
    for key, X in (("thickness", T), ("resistance", R)):
        prof = X.mean(axis=0).to_numpy()
        out["profile"][key] = {
            "mean_by_pos": prof.tolist(),
            "profile_max_min_ratio": _max_min(prof),
            "note": "스케일 여부가 확정되지 않은 값이므로 절대값을 해석하지 말 것",
        }
    if not cols.get("resistivity"):
        out.update(verdict="unknown", ratio_median_by_pos=None, ratio_rel_std_by_pos=None,
                   ratio_rel_std_max=None, ratio_median_max_min=None)
        out["limitations"].append("비저항 17점 컬럼 없음 → 비율 검사 불가")
        return out
    P = points(df, cols["resistivity"])
    denom = T.to_numpy() * R.to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = P.to_numpy() / denom
    ratio[~np.isfinite(ratio)] = np.nan
    ratio = pd.DataFrame(ratio, columns=range(1, N_POINTS + 1))
    med = ratio.median(axis=0).to_numpy()
    rel_std = (ratio.std(axis=0, ddof=1) / ratio.mean(axis=0).abs()).to_numpy()
    q1, q3 = ratio.quantile(0.25).to_numpy(), ratio.quantile(0.75).to_numpy()
    out.update(
        verdict=scaling_verdict(med, rel_std),
        ratio_median_by_pos=med.tolist(),
        ratio_rel_std_by_pos=rel_std.tolist(),
        ratio_rel_std_max=float(np.nanmax(rel_std)) if np.isfinite(rel_std).any() else None,
        ratio_median_max_min=_max_min(med),
        ratio_rel_iqr_by_pos_reference=((q3 - q1) / np.abs(med)).tolist(),
        n_ratio_rows_by_pos=ratio.notna().sum(axis=0).astype(int).tolist(),
    )
    return out


# ---------------------------------------------------------------------------
# 3σ 판정
# ---------------------------------------------------------------------------
def _rate(v, ucl):
    v = np.asarray(v, float)
    return float(np.mean(v > ucl)) if len(v) else float("nan")


def _skew(v):
    from scipy import stats
    return float(stats.skew(v, bias=False)) if len(v) > 2 else float("nan")


def threshold_check(metric, train_mask, test_mask) -> dict:
    m = np.asarray(metric, float)
    fin = np.isfinite(m)
    tr = m[np.asarray(train_mask, bool) & fin]
    te = m[np.asarray(test_mask, bool) & fin]
    if len(tr) < 2:
        return {"decision": "review", "rule": RULES["threshold"], "error": "학습 구간 유효 표본 < 2"}
    mean, sd = float(tr.mean()), float(tr.std(ddof=1))
    ucl = mean + SIGMA_K * sd
    r_tr, r_te = _rate(tr, ucl), _rate(te, ucl)
    skew = _skew(tr)
    keep = np.isfinite(skew) and abs(skew) < SKEW_MAX and r_tr <= TRAIN_EXCEED_MAX
    res = {
        "decision": "keep_3sigma" if keep else "review",
        "rule": RULES["threshold"],
        "ucl": ucl,
        "train_mean": mean,
        "train_std": sd,
        "n_train": int(len(tr)),
        "n_test": int(len(te)),
        "skew_train": skew,
        "exceed_rate_train": r_tr,
        "exceed_rate_test": r_te,
        "exceed_count_train": int((tr > ucl).sum()),
        "exceed_count_test": int((te > ucl).sum()),
    }
    if keep:
        res["alternatives"] = {"note": "keep_3sigma 이므로 대안 계산 안 함"}
    else:
        alt = {}
        if np.all(tr > 0):
            lt = np.log(tr)
            lm, ls = float(lt.mean()), float(lt.std(ddof=1))
            ucl_l = float(np.exp(lm + SIGMA_K * ls))
            alt["log_3sigma"] = {
                "ucl": ucl_l, "log_mean": lm, "log_std": ls, "skew_train_log": _skew(lt),
                "exceed_rate_train": _rate(tr, ucl_l), "exceed_rate_test": _rate(te, ucl_l),
            }
        else:
            alt["log_3sigma"] = {"computed": False, "reason": "학습 구간에 0 이하 값 존재"}
        uq = float(np.quantile(tr, ALT_QUANTILE))
        alt["quantile_99_865"] = {
            "ucl": uq, "quantile": ALT_QUANTILE,
            "exceed_rate_train": _rate(tr, uq), "exceed_rate_test": _rate(te, uq),
        }
        if len(tr) < 1 / (1 - ALT_QUANTILE):
            alt["quantile_99_865"]["note"] = (f"n_train={len(tr)} < {1 / (1 - ALT_QUANTILE):.0f} → "
                                              f"분위수가 사실상 학습 최댓값 근처라 불안정")
        res["alternatives"] = alt
    base = r_tr if r_tr > 0 else 1.0 / len(tr)
    res["drift_rule"] = RULES["drift"]
    res["drift_reference_rate"] = base
    res["drift_suspected"] = bool(len(te) > 0 and r_te >= DRIFT_FACTOR * base)
    return res


def equipment_check(metric, train_mask, equip: pd.Series, ucl: float) -> dict:
    m = np.asarray(metric, float)
    fin = np.isfinite(m)
    eq = equip.astype("string").fillna("<NA>").to_numpy()
    train_mask = np.asarray(train_mask, bool)
    n_all = int(fin.sum())
    overall = _rate(m[fin], ucl)
    base = overall if overall > 0 else (1.0 / n_all if n_all else float("nan"))
    per, flagged = [], []
    for e in sorted(set(eq)):
        sel = (eq == e) & fin
        r = _rate(m[sel], ucl)
        trv = m[sel & train_mask]
        flag = bool(sel.sum() > 0 and r >= EQUIP_FACTOR * base)
        per.append({
            "equipment": e, "n": int(sel.sum()), "n_train": int(len(trv)),
            "train_mean": float(trv.mean()) if len(trv) else None,
            "exceed_rate": r, "exceed_count": int((m[sel] > ucl).sum()), "flag": flag,
        })
        if flag:
            flagged.append(e)
    return {
        "rule": RULES["equipment"],
        "overall_exceed_rate": overall,
        "reference_rate": base,
        "per_equipment": per,
        "flagged": flagged,
        "per_equipment_review": bool(flagged),
    }


# 장비별 최종 점검 규칙 상수 (결과를 보고 바꾸지 말 것)
EQF_EXPECTED_RATE = 0.00135      # 기대 초과 건수 = n_train × 0.00135
EQF_MIN_EXPECTED = 5             # 기대 초과 건수 ≥ 5 인 장비가 있으면 장비별 임계값 가능
EQF_WARN_QUANTILE = 0.95         # 주의 기준 = 학습 구간 전체 지표 P95
EQF_BINOM_P0 = 0.05              # 이항검정 귀무가설 p
EQF_ALPHA_FAMILY = 0.05          # 본페로니 전 유의수준 (alpha = 0.05 / 장비 수)

EQF_RULES = {
    "rule_A": (f"장비별 학습 구간 유효 표본 수 n_train, 기대 초과 건수 = n_train × {EQF_EXPECTED_RATE}. "
               f"기대 초과 건수 ≥ {EQF_MIN_EXPECTED} 인 장비가 하나라도 있으면 "
               f"per_equipment_threshold_feasible=true, 없으면 false"),
    "rule_B": (f"주의 기준 = 학습 구간 전체 지표의 {EQF_WARN_QUANTILE} 분위수(P95, numpy 기본 선형 보간). "
               f"장비별 전체 구간(학습+평가) 유효 표본 n, P95 초과(>) 건수 k. "
               f"단측 이항검정 H0 p={EQF_BINOM_P0}, H1 p>{EQF_BINOM_P0} "
               f"(scipy.stats.binomtest, alternative='greater'). "
               f"alpha = {EQF_ALPHA_FAMILY} / 장비 수 (본페로니). p값 < alpha 인 장비를 경고 대상으로"),
    "reference": "참고용: 확정 기준(final_threshold.ucl) 초과(>) 건수를 장비별 전체 구간에서 집계",
}


def equipment_check_final(metric, train_mask, test_mask, equip: pd.Series, final_ucl: float) -> dict:
    """규칙 A(장비별 임계값 가능 여부)와 규칙 B(P95 초과 이항검정, 본페로니)."""
    from scipy.stats import binomtest
    m = np.asarray(metric, float)
    fin = np.isfinite(m)
    train = np.asarray(train_mask, bool) & fin
    window = (np.asarray(train_mask, bool) | np.asarray(test_mask, bool)) & fin
    eq = equip.astype("string").fillna("<NA>").to_numpy()
    names = sorted(set(eq[window]))
    n_eq = len(names)
    p95 = float(np.quantile(m[train], EQF_WARN_QUANTILE))
    alpha = EQF_ALPHA_FAMILY / n_eq
    rows, warned, feasible = [], [], False
    for e in names:
        sel = (eq == e) & window
        n = int(sel.sum())
        n_train = int(((eq == e) & train).sum())
        expected = n_train * EQF_EXPECTED_RATE
        k = int((m[sel] > p95).sum())
        p = float(binomtest(k, n, EQF_BINOM_P0, alternative="greater").pvalue)
        warn = bool(p < alpha)
        feasible |= expected >= EQF_MIN_EXPECTED
        rows.append({
            "equipment": e, "n_train": n_train, "expected_exceed": expected,
            "n": n, "p95_exceed_count": k, "p95_exceed_ratio": k / n, "p_value": p, "warning": warn,
            "final_ucl_exceed_count": int((m[sel] > final_ucl).sum()),
        })
        if warn:
            warned.append(e)
    return {
        "per_equipment_threshold_feasible": bool(feasible),
        "p95": p95,
        "alpha": alpha,
        "n_equipment": n_eq,
        "final_ucl": float(final_ucl),
        "warning_equipment": warned,
        "per_equipment": rows,
    }


def label_agreement(metric, bad: pd.Series, ucl: float) -> dict:
    from sklearn.metrics import roc_auc_score
    m = np.asarray(metric, float)
    b = np.asarray(bad, float)
    ok = np.isfinite(m) & np.isfinite(b)
    res = {"note": LABEL_NOTE, "n": int(ok.sum())}
    if ok.sum() and len(np.unique(b[ok])) == 2:
        res["roc_auc"] = float(roc_auc_score(b[ok], m[ok]))
    else:
        res["roc_auc"] = None
        res["reason"] = "Good/Bad 두 클래스가 모두 있지 않음"
    ex = m[ok] > ucl
    bb = b[ok] == 1
    res["crosstab"] = {
        "ucl_exceed": {"good": int((ex & ~bb).sum()), "bad": int((ex & bb).sum())},
        "within_ucl": {"good": int((~ex & ~bb).sum()), "bad": int((~ex & bb).sum())},
    }
    return res


# ---------------------------------------------------------------------------
# 보류 구간과 웨이퍼 판정
# ---------------------------------------------------------------------------
def bootstrap_hold_band(metric, train_mask, n_boot=HOLD_N_BOOT, seed=HOLD_SEED) -> dict:
    """학습 구간 지표를 부트스트랩해 로그 3σ UCL 의 2.5%/97.5% 분위수를 구한다."""
    m = np.asarray(metric, float)
    tr = m[np.asarray(train_mask, bool) & np.isfinite(m)]
    if np.any(tr <= 0):
        raise ValueError("학습 구간 지표에 0 이하 값이 있어 로그 변환 불가")
    lt = np.log(tr)
    rng = np.random.default_rng(seed)
    ucls = np.empty(n_boot)
    for i in range(n_boot):
        s = lt[rng.integers(0, len(lt), len(lt))]
        ucls[i] = np.exp(s.mean() + SIGMA_K * s.std(ddof=1))
    return {
        "lower": float(np.quantile(ucls, HOLD_Q_LOW)),
        "upper": float(np.quantile(ucls, HOLD_Q_HIGH)),
        "method": RULES["hold_band"],
        "n_boot": int(n_boot),
        "seed": int(seed),
        "n_train": int(len(tr)),
    }


HUMAN_CHECKPOINTS = {
    "hold_missing": ["재측정 여부 판단"],
    "hold_measurement": ["H4 측정 오류/장비 문제 판단"],
    "anomaly": ["H2 원인 후보 검수", "H3 승인"],
    "hold_borderline": ["담당자 이상 여부 판단"],
    "normal": [],
}
SEVERITY = {"anomaly": 4, "hold_missing": 3, "hold_measurement": 2, "hold_borderline": 1, "normal": 0}


def z_scores(values, pos_stats: dict) -> np.ndarray:
    """17점 값을 위치별 기준(position_stats)으로 표준화한 z. 표준편차 0 이하 위치·결측은 NaN."""
    return _z_scores(values, pos_stats)


def _z_scores(values, pos_stats: dict) -> np.ndarray:
    x = np.asarray(values, float)
    if x.shape != (N_POINTS,):
        raise ValueError(f"17점 값이 필요함 (받은 모양: {x.shape})")
    mu = np.asarray(pos_stats["mean"], float)
    sd = np.asarray(pos_stats["std"], float)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(sd > 0, (x - mu) / sd, np.nan)
    return z


def judge_metric(values, target_criteria: dict) -> dict:
    """한 지표(두께 또는 면저항)의 17점 값으로 판정. target_criteria = criteria[key]."""
    band = target_criteria["final_threshold"]["hold_band"]
    z = _z_scores(values, target_criteria["position_stats"])
    valid = np.isfinite(z)
    n_used = int(valid.sum())
    n_missing = N_POINTS - n_used
    res = {"decision": None, "B": None, "n_points_used": n_used, "n_missing": n_missing,
           "max_abs_z": None, "max_abs_z_position": None, "B_without_max": None, "note": None}
    if n_missing >= JUDGE_MISSING_HOLD:
        res["decision"] = "hold_missing"
        return res
    if n_missing > 0:
        res["note"] = f"결측 {n_missing}점 포함 계산"
    zv = z[valid]
    B = float(zv.std(ddof=1))
    imax = int(np.flatnonzero(valid)[np.argmax(np.abs(zv))])
    res.update(B=B, max_abs_z=float(abs(z[imax])), max_abs_z_position=imax + 1)
    if abs(z[imax]) >= JUDGE_Z_OUTLIER:
        rest = np.delete(z, imax)
        res["B_without_max"] = float(rest[np.isfinite(rest)].std(ddof=1))
        if res["B_without_max"] < band["lower"]:
            res["decision"] = "hold_measurement"
            return res
    if B > band["upper"]:
        res["decision"] = "anomaly"
    elif band["lower"] <= B <= band["upper"]:
        res["decision"] = "hold_borderline"
    else:
        res["decision"] = "normal"
    return res


def judge_wafer(thickness_values, resistance_values, criteria: dict, equipment=None) -> dict:
    """웨이퍼 한 장 판정. 통계 기준만 사용하며 원인·재가동 여부는 판단하지 않는다."""
    per = {
        "thickness": judge_metric(thickness_values, criteria["thickness"]),
        "resistance": judge_metric(resistance_values, criteria["resistance"]),
    }
    order = sorted(per.values(), key=lambda r: SEVERITY[r["decision"]], reverse=True)
    wafer = order[0]["decision"]
    eqf = criteria.get("equipment_check_final", {})
    warned = set()
    for key in ("thickness", "resistance"):
        warned.update(eqf.get(key, {}).get("warning_equipment", []))
    eq_warn = equipment is not None and str(equipment) in warned
    checkpoints = []
    for r in order:
        for c in HUMAN_CHECKPOINTS[r["decision"]]:
            if c not in checkpoints:
                checkpoints.append(c)
    if wafer == "anomaly" and eq_warn:
        checkpoints.append("H4 장비 점검 여부")
    return {
        **per,
        "wafer_decision": wafer,
        "equipment": equipment,
        "equipment_warning": bool(eq_warn),
        "human_checkpoints": checkpoints,
    }


DECISIONS = ("anomaly", "hold_borderline", "hold_measurement", "hold_missing", "normal")


def _equip_sort_key(name: str):
    m = re.search(r"(\d+)$", str(name))
    return (0, int(m.group(1))) if m else (1, str(name))


def judge_many(thickness_values, resistance_values, criteria: dict, equipment=None) -> list:
    """여러 웨이퍼에 judge_wafer 를 적용한 결과 목록. 입력: (n, 17) 배열 두 개, 장비 길이 n 또는 None."""
    T = np.asarray(thickness_values, float)
    R = np.asarray(resistance_values, float)
    eq = None if equipment is None else np.asarray(equipment, dtype=object)
    out = []
    for i in range(len(T)):
        e = None if eq is None else eq[i]
        if e is not None and not isinstance(e, str) and pd.isna(e):
            e = None
        out.append(judge_wafer(T[i], R[i], criteria, e))
    return out


def judge_dataset(thickness_values, resistance_values, criteria: dict, equipment=None) -> dict:
    """여러 웨이퍼에 judge_wafer 를 적용해 판정 분포를 집계한다."""
    return summarize_judgements(judge_many(thickness_values, resistance_values, criteria, equipment))


def summarize_judgements(results: list) -> dict:
    n = len(results)
    wafer = {d: 0 for d in DECISIONS}
    per = {m: {d: 0 for d in DECISIONS} for m in ("thickness", "resistance")}
    hm_eq: dict = {}
    for res in results:
        wafer[res["wafer_decision"]] += 1
        for m in ("thickness", "resistance"):
            per[m][res[m]["decision"]] += 1
        if res["wafer_decision"] == "hold_measurement":
            k = "<NA>" if res.get("equipment") is None else str(res["equipment"])
            hm_eq[k] = hm_eq.get(k, 0) + 1
    return {
        "n": int(n),
        "wafer_decision": {"counts": wafer, "ratios": {d: (wafer[d] / n if n else None) for d in DECISIONS}},
        "thickness": {"counts": per["thickness"]},
        "resistance": {"counts": per["resistance"]},
        "hold_measurement_by_equipment": {k: hm_eq[k] for k in sorted(hm_eq, key=_equip_sort_key)},
    }


# 경보 비교·사람 검토 비율 정의 (결과를 보고 바꾸지 말 것)
ALERT_SIGMA_K = 3.0              # 방식 A: 학습 구간 지표 B 평균 + 3×표준편차(ddof=1)
ALERT_NORMAL_TAIL = 0.00135      # 정규분포 가정 시 지표별 기대 초과 비율
HOLD_DECISIONS = ("hold_borderline", "hold_measurement", "hold_missing")


def needs_human_review(decision: str) -> bool:
    """웨이퍼(또는 지표) 판정이 사람 검토 대상인지. anomaly 또는 hold_* 이면 True.

    실데이터 집계(triage, alert_comparison)와 앱의 '사람 검토 대상' 배지가 모두 이 함수를 쓴다.
    """
    if decision == RULE_MISMATCH:
        return True
    if decision not in DECISIONS:
        raise ValueError(f"알 수 없는 판정: {decision!r}")
    return decision == "anomaly" or decision in HOLD_DECISIONS
TRIAGE_NOTE = "전수 확인 대비 검토 대상 비율이며 실제 업무시간 측정값이 아님"
ALERT_DEFINITIONS = {
    "method_A": (f"일반 3σ: 두께·면저항 각각 학습 구간 지표 B의 평균 + {ALERT_SIGMA_K:g}×표준편차(ddof=1)를 한계로, "
                 f"둘 중 하나라도 한계를 넘으면(>) 경보. 대상은 전체 구간(학습+평가) 웨이퍼"),
    "method_B": ("judge_wafer: anomaly = 자동 경보, hold_* = 검토 요청(사유별), "
                 "사람에게 가는 건수 = anomaly + hold_*"),
    "expected_normal": f"정규분포 가정 시 지표별 기대 경보 수 = n × {ALERT_NORMAL_TAIL}",
    "crosstab": "방식 A 경보 웨이퍼들이 방식 B에서 받은 웨이퍼 판정 개수",
    "triage": "사람 검토 = 웨이퍼 판정이 anomaly 또는 hold_*, 비율 = 개수 / 전체 웨이퍼 수",
}


def alert_comparison(b_by_metric: dict, train_mask, results: list) -> dict:
    """방식 A(일반 3σ)와 방식 B(judge_wafer) 경보 비교.

    b_by_metric: {"thickness": B 배열, "resistance": B 배열} (results 와 같은 순서, 같은 길이).
    train_mask: 같은 길이의 학습 구간 여부.
    """
    train_mask = np.asarray(train_mask, bool)
    n = len(results)
    alarm = np.zeros(n, bool)
    per_metric = {}
    for m, b in b_by_metric.items():
        b = np.asarray(b, float)
        if len(b) != n or len(train_mask) != n:
            raise ValueError("b_by_metric, train_mask, results 길이가 다름")
        tr = b[train_mask & np.isfinite(b)]
        limit = float(tr.mean() + ALERT_SIGMA_K * tr.std(ddof=1))
        ex = np.isfinite(b) & (b > limit)
        alarm |= ex
        per_metric[m] = {
            "limit": limit, "train_mean": float(tr.mean()), "train_std": float(tr.std(ddof=1)),
            "n_train": int(len(tr)), "exceed_count": int(ex.sum()),
            "expected_count_normal": n * ALERT_NORMAL_TAIL,
        }
    decisions = [r["wafer_decision"] for r in results]
    counts = {d: decisions.count(d) for d in DECISIONS}
    hold_total = sum(counts[d] for d in HOLD_DECISIONS)
    cross = {d: 0 for d in DECISIONS}
    for d, a in zip(decisions, alarm):
        if a:
            cross[d] += 1
    return {
        "definitions": {k: ALERT_DEFINITIONS[k] for k in ("method_A", "method_B", "expected_normal", "crosstab")},
        "constants": {"ALERT_SIGMA_K": ALERT_SIGMA_K, "ALERT_NORMAL_TAIL": ALERT_NORMAL_TAIL},
        "n": int(n),
        "method_A": {
            "alarm_count": int(alarm.sum()),
            "alarm_ratio": float(alarm.sum() / n) if n else None,
            "per_metric": per_metric,
        },
        "method_B": {
            "anomaly_count": counts["anomaly"],
            "hold_counts": {d: counts[d] for d in HOLD_DECISIONS},
            "hold_total": hold_total,
            "to_human_count": sum(1 for d in decisions if needs_human_review(d)),
        },
        "method_A_alarms_by_method_B_decision": cross,
    }


def triage(results: list) -> dict:
    n = len(results)
    decisions = [r["wafer_decision"] for r in results]
    review = sum(1 for d in decisions if needs_human_review(d))
    normal = decisions.count("normal")
    return {
        "definition": ALERT_DEFINITIONS["triage"],
        "n": int(n),
        "review_count": int(review),
        "review_ratio": review / n if n else None,
        "normal_count": int(normal),
        "normal_ratio": normal / n if n else None,
        "note": TRIAGE_NOTE,
    }


# ---------------------------------------------------------------------------
# 규칙 지문과 불일치 처리
# ---------------------------------------------------------------------------
RULE_FINGERPRINT_PREFIXES = ("HOLD_", "JUDGE_")
RULE_FINGERPRINT_RULES = ("hold_band", "judge_wafer")
RULE_MISMATCH = "hold_rule_mismatch"
RULE_MISMATCH_MESSAGE = ("판정 규칙과 기준 파일이 일치하지 않아 판정을 중단했습니다. "
                         "profile_data.py로 기준 파일을 다시 만들거나 규칙 변경을 승인해야 판정이 재개됩니다.")


def rule_fingerprint() -> dict:
    """현재 코드의 판정 상수(HOLD_*, JUDGE_*)와 rules.hold_band, rules.judge_wafer 로 만든 짧은 해시."""
    payload = {
        "constants": {k: CONSTANTS[k] for k in sorted(CONSTANTS) if k.startswith(RULE_FINGERPRINT_PREFIXES)},
        "rules": {k: RULES[k] for k in RULE_FINGERPRINT_RULES},
    }
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {
        "value": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
        "method": "sha256(json.dumps({constants: HOLD_*·JUDGE_*, rules: hold_band·judge_wafer}, "
                  "sort_keys=True, ensure_ascii=False, separators=(',', ':')))의 앞 12자리",
        "inputs": sorted(payload["constants"]) + [f"rules.{k}" for k in RULE_FINGERPRINT_RULES],
    }


def rule_check(criteria: dict) -> dict:
    """criteria.json 에 저장된 지문과 현재 코드의 지문 비교."""
    stored = (criteria.get("rule_fingerprint") or {}).get("value")
    current = rule_fingerprint()["value"]
    return {"match": stored is not None and stored == current, "stored": stored, "current": current}


def judge_with_rule_check(thickness_values, resistance_values, criteria: dict, equipment=None,
                          check: dict | None = None) -> dict:
    """규칙 지문이 일치하면 judge_wafer 결과, 불일치하면 판정을 중단하고 전부 hold_rule_mismatch.

    불일치 시 정상·이상(normal/anomaly)을 표시하지 않고, 사람 검토 대상으로 넘긴다.
    check 를 주면 지문 비교를 다시 하지 않는다(여러 웨이퍼를 한 번에 처리할 때).
    """
    check = check or rule_check(criteria)
    if check["match"]:
        return {**judge_wafer(thickness_values, resistance_values, criteria, equipment), "rule_check": check}
    blank = {"decision": RULE_MISMATCH, "B": None, "n_points_used": None, "n_missing": None,
             "max_abs_z": None, "max_abs_z_position": None, "B_without_max": None,
             "note": "규칙 불일치로 판정 중단"}
    return {
        "thickness": dict(blank),
        "resistance": dict(blank),
        "wafer_decision": RULE_MISMATCH,
        "equipment": equipment,
        "equipment_warning": False,
        "human_checkpoints": ["규칙 변경 승인 또는 profile_data.py로 기준 파일 재생성"],
        "rule_check": check,
    }


# ---------------------------------------------------------------------------
# JSON 직렬화
# ---------------------------------------------------------------------------
def jsonable(o):
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return [jsonable(v) for v in o.tolist()]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, Path):
        return str(o)
    return o
