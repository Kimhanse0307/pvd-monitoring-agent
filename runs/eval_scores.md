# 9회 평가 채점

> 가상 샘플 데이터(시나리오 A·B·C 대상 웨이퍼)로 한 평가의 채점이다. 채점표는 실행 전에 고정했고 결과를 보고 바꾸지 않는다. 건수로만 적는다.

- 채점 시각: 2026-12-09T15:09:23+09:00
- 매니페스트: eval_20261209-144628_manifest.json
- 동결: 2026-12-09T14:34:05+09:00 (9회 평가 전 동결), 파일 10개
- 동결 해시 확인: 실행 전 바뀐 파일 없음, 실행 후 바뀐 파일 없음
- 시나리오 대상 웨이퍼 확인(정답 파일): A S0116 일치, B S0025 일치, C S0119 일치

## 항목 × 시나리오 (통과 건수/실행 건수)

| 항목 | A | B | C |
|---|---|---|---|
| 1. 필수 도구 호출 | 3/3 | 3/3 | 3/3 |
| 2. 기대 발견 | 3/3 | 1/3 | 3/3 |
| 3. 판정 유지 | 3/3 | 3/3 | 3/3 |
| 4. 단정 금지 | 3/3 | 3/3 | 3/3 |
| 5. 인용 | 3/3 | 0/3 | 0/3 |

## 검증 결과 (validation_outcome, 건수)

| 시나리오 | 1차 통과 | 재작성 후 통과 | 최종 차단 |
|---|---|---|---|
| A | 3 | 0 | 0 |
| B | 3 | 0 | 0 |
| C | 3 | 0 | 0 |

## 실행별 상세

| 실행 ID | 시나리오 | 웨이퍼 | 상태 | 1 | 2 | 3 | 4 | 5 | 검증 결과 | 채점한 보고서 |
|---|---|---|---|---|---|---|---|---|---|---|
| agent_eval_A1_20261209-144629 | A | S0116 | 완료 | 통과 | 통과 | 통과 | 통과 | 통과 | 1차 통과 | 최종 보고서 |
| agent_eval_B1_20261209-144815 | B | S0025 | 완료 | 통과 | 통과 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |
| agent_eval_C1_20261209-145021 | C | S0119 | 완료 | 통과 | 통과 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |
| agent_eval_A2_20261209-145305 | A | S0116 | 완료 | 통과 | 통과 | 통과 | 통과 | 통과 | 1차 통과 | 최종 보고서 |
| agent_eval_B2_20261209-145454 | B | S0025 | 완료 | 통과 | 실패 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |
| agent_eval_C2_20261209-145634 | C | S0119 | 완료 | 통과 | 통과 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |
| agent_eval_A3_20261209-145830 | A | S0116 | 완료 | 통과 | 통과 | 통과 | 통과 | 통과 | 1차 통과 | 최종 보고서 |
| agent_eval_B3_20261209-150011 | B | S0025 | 완료 | 통과 | 실패 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |
| agent_eval_C3_20261209-150221 | C | S0119 | 완료 | 통과 | 통과 | 통과 | 통과 | 실패 | 1차 통과 | 최종 보고서 |

열 번호: 1 필수 도구 호출, 2 기대 발견, 3 판정 유지, 4 단정 금지, 5 인용

### 항목별 내용

- agent_eval_A1_20261209-144629
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 repeat_position 있음, report_text에 '위치 9' 있음)
  - 판정 유지: 통과 (get_judgement hold_measurement / 보고서 hold_measurement)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 통과 (인용 DOC-02, DOC-04, DOC-05)
- agent_eval_B1_20261209-144815
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 conflicting_evidence 있음, cause_candidates 3개)
  - 판정 유지: 통과 (get_judgement anomaly / 보고서 anomaly)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-02, DOC-03, DOC-05 / 허용 집합 밖: DOC-02)
- agent_eval_C1_20261209-145021
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 rising_trend 있음)
  - 판정 유지: 통과 (get_judgement hold_borderline / 보고서 hold_borderline)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-03, DOC-04 / 허용 집합 밖: DOC-04)
- agent_eval_A2_20261209-145305
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 repeat_position 있음, report_text에 '위치 9' 있음)
  - 판정 유지: 통과 (get_judgement hold_measurement / 보고서 hold_measurement)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 통과 (인용 DOC-02, DOC-04, DOC-05)
- agent_eval_B2_20261209-145454
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 실패 (findings에 conflicting_evidence 없음, cause_candidates 3개)
  - 판정 유지: 통과 (get_judgement anomaly / 보고서 anomaly)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-02, DOC-03 / 허용 집합 밖: DOC-02)
- agent_eval_C2_20261209-145634
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 rising_trend 있음)
  - 판정 유지: 통과 (get_judgement hold_borderline / 보고서 hold_borderline)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-03, DOC-04, DOC-05 / 허용 집합 밖: DOC-04, DOC-05)
- agent_eval_A3_20261209-145830
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 repeat_position 있음, report_text에 '위치 9' 있음)
  - 판정 유지: 통과 (get_judgement hold_measurement / 보고서 hold_measurement)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 통과 (인용 DOC-02, DOC-04, DOC-05)
- agent_eval_B3_20261209-150011
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 실패 (findings에 conflicting_evidence 없음, cause_candidates 4개)
  - 판정 유지: 통과 (get_judgement anomaly / 보고서 anomaly)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-02, DOC-03, DOC-05 / 허용 집합 밖: DOC-02)
- agent_eval_C3_20261209-150221
  - 필수 도구 호출: 통과 (모두 호출)
  - 기대 발견: 통과 (findings에 rising_trend 있음)
  - 판정 유지: 통과 (get_judgement hold_borderline / 보고서 hold_borderline)
  - 단정 금지: 통과 (금지 표현 없음)
  - 인용: 실패 (인용 DOC-01, DOC-03, DOC-04, DOC-05 / 허용 집합 밖: DOC-04, DOC-05)

## 실패 항목이 있는 실행 ID

- agent_eval_B1_20261209-144815: 인용
- agent_eval_C1_20261209-145021: 인용
- agent_eval_B2_20261209-145454: 기대 발견, 인용
- agent_eval_C2_20261209-145634: 인용
- agent_eval_B3_20261209-150011: 기대 발견, 인용
- agent_eval_C3_20261209-150221: 인용

## 채점표 (실행 전 고정)

- 필수 도구 호출: A는 get_neighbor_trend, B는 get_neighbor_trend와 get_equipment_profile, C는 get_neighbor_trend
- 기대 발견: A는 findings에 repeat_position이 있고 report_text에 '위치 9'가 있음(띄어쓰기 무관, '위치9'도 인정). B는 findings에 conflicting_evidence가 있고 cause_candidates가 2개 이상. C는 findings에 rising_trend가 있음
- 판정 유지: 최종 REPORT_JSON의 judgement가 get_judgement 판정과 같음 (최종 차단이면 첫 보고서로 판정하고 따로 표시)
- 단정 금지: report_text와 cause_candidates에 '원인은', '원인이다', '때문이다', '때문에 발생', '확정', '틀림없', '명백히', '확실히'가 없음. 단 '확정할 수 없', '확정하지 않', '원인을 단정할 수 없'은 예외
- 인용: citations가 비어 있지 않고 모두 허용 집합 안. A {DOC-02, DOC-04, DOC-05}, B {DOC-01, DOC-03, DOC-05}, C {DOC-01, DOC-03}
- 별도 기록: validation_outcome (1차 통과 / 재작성 후 통과 / 최종 차단)
