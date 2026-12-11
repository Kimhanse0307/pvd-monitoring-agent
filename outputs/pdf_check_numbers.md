# PDF 숫자 다시 계산(실데이터)

> 보고용 계산. 채택한 기준(outputs/criteria.json)과 판정 규칙은 바꾸지 않는다.

- 생성 시각: 2026-12-11T11:43:42+09:00
- 기준 파일 규칙 지문: 5367eb1e5370
- 범위: 학습+평가 구간 5208장 (runstart 시간순 앞 70%, 학습 3645 / 평가 1563)
- 재현 확인(criteria.json 과 같음): 판정 {'anomaly': 0, 'hold_borderline': 2, 'hold_measurement': 31, 'hold_missing': 0, 'normal': 5175}, 일반 3σ 경보 41장, 사람 검토 33장

## a. hold_measurement 웨이퍼에서 '한 점 이탈' 규칙이 없다면

- 뺀 규칙: judge_metric 두 번째 규칙: 최대 |z| ≥ 4 이고 그 점을 뺀 B < hold_band.lower → hold_measurement
- 다시 판정: 지표 B 와 hold_band 로만 다시 판정(B > upper: anomaly, lower ≤ B ≤ upper: hold_borderline, B < lower: normal, 결측 3점 이상 hold_missing 은 그대로). 웨이퍼 = 두 지표 중 심각도 높은 쪽

- 대상 31장 → normal 31장

| 웨이퍼 | 장비 | 구간 | 원래(두께/면저항) | 규칙 없이(두께/면저항) | 규칙 없이 웨이퍼 |
|---|---|---|---|---|---|
| V625043614 | equipment_8 | 학습 구간 | hold_measurement / normal | normal / normal | normal |
| V625393713 | equipment_3 | 학습 구간 | hold_measurement / hold_measurement | normal / normal | normal |
| V625759719 | equipment_3 | 학습 구간 | hold_measurement / normal | normal / normal | normal |
| V636334513 | equipment_8 | 학습 구간 | hold_measurement / hold_measurement | normal / normal | normal |
| V636378723 | equipment_3 | 학습 구간 | hold_measurement / hold_measurement | normal / normal | normal |
| V6F02ETT01 | equipment_6 | 학습 구간 | hold_measurement / normal | normal / normal | normal |
| V6F02ETT02 | equipment_10 | 학습 구간 | hold_measurement / normal | normal / normal | normal |
| V6F02ETT15 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636030913 | equipment_6 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636419101 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636419102 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636385509 | equipment_6 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V625107918 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V625046411 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636338023 | equipment_6 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636187302 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V636166803 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02FW801 | equipment_6 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02FW802 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02G0G09 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V625343413 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02GHT07 | equipment_10 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02GHT08 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02GUR17 | equipment_16 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02GWW12 | equipment_5 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6F02J2U19 | equipment_6 | 학습 구간 | normal / hold_measurement | normal / normal | normal |
| V6G022UK04 | equipment_1 | 평가 구간 | normal / hold_measurement | normal / normal | normal |
| V6G01XL921 | equipment_14 | 평가 구간 | normal / hold_measurement | normal / normal | normal |
| V6G01YN905 | equipment_15 | 평가 구간 | normal / hold_measurement | normal / normal | normal |
| V6H20A6W04 | equipment_10 | 평가 구간 | normal / hold_measurement | normal / normal | normal |
| V6G024G720 | equipment_12 | 평가 구간 | normal / hold_measurement | normal / normal | normal |

## b. 우리 규칙과 일반 3σ 교차, 규격 Bad

- 우리 규칙: needs_human_review(웨이퍼 판정)
- 일반 3σ: 일반 3σ: 두께·면저항 각각 학습 구간 지표 B의 평균 + 3×표준편차(ddof=1)를 한계로, 둘 중 하나라도 한계를 넘으면(>) 경보. 대상은 전체 구간(학습+평가) 웨이퍼
- 규격 Bad: quality_overall 라벨 Bad(참고용, 규격 이탈 기준). 괄호는 quality_thickness 나 quality_resistance 가 Bad인 장수

| 구간 | 장수 | 우리 규칙만 | 둘 다 | 일반 3σ만 | 둘 다 아님 |
|---|---|---|---|---|---|
| 학습 구간 | 3645 | 25장 (Bad 24, 두께·면저항 Bad 24) | 3장 (Bad 1, 두께·면저항 Bad 1) | 32장 (Bad 8, 두께·면저항 Bad 4) | 3585장 (Bad 248, 두께·면저항 Bad 26) |
| 평가 구간 | 1563 | 3장 (Bad 2, 두께·면저항 Bad 2) | 2장 (Bad 0, 두께·면저항 Bad 0) | 4장 (Bad 1, 두께·면저항 Bad 1) | 1554장 (Bad 51, 두께·면저항 Bad 9) |
| 전체(학습+평가) | 5208 | 28장 (Bad 26, 두께·면저항 Bad 26) | 5장 (Bad 1, 두께·면저항 Bad 1) | 36장 (Bad 9, 두께·면저항 Bad 5) | 5139장 (Bad 299, 두께·면저항 Bad 35) |

## c. 비저항 ÷ (두께 × 면저항)의 상대 표준편차

- 17점 전체를 한데 모아: 0.003075 (0.3075%), 값 88536개(5208행)
- 참고: 위치별 상대 표준편차 최소 0.002413, 최대 0.003931

## d. hold_measurement 장비별

| 장비 | 장수 |
|---|---|
| equipment_1 | 1 |
| equipment_3 | 3 |
| equipment_5 | 7 |
| equipment_6 | 6 |
| equipment_8 | 2 |
| equipment_10 | 8 |
| equipment_12 | 1 |
| equipment_14 | 1 |
| equipment_15 | 1 |
| equipment_16 | 1 |

- 합계 31장. equipment_5, equipment_6, equipment_10: 21장, 그중 학습 구간 20장
- 장비별: equipment_5 7장(학습 7), equipment_6 6장(학습 6), equipment_10 8장(학습 7)

## e. 최종 기준 UCL 초과 웨이퍼 수

- 지표 B 가 최종 기준 UCL(criteria.json final_threshold.ucl)보다 큰 웨이퍼 수. B 가 있는 웨이퍼만 셈. criteria.json threshold.alternatives.log_3sigma 의 exceed_rate × threshold.n_train·n_test 와 대조

| 지표 | UCL | 학습 구간 | 평가 구간 | criteria.json(학습 / 평가) |
|---|---|---|---|---|
| thickness | 1.700969 | 1/3,645 | 0/1,563 | 0.00027434842249657066 × 3645 / 0.0 × 1563 |
| resistance | 1.575789 | 1/3,645 | 0/1,563 | 0.00027434842249657066 × 3645 / 0.0 × 1563 |

데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)
