# 가상 샘플 데이터 (SYNTHETIC)

**실데이터 분포를 반영한 가상 데이터**다. 실제 공정에서 측정한 웨이퍼가 아니다. 데모 입력 전용이며, 이 데이터로 얻은 결과를 실데이터 결과처럼 표현하지 않는다.

**결측 케이스는 실데이터에 없는 설계 시나리오(실데이터 17점 결측률 0)**다.

## 파일

- `sample_wafers_SYNTHETIC.csv`: 에이전트 입력. wafer_id, equipment, runstart, RAW_VALUE_t_1~17, RAW_VALUE_r_1~17, is_synthetic(True). 표준 CSV(쉼표 구분, UTF-8, 제목 줄 없음). `pvd_core.load_sample`로 읽는다.
- `sample_truth_SYNTHETIC.csv`: 채점 전용 정답. 에이전트에 주지 않는다. case_type, affected_metric, target_B_thickness, target_B_resistance, spike_position(1부터), missing_positions(1부터, `|` 구분), scenario_id(A/B/C, 시나리오가 아니면 빈 값), scenario_role(member/target), expected_findings(target 행에만).

## 실데이터에서 가져온 통계 (outputs/criteria.json)

- 두께·면저항 각각 위치별 학습 구간 평균·표준편차(`position_stats`): z를 원래 값으로 되돌릴 때 사용
- 지표 B 로그 분포(`final_threshold.log_mean`, `log_std`): normal 목표 B 추출
- 보류 구간(`final_threshold.hold_band.lower`, `upper`): 케이스 경계
- 장비별 경고 대상(`equipment_check_final.*.warning_equipment`): anomaly_edge 장비 배정

| 지표 | log_mean | log_std | hold_band.lower | hold_band.upper |
|---|---|---|---|---|
| thickness | -0.6331934903987089 | 0.38813047372762244 | 1.6578940694390965 | 1.7457240593006131 |
| resistance | -0.6735633685302894 | 0.3761065745175478 | 1.5392709553934159 | 1.6186735972062718 |

## 생성 규칙 요약

- 총 200장, 시드 42. 케이스:
  - normal / 적용 지표 none: 165장
  - anomaly_edge / 적용 지표 thickness: 4장
  - anomaly_edge / 적용 지표 both: 6장
  - borderline / 적용 지표 thickness: 3장
  - borderline / 적용 지표 resistance: 3장
  - measurement_suspect / 적용 지표 thickness: 2장
  - measurement_suspect / 적용 지표 resistance: 2장
  - missing_ok / 적용 지표 both: 4장 (결측 2점)
  - missing_fail / 적용 지표 both: 2장 (결측 3점)
  - missing_fail / 적용 지표 both: 1장 (결측 4점)
  - repeat_spike / 적용 지표 resistance: 3장
  - rising_trend / 적용 지표 thickness: 5장
- 두께·면저항 각각 위치별 표준화 값 z(17개)를 만든 뒤 원래 값 = 위치 평균 + 위치 표준편차 × z
- 표준정규 17개를 평균 0으로 맞추고 표준편차(ddof=1)가 목표 B가 되도록 배율 조정, 웨이퍼 공통 성분 c ~ N(0, 0.5²)를 17점에 똑같이 더함(B 불변)
- normal: 목표 B ~ 로그정규(log_mean, log_std) 중 hold_band.lower 미만, 최대 |z| < 4
- anomaly_edge: normal 위에 위치 13~17의 z에 같은 부호 이동량을 0.05씩 키워 B ≥ hold_band.upper × 1.2, 최대 |z| 점을 빼도 B > upper. equipment_15에 4장, equipment_12·14에 1장씩, 나머지 4장은 경고 대상이 아닌 장비
- borderline: 목표 B ~ 균등(lower, upper), 최대 |z| < 4
- measurement_suspect: normal 위에 무작위 한 점의 z를 ±6로, 그 점을 뺀 16점 B < lower
- missing_ok / missing_fail: normal 위에 무작위 위치를 두 지표 모두 결측(NaN)
- repeat_spike (시나리오 A 전용): measurement_suspect와 같은 규칙이되 스파이크 위치를 면저항 위치 9, 방향 +로 고정(z = +6). 부호 난수는 그대로 뽑고 결과만 +로 덮어씀
- rising_trend (시나리오 C 전용): normal과 같은 규칙이되 두께 목표 B를 추출하지 않고 0.8, 1, 1.2, 1.4, 1.55로 고정
- 영향받지 않는 지표는 normal
- 생성 후 `pvd_core.uniformity_rel_fixed`(지표 B)와 `pvd_core.judge_wafer`로 재계산해 조건을 확인하고, 불충족 웨이퍼만 다시 생성(최대 100회)
- runstart 순서: 시나리오가 아닌 웨이퍼를 무작위로 섞고, 시나리오마다 같은 장비 웨이퍼 사이의 한 구간을 무작위로 골라 그 구간 안에 시나리오 웨이퍼를 순서대로 넣음(사이사이에 다른 장비 웨이퍼가 들어갈 수 있음)
- runstart는 2026-12-01 00:00:00부터 30분 간격, wafer_id는 S0001~S0200
- target_B: normal·borderline은 추출한 목표값, rising_trend는 고정 목표값, anomaly_edge는 이동 후 B, measurement_suspect·repeat_spike·missing은 스파이크·결측 적용 전 목표값

## 설계 시나리오 A, B, C (에이전트 시연용)

**에이전트가 이웃 웨이퍼를 근거로 쓰는지 보기 위해 만든 설계 시나리오**다. 실데이터에서 관찰한 사례가 아니다.

- 이웃 웨이퍼 = 같은 장비에서 runstart 기준 직전 웨이퍼들.
- 시나리오 구간(첫 웨이퍼~target)에는 같은 장비의 다른 웨이퍼가 끼지 않는다. 다른 장비 웨이퍼는 끼어 있을 수 있다.
- 마지막 웨이퍼가 target, 나머지가 member다. expected_findings는 target 행에만 적는다.

| 시나리오 | 장비 | 웨이퍼 (runstart 순) | 기대 판정 | expected_findings |
|---|---|---|---|---|
| A 반복 이탈 | equipment_6 | repeat_spike 3장: 면저항 위치 9만 z = +6, 나머지는 normal 조건 | 3장 모두 hold_measurement | repeat_position |
| B 상충 근거 | equipment_15 | normal 5장 → anomaly_edge(두께·면저항 모두) 1장 | 앞 5장 normal, 마지막 anomaly + 장비 경고 | conflicting_evidence |
| C 경계 + 상승 추세 | equipment_9 | rising_trend 5장(두께 B 0.8, 1, 1.2, 1.4, 1.55) → borderline(두께) 1장, 면저항은 normal | 앞 5장 normal, 마지막 hold_borderline | rising_trend |

- 장수 계산: B의 앞 5장은 normal에, 마지막 장은 anomaly_edge 10장 중 equipment_15 배정 4장 중 하나로 센다. C의 마지막 장은 borderline 6장 중 두께 3장 중 하나로 센다. repeat_spike 3장과 rising_trend 5장은 시나리오 전용 케이스이고, 그만큼 normal을 줄여 총 장수를 맞췄다.

## 실데이터 출처

Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0). 실데이터 파일 자체는 이 폴더에 없다.
