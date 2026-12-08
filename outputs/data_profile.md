# 데이터 프로파일: apc_spc_AlCu_inputs_outputs.csv

생성 시각: 2026-12-08T09:50:07+00:00

> 공정 입력 변수(APC)는 변수별 무작위 배율로 스케일됨. 절대값·단위·물리적 크기를 해석하지 말 것.

## 1. 기본 프로파일

- 행 5208 / 열 178
- md5 `e62fe8e15a1fa330588ef1b30765c5fa` — Zenodo 표기와 일치

### 결측률 상위 10

| 컬럼 | 결측률 |
|---|---|
| WAFERCOUNT_RECIPE_MR | 68.57% |
| VOLTS_TARGET_DEP1_G | 67.86% |
| GAS2_DEP1_S | 64.94% |
| WAFERCOUNT_MR | 61.54% |
| LIFE_TARGET_RUN_I | 61.12% |
| T_RUN_ENG | 54.47% |
| PRESS_CHAMBER_DEP1_R | 54.19% |
| PRESS_TRANSFER_RUN_X | 54.19% |
| PRESS_IONGAUGE_BP_I_ENG | 52.40% |
| PRESS_IONGAUGE_BP_I_ENG1 | 50.56% |

### 상수 컬럼 (0개)

(없음)

### 라벨 분포 (원값)

- thickness: {'good': 5196, 'bad': 12}
- resistance: {'good': 5146, 'bad': 62}
- resistivity: {'good': 4913, 'bad': 295}
- overall: {'0': 4873, '1': 335}

### 메타 고유값 수

- bat_id: 5208
- wafer_id: 5208
- lot: 2951
- equipment: 16
- machine: 6
- slot: 10

- wafer_id 중복: {'duplicated_rows': 0, 'duplicated_ids': 0}

## 2. 역할 제안

- 기존 roles.json 유지 (덮어쓰려면 --force)
- inputs: 87개
- targets: 53개
- labels: 4개
- derived: 1개
- ids: 6개
- time: 4개
- unassigned: 23개
- unassigned 목록: AMPS_TARGET_20_90_DELTA_DEP1, AMPS_TARGET_20_90_DEP1_SPS, AMPS_TARGET_20_95_DELTA_DEP1, AMPS_TARGET_20_95_DEP1_SPS, DCBIAS_PLATEN_DEP1_I_MR, POWER_TARGET_DEP1_R_ENG, PRESS_IONGAUGE_BP_I_ENG, PRESS_IONGAUGE_BP_I_ENG1, RGA_FUNCTION_DAY, T_DEP1_PROCESS, T_DEP1_PROCESS_MR, T_LL_DEGAS_ST1, T_LL_DEGAS_ST1_MR, T_RECIPE, T_RECIPE_ENG, T_RUN, T_RUN_ENG, T_RUN_PRE1, T_RUN_PRE2, T_RUN_PRE_PROCESS, VOLTS_TARGET_DEP1_G, WAFERCOUNT_MR, WAFERCOUNT_RECIPE_MR

## 3. 학습 구간

- 방법: runstart 시간순 앞 70%
- n_train 3645 / n_test 1563
- 학습 2021-07-31 06:51:54 ~ 2024-03-06 13:53:41
- 평가 2024-03-06 13:55:07 ~ 2025-05-31 17:04:14

## 4~7. 두께

### 스케일링 판정: **unknown** → 지표 **B_rel**

- 비율 상대표준편차 최대 0.003931, 비율 중앙값 최대/최소 1
- 평균 프로파일 최대/최소 1.059

| 위치 | 비율 중앙값 | 비율 상대표준편차 | 비율 IQR/중앙값(참고) |
|---|---|---|---|
| 1 | 1.47228 | 0.003931 | 0.00033 |
| 2 | 1.47227 | 0.003158 | 0.0002557 |
| 3 | 1.47228 | 0.002805 | 0.0002237 |
| 4 | 1.47228 | 0.002413 | 0.0002074 |
| 5 | 1.47227 | 0.002591 | 0.000205 |
| 6 | 1.47228 | 0.002911 | 0.0002139 |
| 7 | 1.47228 | 0.003087 | 0.0002153 |
| 8 | 1.47228 | 0.003113 | 0.0002368 |
| 9 | 1.47228 | 0.003052 | 0.0002846 |
| 10 | 1.47228 | 0.002842 | 0.0003314 |
| 11 | 1.47228 | 0.00301 | 0.0003986 |
| 12 | 1.47229 | 0.003084 | 0.0004124 |
| 13 | 1.47227 | 0.003281 | 0.0004098 |
| 14 | 1.47226 | 0.003349 | 0.0004255 |
| 15 | 1.47227 | 0.003101 | 0.0004184 |
| 16 | 1.47227 | 0.003042 | 0.000404 |
| 17 | 1.47226 | 0.003226 | 0.0004093 |
- 결측 규칙으로 제외: 0행, 지표 NaN 총 0행

