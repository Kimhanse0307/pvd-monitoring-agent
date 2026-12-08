# 가상 샘플 데이터 (SYNTHETIC)

**실데이터 분포를 반영한 가상 데이터**다. 실제 공정에서 측정한 웨이퍼가 아니다. 데모 입력 전용이며, 이 데이터로 얻은 결과를 실데이터 결과처럼 표현하지 않는다.

**결측 케이스는 실데이터에 없는 설계 시나리오(실데이터 17점 결측률 0)**다.

## 파일

- `sample_wafers_SYNTHETIC.csv`: 에이전트 입력. wafer_id, equipment, runstart, RAW_VALUE_t_1~17, RAW_VALUE_r_1~17, is_synthetic(True). 표준 CSV(쉼표 구분, UTF-8, 제목 줄 없음). `pvd_core.load_sample`로 읽는다.
- `sample_truth_SYNTHETIC.csv`: 채점 전용 정답. 에이전트에 주지 않는다. case_type, affected_metric, target_B_thickness, target_B_resistance, spike_position(1부터), missing_positions(1부터, `|` 구분).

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
  - normal / 적용 지표 none: 173장
  - anomaly_edge / 적용 지표 thickness: 4장
  - anomaly_edge / 적용 지표 both: 6장
  - borderline / 적용 지표 thickness: 3장
  - borderline / 적용 지표 resistance: 3장
  - measurement_suspect / 적용 지표 thickness: 2장
  - measurement_suspect / 적용 지표 resistance: 2장
  - missing_ok / 적용 지표 both: 4장 (결측 2점)
  - missing_fail / 적용 지표 both: 2장 (결측 3점)
  - missing_fail / 적용 지표 both: 1장 (결측 4점)
- 두께·면저항 각각 위치별 표준화 값 z(17개)를 만든 뒤 원래 값 = 위치 평균 + 위치 표준편차 × z
- 표준정규 17개를 평균 0으로 맞추고 표준편차(ddof=1)가 목표 B가 되도록 배율 조정, 웨이퍼 공통 성분 c ~ N(0, 0.5²)를 17점에 똑같이 더함(B 불변)
- normal: 목표 B ~ 로그정규(log_mean, log_std) 중 hold_band.lower 미만, 최대 |z| < 4
- anomaly_edge: normal 위에 위치 13~17의 z에 같은 부호 이동량을 0.05씩 키워 B ≥ hold_band.upper × 1.2, 최대 |z| 점을 빼도 B > upper. equipment_15에 4장, equipment_12·14에 1장씩, 나머지 4장은 경고 대상이 아닌 장비
- borderline: 목표 B ~ 균등(lower, upper), 최대 |z| < 4
- measurement_suspect: normal 위에 무작위 한 점의 z를 ±6로, 그 점을 뺀 16점 B < lower
- missing_ok / missing_fail: normal 위에 무작위 위치를 두 지표 모두 결측(NaN)
- 영향받지 않는 지표는 normal
- 생성 후 `pvd_core.uniformity_rel_fixed`(지표 B)와 `pvd_core.judge_wafer`로 재계산해 조건을 확인하고, 불충족 웨이퍼만 다시 생성(최대 100회)
- 행 순서를 섞은 뒤 runstart를 2026-12-01 00:00:00부터 30분 간격으로 부여, wafer_id는 S0001~S0200
- target_B: normal·borderline은 추출한 목표값, anomaly_edge는 이동 후 B, measurement_suspect·missing은 스파이크·결측 적용 전 목표값

## 실데이터 출처

Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 ; Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0). 실데이터 파일 자체는 이 폴더에 없다.
