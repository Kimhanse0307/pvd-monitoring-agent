# 품질 라벨 대조 (실데이터)

- 데이터: `data/apc_spc_AlCu_inputs_outputs.csv` (md5 `e62fe8e15a1fa330588ef1b30765c5fa`, Zenodo 표기 md5와 일치: True)
- 범위: 학습+평가 구간 전체 (runstart 시간순 앞 70% 분할의 합집합), 5,208장 (학습 3,645, 평가 1,563)
- 우리 규칙: `pvd_core.judge_wafer` 웨이퍼 판정. 사람 검토 대상 = `needs_human_review` (anomaly 또는 hold_*)
- 일반 3σ: 두께·면저항 각각 학습 구간 지표 B 평균 + 3×표준편차(ddof=1) 초과(>) 시 경보, 둘 중 하나라도 경보면 검토 대상. 한계: 두께 1.236930620841747, 면저항 1.1680725423088094
- 재계산 값과 `outputs/criteria.json`의 real_data_judgement, alert_comparison, triage 값 대조: 모두 일치 (16개 항목)
- Bad 비율 = Bad 개수 / 해당 라벨이 있는 웨이퍼 수. 라벨 결측: quality_thickness 0, quality_resistance 0, quality_overall 0
- `criteria.json`과 판정 규칙은 바꾸지 않았다.

## 1. 그룹별 (일반 3σ × 우리 규칙)

| 그룹 | 웨이퍼 수 | quality_thickness Bad | Bad 비율 | quality_resistance Bad | Bad 비율 | quality_overall Bad | Bad 비율 |
|---|---|---|---|---|---|---|---|
| 일반 3σ만 검토 대상 | 36 | 0 | 0.00% | 5 | 13.89% | 9 | 25.00% |
| 둘 다 | 5 | 1 | 20.00% | 1 | 20.00% | 1 | 20.00% |
| 우리 규칙만 | 28 | 6 | 21.43% | 23 | 82.14% | 26 | 92.86% |
| 둘 다 아님 | 5,139 | 5 | 0.10% | 33 | 0.64% | 299 | 5.82% |
| 전체 | 5,208 | 12 | 0.23% | 62 | 1.19% | 335 | 6.43% |

## 2. 우리 규칙 판정 유형별

hold_measurement 세분: 지표별 판정이 hold_measurement 인 지표 기준 (두께만 = 두께만 hold_measurement).

| 웨이퍼 판정 | 웨이퍼 수 | quality_thickness Bad | Bad 비율 | quality_resistance Bad | Bad 비율 | quality_overall Bad | Bad 비율 |
|---|---|---|---|---|---|---|---|
| hold_borderline | 2 | 0 | 0.00% | 0 | 0.00% | 0 | 0.00% |
| hold_measurement (두께만) | 4 | 4 | 100.00% | 1 | 25.00% | 4 | 100.00% |
| hold_measurement (면저항만) | 24 | 0 | 0.00% | 20 | 83.33% | 20 | 83.33% |
| hold_measurement (둘 다) | 3 | 3 | 100.00% | 3 | 100.00% | 3 | 100.00% |
| hold_measurement 합계 | 31 | 7 | 22.58% | 24 | 77.42% | 27 | 87.10% |
| normal | 5,175 | 5 | 0.10% | 38 | 0.73% | 308 | 5.95% |
| anomaly | 0 | 0 | - | 0 | - | 0 | - |
| hold_missing | 0 | 0 | - | 0 | - | 0 | - |
| 전체 | 5,208 | 12 | 0.23% | 62 | 1.19% | 335 | 6.43% |

## 3. 숫자 대조표

### 3-1. hold_measurement 31장 세분

| 세분 | 장수 | 다른 지표의 판정 |
|---|---|---|
| 두께만 | 4 | 면저항: normal 4 |
| 면저항만 | 24 | 두께: normal 24 |
| 둘 다 | 3 | - |
| 합계 | 31 | criteria.json real_data_judgement.hold_measurement = 31 |

### 3-2. hold_borderline 2장