### 3σ 판정: **review**

- UCL 1.237, 학습 왜도 0.7934
- 초과율 학습 0.00631 (23건) / 평가 0.00128 (2건)
- drift_suspected: False
- 대안 log_3sigma: {'ucl': 1.700968731434508, 'log_mean': -0.6331934903987089, 'log_std': 0.38813047372762244, 'skew_train_log': -0.09388035797796393, 'exceed_rate_train': 0.00027434842249657066, 'exceed_rate_test': 0.0}
- 대안 quantile_99_865: {'ucl': 1.358145593316296, 'quantile': 0.99865, 'exceed_rate_train': 0.0013717421124828531, 'exceed_rate_test': 0.0}

### 장비별 점검 (equipment) — per_equipment_review: True

| 장비 | n | 학습 평균 | 초과율 | 플래그 |
|---|---|---|---|---|
| equipment_1 | 423 | 0.5434 | 0.01182 | False |
| equipment_10 | 190 | 0.6323 | 0.005263 | False |
| equipment_11 | 315 | 0.5412 | 0 | False |
| equipment_12 | 261 | 0.8017 | 0 | False |
| equipment_13 | 431 | 0.5735 | 0 | False |
| equipment_14 | 440 | 0.5371 | 0.002273 | False |
| equipment_15 | 400 | 0.7629 | 0.0275 | True |
| equipment_16 | 264 | 0.4829 | 0 | False |
| equipment_2 | 420 | 0.5836 | 0 | False |
| equipment_3 | 313 | 0.6469 | 0.00639 | False |
| equipment_4 | 257 | 0.4708 | 0 | False |
| equipment_5 | 205 | 0.4573 | 0 | False |
| equipment_6 | 188 | 0.4809 | 0 | False |
| equipment_7 | 307 | 0.5217 | 0 | False |
| equipment_8 | 382 | 0.5677 | 0.01309 | False |
| equipment_9 | 412 | 0.4819 | 0 | False |

### 라벨 정합 (참고용)

- 참고용. 품질 라벨은 비공개 허용 한계 기준의 규격 이탈(17점 중 하나라도 벗어나면 Bad)이며 균일도가 아니다. 낮은 일치도는 균일도 기준의 오류를 뜻하지 않는다.
- 라벨: quality_thickness / 인코딩: 문자열 ['bad', 'good']
- ROC-AUC: 0.8426
- 교차표: {'ucl_exceed': {'good': 25, 'bad': 0}, 'within_ucl': {'good': 5171, 'bad': 12}}

## 4~7. 면저항

### 스케일링 판정: **unknown** → 지표 **B_rel**

- 비율 상대표준편차 최대 0.003931, 비율 중앙값 최대/최소 1
- 평균 프로파일 최대/최소 1.07

| 위치 | 비율 중앙값 | 비율 상대표준편차 | 비율 IQR/중앙값(참고) |
|---|---|---|---|
| 1 | 1.47228 | 0.003931 | 0.00033 |
| 2 | 1.47227 | 0.003158 | 0.0002557 |
| 3 | 1.47228 | 0.002805 | 0.0002237 |
| 4 | 1.47228 | 0.002413 | 0.0002074 |
| 5 | 1.47227 | 0.002591 | 0.000205 |
| 6 | 1.47228 | 0.002911 | 0.0002139 |
| 7 | 1.47228 | 0.003087 | 0.0002153 |
| 8 | 1.47228 | 0.003113 | 0.0002368 |
| 9 | 1.47228 | 0.003052 | 0.0002846 |
| 10 | 1.47228 | 0.002842 | 0.0003314 |
| 11 | 1.47228 | 0.00301 | 0.0003986 |
| 12 | 1.47229 | 0.003084 | 0.0004124 |
| 13 | 1.47227 | 0.003281 | 0.0004098 |
| 14 | 1.47226 | 0.003349 | 0.0004255 |
| 15 | 1.47227 | 0.003101 | 0.0004184 |
| 16 | 1.47227 | 0.003042 | 0.000404 |
| 17 | 1.47226 | 0.003226 | 0.0004093 |
- 결측 규칙으로 제외: 0행, 지표 NaN 총 0행

### 3σ 판정: **review**

- UCL 1.168, 학습 왜도 0.8207
- 초과율 학습 0.007956 (29건) / 평가 0.002559 (4건)
- drift_suspected: False
- 대안 log_3sigma: {'ucl': 1.5757894030846082, 'log_mean': -0.6735633685302894, 'log_std': 0.3761065745175478, 'skew_train_log': -0.05293605081950869, 'exceed_rate_train': 0.00027434842249657066, 'exceed_rate_test': 0.0}
- 대안 quantile_99_865: {'ucl': 1.2748067853727771, 'quantile': 0.99865, 'exceed_rate_train': 0.0013717421124828531, 'exceed_rate_test': 0.0006397952655150352}

