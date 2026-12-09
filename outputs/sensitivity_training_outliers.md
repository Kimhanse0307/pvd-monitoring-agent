# 민감도 분석: 학습 구간의 측정 오류 의심 웨이퍼 제외

> 보고용 민감도 분석. 채택한 기준(outputs/criteria.json)은 바꾸지 않는다.

- 생성 시각: 2026-12-09T13:50:05+09:00
- 기준 파일 규칙 지문: 5367eb1e5370
- 학습 구간: runstart 시간순 앞 70%

## 절차

- 원래 기준으로 학습 구간을 judge_many 로 판정해 wafer_decision == hold_measurement 인 웨이퍼를 뺌
- 남은 학습 구간으로 지표별 position_stats, 지표 B, 로그 3σ(UCL = exp(log_mean + 3×log_std)), bootstrap_hold_band(1000회, 시드 42)
- 평가 구간을 원래 기준과 다시 만든 기준으로 각각 judge_many 판정

- 재현 확인(원래 학습 구간으로 같은 절차를 돌려 criteria.json 값과 비교): 통과 (15/15항목 일치)

## 뺀 웨이퍼

- 학습 구간 3645장 중 26장을 빼서 3619장으로 다시 계산

| 장비 | 뺀 웨이퍼 수 |
|---|---|
| equipment_3 | 3 |
| equipment_5 | 7 |
| equipment_6 | 6 |
| equipment_8 | 2 |
| equipment_10 | 7 |
| equipment_16 | 1 |

## 기준값과 보류 구간 (원래 vs 다시 계산)

| 지표 | 항목 | 원래 | 다시 계산 |
|---|---|---|---|
| 두께 | ucl | 1.700969 | 1.711826 |
| 두께 | hold_band_lower | 1.657894 | 1.665024 |
| 두께 | hold_band_upper | 1.745724 | 1.753416 |
| 두께 | log_mean | -0.633193 | -0.624354 |
| 두께 | log_std | 0.388130 | 0.387305 |
| 두께 | n_train | 3645 | 3619 |
| 면저항 | ucl | 1.575789 | 1.626618 |
| 면저항 | hold_band_lower | 1.539271 | 1.586371 |
| 면저항 | hold_band_upper | 1.618674 | 1.667056 |
| 면저항 | log_mean | -0.673563 | -0.632267 |
| 면저항 | log_std | 0.376107 | 0.372924 |
| 면저항 | n_train | 3645 | 3619 |

## 평가 구간 판정 분포 (원래 vs 다시 계산, 1563장)

| 웨이퍼 판정 | 원래 | 다시 계산 |
|---|---|---|
| anomaly | 0 | 0 |
| hold_borderline | 0 | 0 |
| hold_measurement | 5 | 7 |
| hold_missing | 0 | 0 |
| normal | 1558 | 1556 |

| 지표별 판정 | 원래 | 다시 계산 |
|---|---|---|
| 두께 anomaly | 0 | 0 |
| 두께 hold_borderline | 0 | 0 |
| 두께 hold_measurement | 0 | 0 |
| 두께 hold_missing | 0 | 0 |
| 두께 normal | 1563 | 1563 |
| 면저항 anomaly | 0 | 0 |
| 면저항 hold_borderline | 0 | 0 |
| 면저항 hold_measurement | 5 | 7 |
| 면저항 hold_missing | 0 | 0 |
| 면저항 normal | 1558 | 1556 |

### 판정이 바뀐 웨이퍼 (원래 -> 다시 계산)

- normal -> hold_measurement: 2장 (V6F02JK301, V6G0265L21)

## anomaly 건수

- 원래 기준: 0장
- 다시 만든 기준: 0장

## 해석

학습 구간의 측정 오류 의심 웨이퍼는 실데이터 자동 이상 0장이라는 결론을 바꾸지 않았다.

## 범위

- 제외 대상 = 원래 기준으로 학습 구간을 판정했을 때 웨이퍼 판정(wafer_decision)이 hold_measurement 인 웨이퍼.
- 제외는 한 번만 했다(다시 만든 기준으로 학습 구간을 다시 판정해 반복 제외하지 않았다).
- 다시 판정한 범위는 평가 구간뿐이다.
- 장비 경고(equipment_check_final)는 다시 계산하지 않았다. 웨이퍼 판정(wafer_decision)에는 쓰이지 않는다.
- 지표 B와 기준값은 스케일 여부 미확정 값이라 절대값을 해석하지 않는다.

데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)