| wafer_id | 장비 | runstart | 구간 | 지표 | 판정 | B | 보류 하한 | 보류 상한 | 확정 기준(UCL) | 최대 \|z\| | 위치 | 그 점 뺀 B | 일반 3σ 한계 | 일반 3σ 경보 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| V612529912 | equipment_1 | 2021-08-03 13:06:19 | 학습 | 두께 | normal | 1.6349122748435454 | 1.6578940694390965 | 1.7457240593006131 | 1.700968731434508 | 2.9983554626351516 | 10 | - | 1.236930620841747 | True |
| V612529912 | equipment_1 | 2021-08-03 13:06:19 | 학습 | 면저항 | hold_borderline | 1.5460676761773426 | 1.5392709553934159 | 1.6186735972062718 | 1.5757894030846082 | 3.0532024880608444 | 10 | - | 1.1680725423088094 | True |
| V625022807 | equipment_3 | 2021-12-22 17:43:00 | 학습 | 두께 | hold_borderline | 1.7091544950543798 | 1.6578940694390965 | 1.7457240593006131 | 1.700968731434508 | 3.790954328055122 | 13 | - | 1.236930620841747 | True |
| V625022807 | equipment_3 | 2021-12-22 17:43:00 | 학습 | 면저항 | hold_borderline | 1.6095108266892033 | 1.5392709553934159 | 1.6186735972062718 | 1.5757894030846082 | 3.43855423915576 | 13 | - | 1.1680725423088094 | True |

그 점 뺀 B: `judge_wafer`는 최대 |z| ≥ 4일 때만 계산한다(- = 계산 안 함). 일반 3σ 경보: 그 지표의 B가 일반 3σ 한계를 넘었는지.

라벨 값:

| wafer_id | quality_thickness | quality_resistance | quality_overall |
|---|---|---|---|
| V612529912 | good | good | 0 |
| V625022807 | good | good | 0 |

### 3-3. equipment_5, 6, 10 의 hold_measurement

| 장비 | 전체 장수 | 학습 장수 | 평가 장수 | hold_measurement | 학습 | 평가 | 두께만 | 면저항만 | 둘 다 | criteria.json hold_measurement_by_equipment |
|---|---|---|---|---|---|---|---|---|---|---|
| equipment_5 | 205 | 87 | 118 | 7 | 7 | 0 | 0 | 7 | 0 | 7 |
| equipment_6 | 188 | 74 | 114 | 6 | 6 | 0 | 1 | 5 | 0 | 6 |
| equipment_10 | 190 | 76 | 114 | 8 | 7 | 1 | 1 | 7 | 0 | 8 |
| 3대 합계 | 583 | 237 | 346 | 21 | 20 | 1 | 2 | 19 | 0 | 21 |
| 전체 장비 | 5,208 | 3,645 | 1,563 | 31 | 26 | 5 | 4 | 24 | 3 | 31 |

## 4. 사용한 라벨 칼럼

원본 CSV 1행은 제목 줄(`apc_spc_AlCu_inputs_outputs`)이고, 2행이 헤더(구분자 `;`, 178개 칼럼)다. 아래 칼럼은 이 헤더에 그대로 있는 이름이며, `pvd_core.load_csv`는 읽기만 하고 칼럼을 만들거나 바꾸지 않는다.

| 용도 | 원래 칼럼 이름 | 원본 헤더(2행)에서의 위치 | 원본 값 분포 (전체 파일) | Bad 변환 |
|---|---|---|---|---|
| quality_thickness | `quality_thickness` | 175번째 | good: 5,196, bad: 12 | `pvd_core.to_bad`: good→Good, bad→Bad |
| quality_resistance | `quality_resistance` | 176번째 | good: 5,146, bad: 62 | `pvd_core.to_bad`: good→Good, bad→Bad |
| quality_overall | `quality_overall` | 178번째 | 0: 4,873, 1: 335 | `pvd_core.to_bad`: 0→0, 1→1 (1=Bad 가정, 데이터 문서에 인코딩 명시 없음) |

`quality_overall` 원본 값 × (quality_thickness, quality_resistance, quality_resistivity 중 하나 이상 bad) (전체 파일, 값만):

| overall 원본 값 | 하나 이상 bad | 모두 good |
|---|---|---|
| 0 | 0 | 4,873 |
| 1 | 335 | 0 |
