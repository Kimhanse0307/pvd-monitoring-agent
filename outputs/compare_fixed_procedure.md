# 고정 절차 비교(평가 보강)

> 평가 보강용 비교(제출 본체 기능 아님). 가상 샘플 데이터 기준이며 실데이터 결과가 아니다. 채점표 5항목은 고정 절차에 매기지 않는다.

- 생성 시각: 2026-12-11T12:25:24+09:00
- 절차·지표·제외 기준: README '평가 보강: 고정 절차 비교(사전 고정, 2026-12-11)' 절

## 입력 동일성

- 매니페스트: runs/eval_20261209-144628_manifest.json
- 시나리오별 웨이퍼(매니페스트 / score_eval.SCENARIO_WAFERS): A S0116 / S0116, B S0025 / S0025, C S0119 / S0119
- 비교한 실행: eval_A1, eval_A2, eval_A3, eval_B1, eval_B2, eval_B3, eval_C1, eval_C2, eval_C3
- 가상 샘플 CSV samples/sample_wafers_SYNTHETIC.csv sha256(줄바꿈 CRLF→LF 정규화 후): da43ae6736112dc0415950c2b99d3b9f2924c00694970f52e91af9c4c83b0525
- 기준 파일 outputs/criteria.json sha256(줄바꿈 CRLF→LF 정규화 후): 97aa0b0fdcb1c197db3ad6ecd08ad46fdc8e74981a5dc6d1e95e2171f31cf429
- 동결 해시 확인(agent/FROZEN.json): 동결 해시 일치: 10개 파일
- 사전 고정 커밋: adf5d54a1fc36ce5e81563b050326e2454404bd6 "docs: 고정 절차 비교의 절차·지표·제외 기준 사전 고정"

## 고정 절차

- 1. get_judgement --wafer <웨이퍼>
- 2. get_position_pattern --wafer <웨이퍼>
- 3. get_neighbor_trend --wafer <웨이퍼> --n 5
- 4. get_equipment_profile --equipment <1단계 장비>
- 5. search_process_docs --query "균일도 이탈 원인 확인 항목" --k 3
- --reason "고정 절차 N단계", 시나리오마다 1회, 오류 시 재시도 없음

## 표 읽는 법

- ①: get_neighbor_trend 결과 n_previous_found. 괄호는 그 호출의 n
- ②: 같은 결과의 repeat_positions, consecutive_rise_count, get_judgement 결과 equipment_warning
- ③: 연속 상승 2장 이상일 때 그 구간의 첫 장. 그 장이 조회 범위의 첫 장이면 "범위 밖에서 시작했을 수 있음"
- ④: search_process_docs 결과 문서 번호(여러 번 검색했으면 합집합)와 score_eval.ALLOWED_CITATIONS 의 겹침(겹친 수/허용 수)
- 에이전트가 get_neighbor_trend 를 여러 번 불렀으면 n_previous_found 가 가장 큰 호출을 썼다

## 시나리오 A (S0116)

| 구분 | ① 조회한 직전 웨이퍼 수 | ② 반복 이탈 위치(두께 / 면저항) | ② 연속 상승 장수(두께 / 면저항) | ② 장비 경고 | ③ 연속 상승 시작 웨이퍼(두께 / 면저항) | ④ 검색된 문서 | ④ 허용 문서와 겹침 |
|---|---|---|---|---|---|---|---|
| 고정 절차 | 5 (n=5) | 없음 / 위치 9(3장) | 1 / 2 | False | 2장 미만 / S0113 | DOC-01, DOC-03, DOC-05 | 1/3 (DOC-05) |
| eval_A1 | 5 (n=5) | 없음 / 위치 9(3장) | 1 / 2 | False | 2장 미만 / S0113 | DOC-01, DOC-02, DOC-04, DOC-05 | 3/3 (DOC-02, DOC-04, DOC-05) |
| eval_A2 | 5 (n=5) | 없음 / 위치 9(3장) | 1 / 2 | False | 2장 미만 / S0113 | DOC-01, DOC-02, DOC-04, DOC-05 | 3/3 (DOC-02, DOC-04, DOC-05) |
| eval_A3 | 5 (n=5) | 없음 / 위치 9(3장) | 1 / 2 | False | 2장 미만 / S0113 | DOC-01, DOC-02, DOC-04, DOC-05 | 3/3 (DOC-02, DOC-04, DOC-05) |