### 장비별 점검 (equipment) — per_equipment_review: True

| 장비 | n | 학습 평균 | 초과율 | 플래그 |
|---|---|---|---|---|
| equipment_1 | 423 | 0.514 | 0.01418 | False |
| equipment_10 | 190 | 0.6005 | 0 | False |
| equipment_11 | 315 | 0.5166 | 0 | False |
| equipment_12 | 261 | 0.7565 | 0 | False |
| equipment_13 | 431 | 0.5326 | 0 | False |
| equipment_14 | 440 | 0.5082 | 0.01136 | False |
| equipment_15 | 400 | 0.7587 | 0.035 | True |
| equipment_16 | 264 | 0.4873 | 0 | False |
| equipment_2 | 420 | 0.5537 | 0.004762 | False |
| equipment_3 | 313 | 0.6153 | 0.00639 | False |
| equipment_4 | 257 | 0.4612 | 0 | False |
| equipment_5 | 205 | 0.4667 | 0 | False |
| equipment_6 | 188 | 0.4708 | 0 | False |
| equipment_7 | 307 | 0.4997 | 0.003257 | False |
| equipment_8 | 382 | 0.5443 | 0.007853 | False |
| equipment_9 | 412 | 0.448 | 0 | False |

### 라벨 정합 (참고용)

- 참고용. 품질 라벨은 비공개 허용 한계 기준의 규격 이탈(17점 중 하나라도 벗어나면 Bad)이며 균일도가 아니다. 낮은 일치도는 균일도 기준의 오류를 뜻하지 않는다.
- 라벨: quality_resistance / 인코딩: 문자열 ['bad', 'good']
- ROC-AUC: 0.8236
- 교차표: {'ucl_exceed': {'good': 29, 'bad': 4}, 'within_ucl': {'good': 5117, 'bad': 58}}

## 판정 규칙

- missing: 17점 중 15점 이상 있으면 있는 점으로 계산, 14점 이하면 NaN
- scaling: 비율 = 비저항/(두께×면저항), 위치별 중앙값과 상대표준편차(std/|mean|). 모든 위치 상대표준편차 < 0.01 이고 중앙값이 모두 1±0.01 → same_scale(지표 A); 모든 위치 상대표준편차 < 0.01 이고 중앙값 최대/최소 > 1.05 → per_position_scale(지표 B); 그 외 → unknown(지표 B, 배율 영향을 받지 않는 쪽을 보수적으로 선택)
- threshold: 균일도는 클수록 나쁨 → 위쪽 한계만. UCL = 학습 평균 + 3×학습 표준편차(ddof=1). |학습 왜도| < 1 이고 학습 초과율 ≤ 0.5% → keep_3sigma, 아니면 review (대안: 로그 변환 후 3σ, 학습 구간 0.99865 분위수). 초과 0건은 정상으로 봄
- drift: 평가 초과율 ≥ 3 × 학습 초과율 → drift_suspected. 학습 초과가 0건이면 기준율을 1/n_train 으로 둠(0×3=0 비교로 항상 참이 되는 것을 막기 위함)
- equipment: 전체 UCL 기준, 장비별 초과율(학습+평가 전체 행) ≥ 3 × 전체 초과율 → per_equipment_review. 전체 초과가 0건이면 기준율을 1/n 으로 둠
- hold_band: 학습 구간 지표 B를 복원추출 부트스트랩 1000회(numpy default_rng(42).integers) 재표본추출, 매회 로그 3σ UCL = exp(log_mean + 3×log_std(ddof=1)) 계산. 2.5%·97.5% 분위수를 hold_band lower/upper 로. position_stats(표준화 기준)는 고정하고 지표 값만 재표본추출
- judge_wafer: 두께·면저항 각각 순서대로 먼저 걸리는 것: (1) 결측 3점 이상 → hold_missing; (2) 최대 |z| ≥ 4 이고 그 점을 뺀 나머지로 다시 계산한 B < hold_band.lower → hold_measurement; (3) B > hold_band.upper → anomaly; (4) lower ≤ B ≤ upper → hold_borderline; (5) 그 외 normal. z = (값 - position_stats.mean) / position_stats.std, B = 유효 점 z의 표준편차(ddof=1). 결측 2점(이하)이면 있는 점으로 계산하고 note 기록. 웨이퍼 판정 = 두 지표 중 더 무거운 것 (anomaly > hold_* > normal; hold_* 끼리는 hold_missing > hold_measurement > hold_borderline 순). 장비가 equipment_check_final 경고 대상(두께·면저항 목록 합집합)이면 equipment_warning=true

- 표현 규칙: 보고서에는 '규격 이탈'이 아니라 '평소 분포 대비 이탈'로 표현

데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)