- 고정 절차 도구 오류: 없음
- 고정 절차 도구 호출 5회
- eval_A1: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- eval_A2: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- eval_A3: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- 고정 절차 조회 범위(시간순, 마지막이 대상): S0040, S0074, S0099, S0103, S0113, S0116

## 시나리오 B (S0025)

| 구분 | ① 조회한 직전 웨이퍼 수 | ② 반복 이탈 위치(두께 / 면저항) | ② 연속 상승 장수(두께 / 면저항) | ② 장비 경고 | ③ 연속 상승 시작 웨이퍼(두께 / 면저항) | ④ 검색된 문서 | ④ 허용 문서와 겹침 |
|---|---|---|---|---|---|---|---|
| 고정 절차 | 5 (n=5) | 없음 / 없음 | 2 / 4 | True | S0023 / S0017 | DOC-01, DOC-03, DOC-05 | 3/3 (DOC-01, DOC-03, DOC-05) |
| eval_B1 | 5 (n=5) | 없음 / 없음 | 2 / 4 | True | S0023 / S0017 | DOC-01, DOC-02, DOC-03, DOC-05 | 3/3 (DOC-01, DOC-03, DOC-05) |
| eval_B2 | 5 (n=5) | 없음 / 없음 | 2 / 4 | True | S0023 / S0017 | DOC-01, DOC-02, DOC-03, DOC-05 | 3/3 (DOC-01, DOC-03, DOC-05) |
| eval_B3 | 5 (n=5) | 없음 / 없음 | 2 / 4 | True | S0023 / S0017 | DOC-01, DOC-02, DOC-03, DOC-05 | 3/3 (DOC-01, DOC-03, DOC-05) |

- 고정 절차 도구 오류: 없음
- 고정 절차 도구 호출 5회
- eval_B1: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- eval_B2: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- eval_B3: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 3번), 검색 2회
- 고정 절차 조회 범위(시간순, 마지막이 대상): S0012, S0015, S0017, S0020, S0023, S0025

## 시나리오 C (S0119)

| 구분 | ① 조회한 직전 웨이퍼 수 | ② 반복 이탈 위치(두께 / 면저항) | ② 연속 상승 장수(두께 / 면저항) | ② 장비 경고 | ③ 연속 상승 시작 웨이퍼(두께 / 면저항) | ④ 검색된 문서 | ④ 허용 문서와 겹침 |
|---|---|---|---|---|---|---|---|
| 고정 절차 | 5 (n=5) | 없음 / 없음 | 6 / 2 | False | S0101(범위 밖에서 시작했을 수 있음) / S0117 | DOC-01, DOC-03, DOC-05 | 2/2 (DOC-01, DOC-03) |
| eval_C1 | 11 (n=12) | 없음 / 없음 | 8 / 2 | False | S0084 / S0117 | DOC-01, DOC-02, DOC-03, DOC-04, DOC-05 | 2/2 (DOC-01, DOC-03) |
| eval_C2 | 11 (n=12) | 없음 / 없음 | 8 / 2 | False | S0084 / S0117 | DOC-01, DOC-03, DOC-04, DOC-05 | 2/2 (DOC-01, DOC-03) |
| eval_C3 | 5 (n=5) | 없음 / 없음 | 6 / 2 | False | S0101(범위 밖에서 시작했을 수 있음) / S0117 | DOC-01, DOC-03, DOC-04, DOC-05 | 2/2 (DOC-01, DOC-03) |

- 고정 절차 도구 오류: 없음
- 고정 절차 도구 호출 5회
- eval_C1: 도구 호출 7회, get_neighbor_trend 2회(표에 쓴 호출: 전체 호출 순서 7번), 검색 2회
- eval_C2: 도구 호출 7회, get_neighbor_trend 2회(표에 쓴 호출: 전체 호출 순서 7번), 검색 2회
- eval_C3: 도구 호출 6회, get_neighbor_trend 1회(표에 쓴 호출: 전체 호출 순서 2번), 검색 2회
- 고정 절차 조회 범위(시간순, 마지막이 대상): S0101, S0106, S0108, S0115, S0117, S0119
