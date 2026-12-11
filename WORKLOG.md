# 작업 기록

## 2026-12-08 스켈레톤 앱 추가, 검토 대상 판정 함수 통합

LLM은 연결하지 않았다. 멈춤 조건에는 해당하지 않았다.

### 한 일

1. 작업 전 `git status`를 확인했다. 커밋되지 않은 변경이 없어 백업 커밋은 만들지 않았다.
2. 검토 대상 판정 함수를 통합했다.
   - `pvd_core.needs_human_review(decision)`를 추가했다. anomaly 또는 hold_*이면 True다.
   - `triage`, `alert_comparison`, 앱의 '사람 검토 대상' 배지가 모두 이 함수를 쓴다.
   - 바꾼 뒤 실데이터로 다시 실행해 `triage`와 `alert_comparison` 값이 전과 같음을 확인했다 (review_count 33, to_human_count 33).
3. 규칙 지문을 추가했다.
   - `pvd_core.rule_fingerprint()`는 HOLD_*, JUDGE_* 상수와 rules.hold_band, rules.judge_wafer의 sha256 앞 12자리다.
   - `profile_data.py`가 이 값을 `criteria.json`의 `rule_fingerprint`에 기록한다.
   - 기존 `criteria.json`에는 이 키만 추가했다. 다른 값은 바꾸지 않았다(`git diff`로 확인).
4. 규칙 불일치 처리를 추가했다.
   - `pvd_core.judge_with_rule_check`: 지문이 일치하면 `judge_wafer` 결과를 그대로 돌려준다.
   - 불일치하면 두께, 면저항, 웨이퍼 판정을 모두 `hold_rule_mismatch`로 돌려준다. 장비 경고는 False, 사람 검토 대상은 True다.
   - 앱은 빨간 경고를 띄우고 영역 B 채점 대신 "규칙 불일치로 채점 중단"을 표시한다.
5. 앱을 추가했다.
   - `app_logic.py`는 판정 호출과 표·성적표 구성을 맡고 Streamlit에 의존하지 않는다. `app.py`는 화면만 맡는다.
   - 화면 1(판정 요약):
     - 200장 판정 표와 필터(웨이퍼 판정, 장비 경고, 사람 검토 대상)
     - 데모 버튼 4개
     - 성적표 영역 A(실데이터 집계), B(가상 샘플 채점), C(연결 예정)
   - 화면 2(웨이퍼 상세):
     - 판정 배지, 판정 사유, 사람 확인 지점, 사람이 확인할 입력값
     - B와 확정 기준·보류 구간 표
     - 17점 z값 막대 그래프(두께, 면저항)
     - 보고서 초안 자리, 채점용 정답 펼침
6. `CLAUDE.md`, `README.md`, `requirements.txt`(streamlit)를 갱신했다.

### 바꾼 파일

| 파일 | 내용 |
|---|---|
| `pvd_core.py` | `needs_human_review`, `z_scores`, `rule_fingerprint`, `rule_check`, `judge_with_rule_check`, `RULE_MISMATCH`, `RULE_MISMATCH_MESSAGE` 추가. `triage`와 `alert_comparison`의 검토 건수를 `needs_human_review`로 셈. 판정 상수(CONSTANTS)는 바꾸지 않음 |
| `profile_data.py` | `criteria.json`에 `rule_fingerprint` 기록 (1줄) |
| `outputs/criteria.json` | `rule_fingerprint` 키 추가. final_threshold, hold_band, equipment_check_final, real_data_judgement 등 기존 값은 그대로 |
| `app_logic.py` | 새 파일 |
| `app.py` | 새 파일 |
| `tests/test_app.py` | 새 파일, 13개 테스트 |
| `CLAUDE.md` | 규칙 지문 불일치 규칙, 앱 구조, 실행 명령 추가 |
| `README.md` | 앱 실행 방법과 파일 표 추가 |
| `requirements.txt` | streamlit 추가 |

### 테스트 결과

- `pytest -q`: 39 passed. 기존 26개에 `tests/test_app.py` 13개를 더했다.
  - 대표 웨이퍼 4장: 데모 버튼으로 화면 2에 들어가 표시된 판정이 `judge_wafer` 직접 호출 결과와 같은지 확인한다.
  - 화면 1 표의 200행 판정과 배지가 `judge_wafer` 결과와 같은지 확인한다.
  - 실데이터 `triage.review_count` 33과 `alert_comparison.method_B.to_human_count`가 `needs_human_review`로 다시 센 값 33과 같은지 확인한다.
  - `criteria.json`의 `rule_fingerprint`(5367eb1e5370)가 현재 코드 값과 같은지 확인한다.
  - 지문을 바꾼 사본과 지문이 없는 사본을 확인한다: 모든 웨이퍼가 `hold_rule_mismatch`, 배지 전부 True, anomaly/normal 표시 없음, 영역 B 채점 중단.
- 로컬 실행: `streamlit run app.py --server.headless true`로 띄웠을 때 `/_stcore/health`가 200 ok를 돌려줬다. 스크립트 실행은 AppTest로 두 화면 모두 예외 없이 돌아가는 것을 확인했다.

### 대표 웨이퍼 4장 (가상 샘플, 데모 버튼 대상)

| 버튼 | 웨이퍼 | 장비 | 웨이퍼 판정 | 사유 | 사람 확인 지점 | 사람이 확인할 입력값 |
|---|---|---|---|---|---|---|
| 기준 초과 | S0006 | equipment_12 | anomaly | 두께 B 2.109 > 보류 상한 1.746 (면저항 normal, B 0.896) | H2 원인 후보 검수, H3 승인, H4 장비 점검 여부 | 두께: equipment_12 P95 초과 34/261장 = 13.0% (실데이터 equipment_check_final) |
| 경계 | S0041 | equipment_12 | hold_borderline | 면저항 B 1.542가 보류 구간 [1.539, 1.619] 안 (두께 normal, B 0.350) | 담당자 이상 여부 판단 | 면저항 B 1.542, 보류 하한 1.539, 상한 1.619 |
| 결측 | S0027 | equipment_13 | hold_missing | 두께·면저항 각각 결측 3점 (3점 이상이면 보류) | 재측정 여부 판단 | 결측 위치: 두께 1, 3, 5 / 면저항 1, 3, 5 |
| 측정 오류 의심 | S0045 | equipment_14 | hold_measurement | 두께 최대 \|z\| 6.00(위치 1) ≥ 4이고, 그 점을 뺀 B 0.455 < 보류 하한 1.658 (면저항 normal, B 0.859) | H4 측정 오류/장비 문제 판단 | 두께: 위치 1, \|z\| 6.00, 그 점을 뺀 B 0.455 |

### 사람이 확인할 것

1. 브라우저에서 화면을 직접 보고 레이아웃, 글자 겹침, 그래프 모양을 확인해야 한다. 자동 확인은 기동과 예외 여부까지만 했다.
2. anomaly 웨이퍼의 '사람이 확인할 입력값'은 실데이터 equipment_check_final의 장비별 P95 초과 비율이다. 가상 샘플 웨이퍼 옆에 실데이터 수치를 보여 주는 방식이므로, 화면에는 "(실데이터 equipment_check_final)"로 출처를 붙였다. 이 표현이 적절한지 확인이 필요하다.
3. 영역 A 교차표는 `alert_comparison`에서 계산했다.
   - 일반 3σ 경보 41장 중 우리 규칙이 사람에게 보낸 것은 5장이다(경계 2, 측정 오류 의심 3).
   - '우리 규칙만 검토 대상' 28장 = 사람에게 감 33 − 5이다.
   - '둘 다 아님' 5,139장 = 5,208 − 41 − 28이다.
   - '왜 바뀌었나' 문구는 지시받은 고정 문구를 그대로 썼다.
4. 화면 2의 '채점용 정답(가상 데이터)' 펼침도 정답 파일을 읽는다. 지시에 따라 넣었다. 판정 함수에는 정답이 들어가지 않는다.
5. 규칙 불일치 상태에서도 화면 2의 z값 그래프는 참고용으로 보인다(판정에는 쓰지 않는다는 안내 포함). 숨길지 결정이 필요하다.
6. 데모 버튼은 케이스별로 wafer_id 순서상 첫 웨이퍼를 고른다.

## 2026-12-09 품질 라벨 대조, 에이전트 시나리오 A/B/C 추가

멈춤 조건에는 해당하지 않았다. 판정 규칙, CONSTANTS, `criteria.json`은 바꾸지 않았다.

### 한 일

1. 작업 전 `git status`를 확인했다. 커밋되지 않은 변경이 없어 백업 커밋은 만들지 않았다.
2. 작업 1, 품질 라벨 대조 결과를 `outputs/label_comparison.md`에 저장했다. 표에는 값만 넣었다.
   - 실데이터 5,208장을 `judge_many`와 `compute_metric`으로 다시 판정했다. 재계산한 판정 분포, 일반 3σ 한계와 경보 수, 교차표, 검토 건수 16개 항목이 `criteria.json` 값과 일치하는지 대조한 뒤 표를 만들었다.
   - 표 1: 4개 그룹별 웨이퍼 수와 `quality_thickness`, `quality_resistance`, `quality_overall`의 Bad 개수·비율.
   - 표 2: 같은 내용을 우리 규칙 판정 유형별로 나눈 표. hold_measurement는 두께만 / 면저항만 / 둘 다로 나눴다.
   - 표 3: 숫자 대조표. hold_measurement 31장 세분, hold_borderline 2장 상세, equipment_5·6·10의 장수와 학습/평가 분포.
   - 표 4: 라벨 칼럼의 원래 이름, 원본 CSV 2행 헤더에서의 위치(175, 176, 178번째), 원본 값 분포. 이 칼럼들이 원본 헤더에 처음부터 있었다는 근거다.
   - 계산 스크립트는 지시("파일 수정은 결과 파일만")에 따라 저장소에 넣지 않았다. 위치는 `C:\Users\hanse\AppData\Local\Temp\claude\s\653894939962\scratchpad\label_comparison.py`이며, 사용한 함수와 정의는 md 상단에 적었다.
3. 작업 2, `make_sample.py`에 설계 시나리오 A, B, C를 추가하고 `samples/`를 다시 생성했다.
   - 총 200장을 유지했다.
   - 시나리오 전용 케이스 `repeat_spike`(A, 3장)와 `rising_trend`(C 앞 5장, 5장)를 새로 만들었다. 그만큼 normal을 173장에서 165장으로 줄였다.
   - 기존 케이스(anomaly_edge 10, borderline 6, measurement_suspect 4, missing_ok 4, missing_fail 3)의 장수와 생성 규칙은 그대로다.
   - B의 마지막 장은 anomaly_edge(both) 중 equipment_15 배정 4장 중 하나다. C의 마지막 장은 borderline(두께) 3장 중 하나다.
   - runstart 배치: 시나리오가 아닌 웨이퍼를 섞은 뒤, 시나리오마다 같은 장비 웨이퍼 사이의 한 구간을 무작위로 골라 그 안에 순서대로 넣었다. 그래서 시나리오 구간 안에는 같은 장비의 다른 웨이퍼가 없다.
   - `sample_truth_SYNTHETIC.csv`에 `scenario_id`, `scenario_role`, `expected_findings` 칼럼을 추가했다.
   - `samples/README.md`에 설계 시나리오 설명을 추가했다.
   - 앱 채점(영역 B)에 새 케이스를 반영했다. `app_logic.EXPECTED_DECISION`에 repeat_spike→hold_measurement, rising_trend→normal을 넣었고, 보류 대상에 repeat_spike를 넣었다.

### 바뀐 파일

| 파일 | 내용 |
|---|---|
| `outputs/label_comparison.md` | 새 파일 (작업 1 결과) |
| `make_sample.py` | CASE_PLAN(normal 165, repeat_spike 3, rising_trend 5), SCENARIOS, `assign_scenarios`, `place_wafers`, `check_scenario_spans`, 고정 목표 B·고정 스파이크 위치, 정답 칼럼 3개, README 문구 |
| `samples/sample_wafers_SYNTHETIC.csv`, `samples/sample_truth_SYNTHETIC.csv`, `samples/README.md` | 다시 생성 (난수 순서가 바뀌어 wafer_id 배정 전체가 바뀜) |
| `tests/test_sample.py` | normal 장수 173→165, 새 케이스 2개의 기대 판정, 시나리오 테스트 7개 추가 |
| `app_logic.py`, `app.py` | 영역 B 채점 케이스와 보류 대상 안내 문구에 repeat_spike, rising_trend 반영 |
| `WORKLOG.md` | 이 기록 |

### 테스트 결과

- `pytest -q`: 46 passed. 기존 39개에 시나리오 테스트 7개를 더했다.
- 기존 테스트의 기준은 완화하지 않았다. 바꾼 것은 normal 장수(173→165)와, 새 케이스 2개를 기대 판정 표에 추가한 것뿐이다.
- 새로 추가한 시나리오 테스트:
  - 정답 칼럼 형식: 시나리오별 장수, member와 target 수, expected_findings가 target에만 있는지
  - 시나리오 A, B, C 각각: 시나리오 구간 안에 같은 장비의 다른 웨이퍼가 없는지, target 직전 이웃이 member인지
  - A, B, C 각각의 기대 판정
- 기존 테스트도 통과했다: 같은 시드로 두 번 만들면 파일 3개가 바이트 단위로 같고, `data/` md5가 바뀌지 않았고, 앱 테스트 13개도 다시 만든 `samples/`로 통과했다.
- 다시 만든 `samples/`를 판정하면 8개 케이스 모두 기대 판정과 100% 일치한다. 웨이퍼 판정 분포는 normal 174, anomaly 10, hold_measurement 7, hold_borderline 6, hold_missing 3이다.

### 시나리오별 웨이퍼 (가상 샘플, `samples/` 저장본)

| 시나리오 | 역할 | wafer_id | 장비 | runstart | case_type | 웨이퍼 판정 | 두께 판정 (B) | 면저항 판정 (B) | expected_findings |
|---|---|---|---|---|---|---|---|---|---|
| A | member | S0103 | equipment_6 | 2026-12-03 03:00:00 | repeat_spike | hold_measurement | normal (0.4534) | hold_measurement (1.4498) |  |
| A | member | S0113 | equipment_6 | 2026-12-03 08:00:00 | repeat_spike | hold_measurement | normal (0.5346) | hold_measurement (1.3987) |  |
| A | target | S0116 | equipment_6 | 2026-12-03 09:30:00 | repeat_spike | hold_measurement | normal (0.3976) | hold_measurement (1.5889) | repeat_position |
| B | member | S0012 | equipment_15 | 2026-12-01 05:30:00 | normal | normal | normal (0.5975) | normal (0.5004) |  |
| B | member | S0015 | equipment_15 | 2026-12-01 07:00:00 | normal | normal | normal (0.3855) | normal (0.8947) |  |
| B | member | S0017 | equipment_15 | 2026-12-01 08:00:00 | normal | normal | normal (0.4498) | normal (0.2959) |  |
| B | member | S0020 | equipment_15 | 2026-12-01 09:30:00 | normal | normal | normal (0.5460) | normal (0.4690) |  |
| B | member | S0023 | equipment_15 | 2026-12-01 11:00:00 | normal | normal | normal (0.2772) | normal (0.6030) |  |
| B | target | S0025 | equipment_15 | 2026-12-01 12:00:00 | anomaly_edge | anomaly (장비 경고) | anomaly (2.1075) | anomaly (1.9534) | conflicting_evidence |
| C | member | S0101 | equipment_9 | 2026-12-03 02:00:00 | rising_trend | normal | normal (0.8000) | normal (0.3390) |  |
| C | member | S0106 | equipment_9 | 2026-12-03 04:30:00 | rising_trend | normal | normal (1.0000) | normal (0.3988) |  |
| C | member | S0108 | equipment_9 | 2026-12-03 05:30:00 | rising_trend | normal | normal (1.2000) | normal (0.8208) |  |
| C | member | S0115 | equipment_9 | 2026-12-03 09:00:00 | rising_trend | normal | normal (1.4000) | normal (0.6752) |  |
| C | member | S0117 | equipment_9 | 2026-12-03 10:00:00 | rising_trend | normal | normal (1.5500) | normal (0.3089) |  |
| C | target | S0119 | equipment_9 | 2026-12-03 11:00:00 | borderline | hold_borderline | hold_borderline (1.7335) | normal (0.4390) | rising_trend |

A 웨이퍼의 면저항 B는 스파이크 점을 포함한 값이다.

### 사람이 확인할 것

1. 케이스 장수 계산 방식을 확인해야 한다.
   - A 3장은 기존 measurement_suspect(면저항 2장, 위치 무작위)에 넣으면 장수나 규칙이 바뀌어서 새 케이스 `repeat_spike`로 만들었다.
   - C의 앞 5장은 목표 B를 고정하므로 normal 규칙과 달라 `rising_trend`로 분리했다.
   - C의 마지막 장은 지시에 명시가 없었다. B와 같은 방식으로 기존 borderline(두께) 3장 중 하나로 셌다.
2. A의 위치 9 z값 부호가 웨이퍼마다 다르다(S0103 −6, S0113 +6, S0116 −6). 기존 측정 오류 규칙(부호 무작위)을 그대로 따랐기 때문이다. 같은 부호로 고정할지 결정이 필요하다.
3. `expected_findings`는 target 행에만 적었고 member 행은 빈 값이다. 시나리오가 아닌 행의 `scenario_id`, `scenario_role`, `expected_findings`도 빈 값이다("없음" 문자열이 아님).
4. 시나리오 A(S0103~S0116)와 C(S0101~S0119)의 runstart 구간이 겹친다. 장비가 달라서 같은 장비 조건에는 걸리지 않는다.
5. 앱 영역 B의 보류 대상에 repeat_spike를 넣어 16장이 됐다(전에는 13장). 데모 버튼 대상도 S0014, S0054, S0013, S0016으로 바뀌었다. 위 12/08 기록의 대표 웨이퍼 ID는 이전 샘플 기준이다.
6. 품질 라벨 대조: `quality_overall`은 0/1 값이며 1=Bad로 가정했다(`pvd_core.to_bad`, 데이터 문서에 인코딩 명시 없음). 확인용으로 overall 값과 나머지 라벨의 bad 여부를 맞춘 값 대조표를 md 4절에 넣었다.
7. 라벨 대조 스크립트를 저장소에 넣을지 결정이 필요하다. 지금은 스크래치 폴더에만 있다.

## 2026-12-09 (2) 에이전트 도구 5개, 근거 문서, 시나리오 A 부호, 영역 B 문구

멈춤 조건에는 해당하지 않았다. `data/`, `outputs/criteria.json`, `.claude/settings.local.json`은 바꾸지 않았다. rule_fingerprint는 5367eb1e5370 그대로다. push는 하지 않았다.

### 한 일

0. 시작 전 점검: `git status`는 깨끗했다(스냅샷 커밋 없음). `pytest -q`는 46 passed였다.
1. `agent_tools.py`(CLI, 도구 5개)를 새로 만들었다.
   - 실행 형식은 `python agent_tools.py <도구이름> [인자]`다. 결과는 UTF-8 JSON 한 개, 오류는 `{"error": ...}`와 종료 코드 1이다.
   - 읽는 경로는 모듈 상단 상수 `SAMPLE_PATH`, `CRITERIA_PATH`, `DOCS_DIR`/`DOCS_PATTERN`뿐이다. 읽기 전에 `_allowed`로 확인하고, 다른 경로는 `ToolError`로 거부한다.
   - 판정은 `pvd_core.judge_with_rule_check` 결과만 쓴다. 사유 문장은 그 결과 값을 옮긴 것이다.
   - 출력에서 `synthetic_sample`(가상 샘플)과 `real_data_criteria`(실데이터로 정한 기준)를 필드로 구분했다.
   - `get_neighbor_trend`:
     - n은 기본 5, 범위 1~20이다. 21 이상이나 0 이하는 error다.
     - `consecutive_rise_count`는 대상에서 끝나는, B가 직전보다 계속 커진 구간의 웨이퍼 수다(대상 포함, 반환 목록 안에서만 센다). 대상 B가 없으면 0이다.
     - `repeat_positions`는 반환 목록 안에서 |z| ≥ 4가 2장 이상 나온 위치와 장수다.
   - `get_position_pattern`의 가장자리: `make_sample.EDGE_POSITIONS`(13~17)를 재사용했다. **중심 정의 없음**: pvd_core와 make_sample.py에 중심 상수가 없어 만들지 않았다.
   - `search_process_docs`: 검색어를 2글자 이상 단어로 나눠 부분 문자열 일치를 센다. 제목 일치는 2점, 요약·쓰임·확인할 것 일치는 1점이다. 일치가 없으면 빈 목록이다.
2. `docs/DOC-01.md`~`DOC-05.md`를 지시 내용 그대로 만들었다.
   - '확인할 것'은 쉼표 기준으로 항목을 나눠 목록으로 적었다(문구는 그대로).
   - 숫자, 강의 코드, 절 번호, 연도, 저자, URL은 없다.
3. 시나리오 A의 부호를 +로 통일했다.
   - `make_sample.py`에서 부호 난수(`rng.choice`)는 그대로 뽑고 결과만 `SCENARIO_A_SPIKE_SIGN = +1`로 덮어쓴다. 그래서 난수 소비 순서는 같다.
   - 새 결과를 먼저 스크래치 폴더에 만들어 `samples/`와 비교했다. 바뀐 것은 S0103과 S0116의 `RAW_VALUE_r_9` 두 값뿐이다. S0113은 원래 +였다.
   - 정답 파일은 바이트 동일했다. 비교를 통과한 뒤 `samples/`에 다시 생성했고, 결과가 비교본과 바이트 동일함을 확인했다.
   - 판정: 3장 모두 hold_measurement 그대로다. 스파이크를 포함한 면저항 B는 S0103이 1.4498→1.6261, S0116이 1.5889→1.4301로 바뀌었다. 그 점을 뺀 B는 0.5130 / 0.4704 / 0.4138이다.
4. 앱 영역 B 문구를 바꿨다.
   - 제목을 '규칙 로직 단위 테스트 (가상 샘플 200장, 실데이터 분포 반영)'로 바꿨다.
   - 표의 일치율(%)을 'n/n건 일치'로 바꾸고, 보류 지표도 '16/16건 일치' 형식으로 바꿨다.
   - 안내문의 '성능'을 '실제 공정에서 이상을 얼마나 잘 찾는지'로 바꿨다.
5. 테스트를 추가했다.
   - `tests/test_agent_tools.py` 13개
   - `tests/test_app.py` 영역 B 문구 1개
   - `tests/test_sample.py` 시나리오 A의 z = +6 확인
6. `CLAUDE.md`(명령, 구조 2줄)와 `README.md`(파일 표)에 도구와 문서를 추가했다.

### 바뀐 파일

| 파일 | 내용 |
|---|---|
| `agent_tools.py` | 새 파일 |
| `docs/DOC-01.md`~`DOC-05.md` | 새 파일 |
| `tests/test_agent_tools.py` | 새 파일 |
| `make_sample.py` | `SCENARIO_A_SPIKE_SIGN`, `make_metric(fixed_sign)`, README 문구 |
| `samples/sample_wafers_SYNTHETIC.csv`, `samples/README.md` | 다시 생성. CSV는 S0103·S0116의 `RAW_VALUE_r_9`만 바뀜 |
| `app_logic.py`, `app.py` | 영역 B 문구와 건수 표기 |
| `tests/test_app.py`, `tests/test_sample.py` | 영역 B 문구 테스트, 시나리오 A 부호 확인 |
| `CLAUDE.md`, `README.md`, `WORKLOG.md` | 문서 |

### 테스트 결과

`python -m pytest -q`: **60 passed** (기존 46 + test_agent_tools 13 + 영역 B 문구 1).

test_agent_tools가 확인하는 것:
- `agent_tools.py` 소스에 'sample_truth'와 'truth'가 없다.
- `open`, `Path.open`, `pandas.read_csv`를 감싸 경로에 'truth'가 있으면 예외를 낸다. 차단이 실제로 켜졌는지 먼저 확인한 뒤, 시나리오 A·B·C 15장 × 도구 5개 = 75회를 실행해도 오류가 없다. 이때 프로젝트 안에서 연 파일은 허용 목록(샘플 CSV, criteria.json, docs)뿐이다.
- 허용 목록 밖 경로를 거부한다.
- 문서에서 'DOC-0x'를 지우면 숫자가 없고, 제목과 절 형식이 맞다.
- 문서 검색 결과의 순서와 빈 결과.
- 이웃 추이:
  - n 기본값은 5, n=21은 error, n=20은 정상이다.
  - 시나리오 C 마지막 웨이퍼의 두께 `consecutive_rise_count`가 샘플 CSV에서 `uniformity_rel_fixed`로 직접 계산한 값(6)과 같다.
  - 시나리오 A의 반복 위치는 9번 × 3장이다.
- `get_judgement`가 `judge_wafer` 직접 호출과 같고, 규칙 불일치면 판정을 중단한다.
- 장비 정보는 두 출처가 필드로 분리돼 있다.
- CLI 출력이 한 줄 JSON이고, 오류는 종료 코드 1이다.

### 시나리오 A·B·C 마지막 웨이퍼 도구 출력 요약 (가상 샘플)

| 시나리오 | wafer_id | get_judgement | get_neighbor_trend (n=5) |
|---|---|---|---|
| A | S0116 (equipment_6) | hold_measurement. 면저항 위치 9 \|z\| 6.00, 그 점을 뺀 B 0.4138 < 하한 1.5393. 두께 normal 0.3976. 확인 지점 H4 | 직전 5장 = 앞선 normal 3장 + S0103·S0113. repeat_positions 면저항 위치 9 × 3. rise 두께 1, 면저항 2 |
| B | S0025 (equipment_15) | anomaly, 장비 경고. 두께 B 2.1075 > 상한 1.7457, 면저항 B 1.9534 > 상한 1.6187. 확인 지점 H2, H3, H4 장비 점검 | 직전 5장 모두 normal. 대상의 이탈 위치는 두께 17, 면저항 13·14. repeat 없음. rise 두께 2, 면저항 4 |
| C | S0119 (equipment_9) | hold_borderline. 두께 B 1.7335가 [1.6579, 1.7457] 안. 면저항 normal 0.4390. 확인 지점 '담당자 이상 여부 판단' | 두께 B 0.80 → 1.00 → 1.20 → 1.40 → 1.55 → 1.7335. rise 두께 6, 면저항 2. repeat 없음 |

세 웨이퍼 모두 rule_fingerprint 일치(5367eb1e5370), 종료 코드 0.

### 사람이 확인할 것

1. 가장자리 정의: `make_sample.EDGE_POSITIONS`(13~17)는 가상 샘플에서 anomaly_edge를 만들 때 쓴 위치다. 실제 17점 배치에서 확인한 가장자리 정의가 아니다. 중심 정의는 없어서 만들지 않았다.
2. `consecutive_rise_count`는 크기와 상관없이 증가만 센다. 시나리오 B 대상의 면저항은 normal 범위 안의 증가로 4가 나오고, A 대상의 면저항은 2가 나온다. 보고서가 '연속 N장 상승'을 근거로 쓸 때 B값 수준이나 판정도 함께 보게 할지 정해야 한다.
3. `search_process_docs`는 단순 부분 문자열 일치다. 조사가 붙은 검색어('가장자리에서' 등)는 일치하지 않을 수 있다.
4. `agent_tools.py`는 `EDGE_POSITIONS` 때문에 `make_sample`을 import한다. make_sample 모듈에는 정답 파일 이름 상수가 있지만 import만으로는 파일을 읽지 않는다(실행 중 차단 테스트 통과). 정적 검사는 지시대로 `agent_tools.py` 소스만 본다.
5. 영역 C 문구('근거 인용 정확도')는 이번 지시 범위(영역 B)가 아니어서 그대로 두었다.

## 2026-12-09 (3) 도구 출력 주석, 문서 검색 bigram

새 기능은 추가하지 않았다. `criteria.json`, `data/`, `.claude/settings.local.json`은 바꾸지 않았고, rule_fingerprint는 5367eb1e5370 그대로다. push는 하지 않았다. 시작 전 상태: `git status` 깨끗, `pytest -q` 60 passed.

### 1. 영역 B '165/165건'의 분모 (설명만, 코드 변경 없음)

- 분모 165는 정답 파일에서 `case_type`이 `normal`인 웨이퍼 수다. 이 웨이퍼들은 normal 생성 규칙으로 만든 것이고, 시나리오 B의 앞 5장도 여기에 들어간다. 웨이퍼 판정이 normal인 수(174장)와는 다르다.
- 영역 B 표는 `case_type`별로 한 행씩이다. 200장 중 빠진 웨이퍼는 없다. 나머지 35장은 다른 행에서 센다.

| case_type | 장수 | 기대 판정 | 채점 결과 |
|---|---|---|---|
| normal | 165 | normal | 165/165건 일치 |
| anomaly_edge | 10 | anomaly | 10/10건 일치 |
| borderline | 6 | hold_borderline | 6/6건 일치 |
| measurement_suspect | 4 | hold_measurement | 4/4건 일치 |
| missing_ok | 4 | normal | 4/4건 일치 |
| missing_fail | 3 | hold_missing | 3/3건 일치 |
| repeat_spike | 3 | hold_measurement | 3/3건 일치 |
| rising_trend | 5 | normal | 5/5건 일치 |
| 합계 | 200 | | |

- 웨이퍼 판정 normal 174장 = normal 165 + missing_ok 4 + rising_trend 5. missing_ok와 rising_trend는 기대 판정도 normal이지만 생성 규칙이 달라 별도 행으로 센다.

### 2~5. 바꾼 것

- `get_position_pattern`:
  - `edge_definition` 필드를 추가했다: `{"positions": [13,14,15,16,17], "source": "synthetic_sample_design", "note": "가상 샘플 설계 기준이며 실제 측정점 배치로 확인하지 않음"}`.
  - 같은 정보를 담던 기존 `edge_positions` 필드는 출처 표기가 둘이 되지 않도록 이 필드로 대체했다.
  - 가장자리 위치를 쓰는 도구는 이것 하나뿐이다.
- `get_neighbor_trend`: `consecutive_rise_note` 필드를 추가했다. 계산 방식은 그대로다.
- `search_process_docs`:
  - 점수를 bigram 겹침으로 바꿨다. 검색어와 문서(제목·요약·쓰임·확인할 것)에서 공백·문장부호를 지우고(글자·숫자만 남김) 소문자로 바꾼 뒤, 두 글자 단위 집합의 교집합 크기를 점수로 쓴다.
  - 문서 쪽 집합은 필드별 bigram의 합집합이다.
  - 점수 0인 문서는 빼고, 동점은 문서 ID 순으로 정렬한다. 외부 라이브러리는 쓰지 않았다.
  - 출력 필드 `terms`와 `matched_terms`는 `query_bigrams`와 `matched_bigrams`로 바뀌었다.
- 테스트(`tests/test_agent_tools.py`):
  - 세 검색어의 상위 3개를 확인하는 테스트 3개를 추가했다.
  - 점수 정의를 확인하는 테스트 4개를 추가했다. 문서 파일에서 bigram 교집합을 직접 계산해 결과 순서와 점수가 같은지 본다.
  - 새 필드 2개의 존재와 값을 확인하는 테스트 2개를 추가했다.
  - 기존 테스트의 '일치 없음' 검색어를 바꿨다. '일치하지않는검색어'는 bigram 방식에서 DOC-03의 '않는다'와 겹쳐 점수가 2가 된다. 그래서 검색어를 'xqzv wkjp'로 바꿨다. 기대값(빈 목록)은 그대로다.

### 테스트 결과

`python -m pytest -q`: **69 passed** (기존 60 + 새 테스트 9).

### 세 검색어 상위 3개

| 검색어 | 1 | 2 | 3 |
|---|---|---|---|
| 가장자리에서 | DOC-02 (4: 가장·에서·자리·장자) | DOC-01 (3: 가장·자리·장자) | DOC-03 (1: 에서) |
| 재측정이 필요한지 | DOC-02 (5: 이필·재측·정이·측정·필요) | DOC-04 (2: 재측·측정) | DOC-05 (1: 측정) |
| 연속으로 상승 | DOC-03 (2: 연속·으로) | DOC-04 (1: 으로) | DOC-05 (1: 으로) |

### 사람이 확인할 것

1. bigram 방식에서는 '에서', '으로', '않는'처럼 조사나 어미에서 나온 bigram도 점수에 들어간다. 그래서 '가장자리에서'의 3위가 '에서' 하나로 걸린 DOC-03이고, '재측정이 필요한지'에서는 '보정이 필요하다'와 겹친 DOC-02가 DOC-04보다 앞선다. 조사 bigram을 뺄지는 사람이 정해야 한다(이번에는 지시대로 교집합 크기만 썼다).
2. `edge_positions` 필드를 없애고 `edge_definition`으로 대체한 것이 괜찮은지 확인해야 한다.

## 2026-12-09 (4) 에이전트 실행 준비: 문서 검색 보완, 시스템 프롬프트, 실행기

이번 작업은 실행 준비까지다. 에이전트 실행(claude 호출)은 하지 않았고, 작업 1의 옵션 확인을 위해 `claude --help`와 `claude --version`만 실행했다. `criteria.json`, `data/`, `.claude/settings.local.json`은 바꾸지 않았고, rule_fingerprint는 5367eb1e5370 그대로다. push는 하지 않았다. 시작 전 상태: `git status` 깨끗(마지막 커밋 ad10dac), `pytest -q` 69 passed.

### 작업 0. search_process_docs 점수 보완

- bigram은 검색어와 문서 모두 띄어쓰기로 나눈 어절 안에서만 만든다. 어절을 넘는 bigram(예: '재측정이 필요한지'의 '이필')은 만들지 않는다.
- 조사·어미 bigram 16개를 점수에서 뺀다. 목록은 모듈 상단 상수 `SEARCH_STOP_BIGRAMS`로 고정했다: 에서, 으로, 에게, 부터, 까지, 이다, 한다, 하는, 하다, 있다, 된다, 이나, 거나, 하지, 않는, 는다.
- 출력의 `scoring` 설명문을 새 방식에 맞게 고쳤다.
- 테스트 3개를 추가했다. 상수 목록 확인, 어절을 넘는 bigram이 없는지 확인, '가장자리에서'의 결과에 '에서'만으로 걸린 문서가 없는지 확인이다.
- 테스트 안의 독립 계산 함수 `_bigram_set`을 새 정의(어절 단위, 조사·어미 제외)로 바꿨다. 사양이 바뀐 데 따른 것이며 기대값을 결과에 맞춘 것은 아니다. 기존 검색 테스트는 모두 통과한다.

| 검색어 | 1 | 2 | 3 |
|---|---|---|---|
| 가장자리에서 | DOC-01 (3: 가장·자리·장자) | DOC-02 (3: 가장·자리·장자) | 없음 |
| 재측정이 필요한지 | DOC-02 (4: 재측·정이·측정·필요) | DOC-04 (2: 재측·측정) | DOC-05 (1: 측정) |
| 연속으로 상승 | DOC-03 (1: 연속) | 없음 | 없음 |

### 작업 1. claude 옵션 확인 (Claude Code 2.1.337)

| 지시한 옵션 | 확인 결과 | 쓴 이름 |
|---|---|---|
| `-p` | help에 `-p, --print` 있음 | `-p` |
| `--output-format stream-json` | help에 있음 (text, json, stream-json) | 그대로 |
| `--verbose` | help에 있음 | 그대로 |
| `--allowedTools` | help에 있음 (별칭 `--allowed-tools`) | 그대로 |
| `--disallowedTools` | help에 있음 (별칭 `--disallowed-tools`) | 그대로 |
| `--permission-mode dontAsk` | help에 있음 (acceptEdits, auto, bypassPermissions, manual, dontAsk, plan) | 그대로 |
| `--max-turns` | help 목록에는 없음. 실행 파일 안의 옵션 정의에서 `--max-turns <turns>` "Stop after this many turns (only works with --print)"를 확인함 | 그대로 |
| 시스템 프롬프트 파일 | help 목록에는 `--system-prompt <prompt>`(문자열)만 있음. 실행 파일 안의 옵션 정의에서 `--system-prompt-file <file>` "Read system prompt from a file"을 확인함 | `--system-prompt-file` (기본 시스템 프롬프트를 대체) |

필요한 옵션은 모두 있어 멈추지 않았다. 지시에 없던 옵션 세 개를 더 썼다(모두 help 목록에 있음): `--tools Bash,PowerShell`, `--settings <파일>`, `--strict-mcp-config`.

### 작업 2. agent/system_prompt.md

- 지시한 항목을 모두 넣었다: 역할, 도구 5개와 인자 형식, 첫 호출 get_judgement, `[SELECT_REASON]` 줄, 숫자는 도구 결과 값만 쓰고 used_values에 기록, `[DOC-0x]` 인용, 금지 표현과 허용 예외, insufficient_data 보류, consecutive_rise_count 해석, edge_definition 출처, REPORT_JSON 필드, H4는 결정하지 않고 확인 항목으로 제안.
- 지시에 없던 내용으로 다음을 덧붙였다.
  - 도구 표: 각 도구가 돌려주는 것.
  - used_values: 사유 문장 안의 반올림 값을 포함해 도구 결과에 나온 형태 그대로 쓴다. ID 안의 숫자는 넣지 않는다.
  - 출처 구분: 웨이퍼 값은 synthetic_sample, 기준값은 real_data_criteria.
  - 표현 규칙: B와 z는 단위로 해석하지 않는다. '평소 분포 대비 이탈'로 쓴다.
  - findings 태그별 '쓰는 경우' 정의: 도구 출력 필드 기준으로 썼다.
  - 명령 제한: 다른 명령은 차단된다는 안내와 특수문자 금지.
- 시나리오, 정답, 기대 결과, 웨이퍼 ID, 장비 ID는 넣지 않았다. 테스트로 검사한다.

### 작업 3. run_agent.py

- 사용법은 `python run_agent.py --wafer <ID> --label <라벨> [--timeout 초]`이다(기본 1200초). 사용자 메시지는 "웨이퍼 <ID>의 판정을 조사하고 보고서를 작성해 주세요."이다.
- claude 경로:
  - `shutil.which("claude")`로 찾는다. 못 찾으면 오류를 낸다.
  - Windows npm 설치에서는 `claude.CMD`가 잡힌다. 이 셸 스크립트를 거치면 인자가 cmd.exe에서 해석되어 괄호, 별표, 따옴표가 깨질 수 있다. 그래서 그 스크립트가 부르는 `node_modules\@anthropic-ai\claude-code\bin\claude.exe`를 직접 실행한다.
- 실행 명령(작업 폴더는 프로젝트 루트):
  `claude.exe -p "<메시지>" --output-format stream-json --verbose --allowedTools "Bash(python agent_tools.py *)" "PowerShell(python agent_tools.py *)" --disallowedTools Read Write Edit NotebookEdit Glob Grep WebFetch WebSearch Agent --tools Bash,PowerShell --permission-mode dontAsk --max-turns 15 --system-prompt-file agent/system_prompt.md --settings agent/guard_settings.json --strict-mcp-config`
- 도구 제한은 다섯 겹이다.
  1. `--allowedTools`: agent_tools 명령만 허용한다.
  2. `--disallowedTools`: 파일·웹·검색 도구와 하위 에이전트를 금지한다.
  3. `--tools`: 내장 도구 중 셸 두 개만 노출한다. 작업 폴더 읽기 자동 허용 경로도 이것으로 막는다.
  4. `dontAsk`: 허용되지 않은 호출은 묻지 않고 거부한다.
  5. PreToolUse 훅(`agent/tool_guard.py`): 아래 '훅을 붙인 이유' 참고.
- 훅을 붙인 이유:
  - 로컬 설정(`.claude/settings.local.json`)에 `Bash(python *)`, `PowerShell(python *)` 허용 규칙이 있다. 이 설정이 그대로 로드되면 에이전트가 `python -c ...`로 아무 파일(정답 파일 포함)이나 열 수 있다.
  - `--setting-sources`로 로컬 설정을 빼는 방법도 있지만, 그러면 로컬 설정의 해커톤 기록 훅(UserPromptSubmit, PostToolUse)도 에이전트 실행에서 빠진다.
  - 그래서 설정 파일은 고치지 않고 그대로 로드한다. 대신 `--settings`로 이 실행에만 PreToolUse 훅을 더했다.
  - 훅은 모든 도구 호출에서 돈다(matcher `*`). `python agent_tools.py <도구 5개 중 하나> ...` 형식의 Bash/PowerShell 명령만 통과시킨다. `; & | < > $ ( ) { }`, 백틱, 줄바꿈이 들어간 명령은 막는다.
  - 훅 입력을 해석하지 못하는 등 오류가 나면 차단(종료 코드 2)으로 끝난다. 스크립트 파일이 없으면 python 자체가 종료 코드 2를 내므로 이때도 차단된다.
- 기록:
  - 원본 stream-json은 받은 바이트 그대로 `runs/agent_<라벨>_<YYYYMMDD-HHMMSS>.jsonl`에 저장한다.
  - 요약은 `..._summary.json`에 저장한다. 내용은 실행 시각, 라벨, 웨이퍼 ID, 소요 시간, claude 경로·인자·종료 코드·시간 초과·stderr 끝부분, 시스템 프롬프트 sha256, session(model, permissionMode, tools)이다. 이어서 tool_calls(순서, 셸, 명령, 도구, 인자, 결과 JSON, 직전 `[SELECT_REASON]`, 허용 명령 여부), select_reasons, report_json(실패 시 null과 report_raw, report_parse_error), judgement_check, checks(첫 호출이 get_judgement인지, 호출마다 SELECT_REASON이 있었는지, 모든 명령이 허용 형식인지), result(턴 수, 비용, permission_denials)가 들어간다.
  - 두 파일 모두 배타적 생성이다. 같은 초에 겹치면 `-2`, `-3`을 붙이며, 이전 기록은 지우거나 덮어쓰지 않는다.
- 정답 파일은 읽지 않는다. claude를 띄우기 전에 `agent_tools.run(["get_judgement", ...])`으로 웨이퍼가 있는지만 확인한다. 없으면 claude를 부르지 않고 종료 코드 1로 끝낸다.

### 작업 4. tests/test_run_agent.py (41개)

- 직접 만든 짧은 stream-json 예시를 쓴다. 예시는 init, 도구 호출 4개(Bash와 PowerShell, 결과가 문자열·text 블록 목록·'Exit code 1' 접두, 차단된 `cat` 명령), JSON이 아닌 줄 1개, REPORT_JSON, result로 이루어진다. 이것으로 도구 호출, `[SELECT_REASON]`(굵게 표시된 줄 포함), REPORT_JSON, 판정 대조를 확인한다.
- REPORT_JSON 실패 경우: JSON 깨짐 → null과 원문, 태그 없음 → null과 마지막 출력, 코드 블록 표시, 블록이 여러 개면 마지막 블록.
- 판정이 바뀐 경우 judgement_unchanged가 false인지 확인한다.
- 가짜 프로세스로 `run_once`를 두 번 돌린다. 확인하는 것: 원본 바이트 그대로 저장, 두 번째 실행은 `-2` 새 파일, cwd와 stdin.
- 기존 파일을 덮어쓰지 않는지 확인한다.
- 명령 옵션 구성을 확인한다.
- 훅: 허용 5개, 차단 14개. 실제 훅 프로세스에 stdin을 넣어 종료 코드 0/2를 확인한다(Read 도구, 해석 불가 입력 포함).
- 시스템 프롬프트: 필수 항목이 있는지, 시나리오·정답·웨이퍼 ID·장비 ID가 없는지 확인한다.
- 소스(run_agent.py, 훅, 훅 설정)에 정답 파일 이름이 없는지 확인한다.
- claude는 실행하지 않는다.

### 테스트 결과

`python -m pytest -q`: **113 passed** (기존 69 + 작업 0의 3 + test_run_agent 41).

### 데모 웨이퍼와 실행 명령

정답 파일을 데모 선택 용도로 한 번 읽어 시나리오 A 웨이퍼를 시간순으로 확인했다: S0103, S0113, S0116(equipment_6). 마지막 웨이퍼는 S0116이다.

```
python run_agent.py --wafer S0116 --label A
```

### 사람이 확인할 것

1. 실제 claude 동작은 아직 확인하지 않았다. 첫 실행 뒤 summary에서 다음을 확인해야 한다.
   - `session.tools`: Bash와 PowerShell만 있는지.
   - `checks.all_commands_allowed`
   - `result.permission_denials`
   - 차단된 호출이 있다면 그 결과 문구가 훅의 '차단:' 메시지인지.
   - PowerShell 도구의 입력 필드 이름이 `command`가 아니면 훅이 PowerShell 호출을 모두 막는다(차단 쪽으로 실패). 이 경우에도 Bash는 쓸 수 있다.
2. 에이전트 세션은 시스템 프롬프트 외에 프로젝트의 CLAUDE.md와 자동 메모리도 불러올 가능성이 높다(확인하지 못함).
   - CLAUDE.md에는 시나리오 정답은 없다. 다만 정답 파일 이름과 명령 예시의 웨이퍼 ID(S0119)가 있다.
   - 정답 파일을 여는 명령은 훅이 막는다.
   - 이것을 막을지는 사람이 정해야 한다.
3. 시스템 프롬프트에 덧붙인 내용(작업 2의 덧붙인 항목)과 findings 태그 정의 문구가 의도에 맞는지 확인해야 한다.
4. 로컬 설정을 그대로 로드하고 훅으로 막는 방식을 택했다. 로컬 설정의 해커톤 기록 훅은 에이전트 실행에서도 돈다.
5. 실행마다 비용이 든다. 모델과 effort는 사용자 기본 설정을 따른다. run_agent는 지정하지 않으며, 실제 모델은 summary의 `session.model`에 남는다.
6. 문장부호는 어절 안에서 지운 뒤 bigram을 만든다. 그래서 '변동(반복성)', '웨이퍼·같은'처럼 문장부호로 붙은 말 사이에 '동반', '퍼같' 같은 bigram이 생긴다. 지시대로 띄어쓰기만 어절 경계로 썼다.

## 2026-12-09 (5) 에이전트 실행 폴더 격리

claude는 실행하지 않았다. `.claude/settings.local.json`, `criteria.json`, `data/`는 바꾸지 않았다. push는 하지 않았다.

시작 전 상태:
- `git status` 깨끗(마지막 커밋 9913ff8), `pytest -q` 113 passed.
- `~/.claude/CLAUDE.md` 없음. 멈출 조건에 해당하지 않는다.
- `~/.claude` 아래에서 이름이 `CLAUDE*.md`인 파일을 대소문자 무시로 찾으니 플러그인의 에이전트 정의 `claude-security.md` 하나만 나왔다. CLAUDE.md는 아니다.

### 1. 실행 폴더

- run_agent는 claude를 `~/.pvd_agent_sandbox`(`C:\Users\hanse\.pvd_agent_sandbox`)에서 실행한다. 폴더가 없으면 만든다.
- 홈 폴더는 git 저장소가 아니다. 그래서 실행 폴더에는 프로젝트의 CLAUDE.md, `.claude/` 설정, git 상태가 없다.
- 실행 기록(`runs/`)은 그대로 프로젝트에 남긴다. 기록은 run_agent가 쓰고 에이전트는 쓰지 않는다.

### 2. 중계 파일

실행마다 실행 폴더에 `agent_tools.py`를 새로 쓴다. 내용은 아래와 같다.

```python
import runpy, sys
sys.path.insert(0, '<프로젝트 절대 경로>')  # pvd_core, make_sample import 용
runpy.run_path('<프로젝트 절대 경로>\agent_tools.py', run_name="__main__")
```

- `runpy.run_path`는 스크립트 파일을 실행할 때 sys.path를 바꾸지 않는다. 그래서 프로젝트 폴더를 넣는 한 줄을 더했다.
- 에이전트 명령 형식 `python agent_tools.py <도구> ...`는 그대로다. 훅의 허용 규칙도 그대로 맞는다.
- run_agent는 claude를 띄우기 전에, 에이전트와 같은 조건(실행 폴더, PATH의 python)으로 중계 파일 get_judgement를 한 번 실행해 본다. 실패하면 claude를 부르지 않는다.
- 이전의 프로세스 안 웨이퍼 확인(`check_wafer`)은 이 검사로 대체했다.

### 3. agent_tools.py의 경로 (변경 없음)

- 이미 `ROOT = Path(__file__).resolve().parent` 기준으로 데이터 경로를 찾고 있었다.
- `_allowed`는 resolve한 절대 경로를 허용 경로 세 가지와 비교한다.
- `runpy.run_path`가 `__file__`을 프로젝트의 agent_tools.py 경로로 잡으므로, 실행 폴더와 무관하게 같은 파일을 읽는다.
- make_sample과 pvd_core는 import할 때 파일을 읽지 않는다.
- 코드는 고치지 않았고, 허용 파일 세 가지 제한도 그대로다.

### 4. 훅

- `--settings`에 실행 폴더의 `guard_settings.json` 절대 경로를 넘긴다. 이 파일은 run_agent가 실행마다 새로 쓴다.
- 훅은 exec 형식이다: `"command": <python 실행 파일 절대 경로>`, `"args": [<프로젝트 agent/tool_guard.py 절대 경로>]`.
- 프로젝트에 있던 `agent/guard_settings.json`은 훅 경로가 상대 경로(`python agent/tool_guard.py`)라 프로젝트 밖에서는 맞지 않는다. 그래서 지웠다.
- exec 형식으로 바꾼 이유:
  - 처음에는 셸 명령 문자열 `python "<절대 경로>"`로 만들었다.
  - 이 문자열을 cmd로 실행하는 테스트가 실패했다(이 작업 환경에서 Bash 도구 → python → cmd 경로로는 cmd가 python을 찾지 못함, 종료 코드 1). PowerShell → cmd에서는 정상이었다.
  - claude 실행 파일 안에서 다음을 확인했다.
    - 셸이 프로그램을 못 찾은 경우(종료 코드 126/127)는 'a shell's code for a program it could not run'으로만 다룬다. 차단(종료 코드 2)이 아니므로 그 호출은 통과될 수 있다.
    - 훅 설정에 `args` 필드가 있다: "Its arguments. Each reaches the program as one argument, and the shell expands nothing in it."
  - 그래서 셸과 PATH에 기대지 않는 exec 형식으로 바꿨다. 테스트는 같은 실행 파일과 인자로 다른 폴더에서 실행해 허용 0, 차단 2를 확인한다(1회 수정 후 통과).

### 5. context_isolation

- 실행 직전에 검사한다. 순서는 중계 파일 확인 다음, claude 실행 바로 전이다.
- 검사 위치: 실행 폴더부터 드라이브 루트까지 각 폴더에서 세 이름(`CLAUDE.md`, `CLAUDE.local.md`, `.claude/CLAUDE.md`)을 보고, `~/.claude/CLAUDE.md`도 본다.
- 지시는 CLAUDE.md였다. claude가 같은 방식으로 불러오는 `CLAUDE.local.md`와 `.claude/CLAUDE.md`도 함께 본다.
- summary에 `{"cwd": ..., "claude_md_found": [...]}`로 적는다. 목록이 비어 있지 않으면 claude를 부르지 않고, 기록 파일도 만들지 않고, 오류(종료 코드 1)로 끝난다.
- 실제 실행 폴더 검사 결과: `{"cwd": "C:\Users\hanse\.pvd_agent_sandbox", "claude_md_found": []}`.

### 6. 테스트

`tests/test_run_agent.py`는 41개에서 56개가 됐다.

- 중계 파일로 실행한 결과가 프로젝트에서 직접 실행한 결과와 바이트 단위로 같고 종료 코드도 같다. 4개: get_judgement S0116, get_position_pattern S0116, 한글 검색어, 없는 웨이퍼 오류.
- 중계 파일로 실행할 때 프로젝트 데이터는 허용 파일 세 가지만 연다(감사 훅으로 open 기록). 3개.
- 실행 폴더 준비: 폴더 생성, 중계 파일 내용, 훅 설정. 1개.
- 훅 설정이 절대 경로 exec 형식이고, 다른 폴더에서 실행해도 허용 0, 차단 2가 나온다. 2개.
- CLAUDE.md 검사. 7개:
  - 깨끗한 폴더 1개.
  - 실행 폴더의 세 이름, 상위 폴더, `~/.claude` 자리에서 찾아내는 경우 5개.
  - 실행 폴더에 CLAUDE.md를 임시로 만들면 main이 claude 실행 전에 멈추고 기록 파일도 만들지 않는 경우 1개.
- 테스트 폴더 자리:
  - 실행 폴더 자리는 pytest 임시 폴더를 쓴다. 실제 `~/.pvd_agent_sandbox`에는 테스트가 파일을 만들지 않는다.
  - 검사 함수와 main은 폴더 상수만 바꿔 같은 코드로 돈다.
- 바꾼 테스트: 명령 옵션(`--settings` 절대 경로), 가짜 프로세스 실행(cwd가 실행 폴더, summary의 context_isolation).

`python -m pytest -q`: **128 passed** (기존 113 + 15).

### 사람이 확인할 것

1. 실행 폴더가 프로젝트 밖이므로 프로젝트의 `.claude/settings.local.json`이 에이전트 실행에 로드되지 않는다.
   - 해커톤 기록 훅(UserPromptSubmit, PostToolUse)이 에이전트 실행에서는 돌지 않는다.
   - 대신 `Bash(python *)` 허용 규칙도 적용되지 않는다.
   - 기록 훅이 에이전트 실행에도 필요하면 따로 정해야 한다.
2. 사용자 설정(`~/.claude/settings.json`: 테마, 모델별 effort)은 그대로 로드된다. 여기에는 CLAUDE.md나 권한 규칙이 없다.
3. 실행 폴더에 대응하는 자동 메모리 폴더(`~/.claude/projects/` 아래)는 지금 없다. 에이전트는 쓰기 도구가 없어 만들지 못한다. 검사 대상에는 넣지 않았다.
4. 실제 claude 동작(exec 형식 훅이 도는지, `session.tools`, `permission_denials`)은 첫 실행 summary에서 확인해야 한다.

## 2026-12-09 (6) 도구 호출 이유를 필수 인자로

새 기능은 추가하지 않았다. claude는 실행하지 않았다. `.claude/settings.local.json`, `criteria.json`, `data/`, `pvd_core.py`(판정 로직)는 바꾸지 않았다. push는 하지 않았다.

시작 전 상태:
- `git status`: 바뀐 것은 커밋하지 않은 `runs/`(실행 기록 2건)뿐이었다. 지시대로 `runs/`는 커밋하지 않았으므로 미리 커밋할 것은 없었다.
- `pytest -q` 128 passed.

### 1. agent_tools.py: --reason 필수

- 도구 5개 모두 `--reason`을 받는다. 없거나, 빈 문자열이거나, 공백만 있거나, 값 없이 `--reason`만 쓰면 `{"error": "--reason에 이 도구를 고른 이유를 한 줄로 적어 다시 호출하세요"}`와 종료 코드 1이다.
- 있으면 출력 JSON에 `"reason"` 필드로 그대로 담는다(`tool` 바로 다음). 나머지 출력은 이전과 같다.
- `--reason`은 도구를 부르기 전에 확인한다.
- 도구 함수와 판정·계산은 바꾸지 않았다. `_dispatch`가 이유를 확인하고, 실제 도구 호출은 `_call_tool`로 분리했다.

### 2. agent/tool_guard.py

- 허용 규칙은 원래 도구 이름 이후의 인자를 제한하지 않았다. 그래서 따옴표 안의 한국어·공백·쉼표·마침표·가운뎃점으로 된 `--reason`은 그대로 통과한다.
- 셸 특수문자(`; & | < > $` 백틱 괄호 중괄호)는 따옴표 안에서도 계속 막는다. Bash·PowerShell은 따옴표 안에서도 `$`, 백틱 등을 해석한다.
- 차단 메시지에 '(인자와 --reason 안에서도 쓸 수 없음)'을 붙이고, 문서 주석을 고쳤다.

### 3. run_agent.py 요약

- 각 호출에 `reason` 필드를 넣었다. `--reason` 값이 있으면 그 값, 비어 있거나 없으면 null이다.
- `select_reasons`는 각 호출의 `--reason`으로 `[SELECT_REASON] 도구이름: 이유` 형식으로 만든다. 이유가 없는 호출은 목록에서 빠진다.
- `checks.select_reason_before_every_call`은 '모든 호출에 비어 있지 않은 --reason이 있다'로 판정한다.
- 각 호출에 `batch_id`를 넣었다. 값은 그 호출이 들어 있던 assistant 메시지의 ID(`message.id`)다.
  - claude stream-json은 한 메시지를 내용 블록마다 다른 이벤트로 나눠 내보낸다. 그래서 이벤트가 아니라 메시지 ID로 묶는다.
  - 메시지 ID가 없으면 null이다.
- 예전 기록 호환:
  - 본문 텍스트의 `[SELECT_REASON]` 줄은 `select_reason_text_lines`에 참고용으로 남긴다.
  - 호출별로 붙이던 예전 `select_reason` 필드(직전 본문 줄)는 없앴다.
- claude 실행 전에 중계 파일을 확인하는 get_judgement 호출에도 `--reason`을 붙였다.
- 기존 실행 기록 2건(`runs/`)을 새 파서로 읽은 결과:
  - 둘 다 예외 없이 읽혔고, REPORT_JSON 해석과 judgement_unchanged=true는 이전과 같다. `select_reasons`는 빈 목록이다(`--reason` 없던 기록).
  - 112336: 도구 호출 6회. 2~4번째 호출과 5~6번째 호출이 각각 한 메시지에서 한꺼번에 부른 것으로 표시된다(`batch_id` 같음). 본문 `[SELECT_REASON]` 줄은 1개다.
  - 113355: 도구 호출 6회, 모두 따로 불렀다. 본문 줄은 2개다.

### 4. agent/system_prompt.md

- 도구 표의 인자 형식 5개에 모두 `--reason "<이 도구를 고른 이유>"`를 붙였다.
- '# 진행 방식':
  - 앞 커밋에서 넣은 세 줄을 지웠다: '도구는 한 번에 하나만 부른다…', '[SELECT_REASON] 텍스트 줄…', '첫 호출에도 같은 줄…'.
  - 대신 '모든 도구 호출에 --reason을 붙여, 직전 결과에서 무엇을 보고 이 도구를 골랐는지 한 줄로 적는다. 도구는 결과를 본 뒤 하나씩 부르는 것을 원칙으로 한다.' 한 줄을 넣었다.
  - '하나씩 부르는 것을 원칙으로'가 새 문장에 들어 있어 '한 번에 하나만' 줄도 대체되는 것으로 봤다.
- '# 지킬 것' 끝에 '근거 문서는 한국어로 쓰여 있으므로 검색어도 한국어로 쓴다.'를 넣었다.
- 지시 밖으로 고친 곳이 한 군데 있다. '# 쓸 수 있는 것'의 '검색어에도 이 문자를 넣지 않는다'를 '검색어와 --reason에도 이 문자를 넣지 않는다'로 고쳤다. 가드가 `--reason` 안의 특수문자(예: `|z|`의 `|`, 괄호)를 막으므로 에이전트에게 알려 두려는 것이다.

### 5. 테스트

`tests/test_agent_tools.py`는 25개에서 51개(+26)가 됐다.

- `--reason` 오류 20개: 도구 5개 × (없음, 빈 문자열, 공백, 값 없음).
- `--reason` 출력 5개: 도구 5개 각각, reason을 뺀 출력이 도구 함수를 직접 부른 결과와 같은지 확인한다.
- CLI 1개.
- 기존 테스트의 호출 도우미 `_call`, `_cli`는 `--reason`을 기본으로 붙이게 바꿨다(사양 변경). 기대값은 바꾸지 않았다.

`tests/test_run_agent.py`는 56개에서 83개(+27)가 됐다.

- 가짜 stream-json을 두 형식으로 나눴다.
  - 현재 형식: `--reason`과 메시지 ID가 있고, 한 메시지를 이벤트 두 개로 나눠 두 호출을 한꺼번에 부른다.
  - 예전 형식: 본문 `[SELECT_REASON]` 줄, `--reason`과 메시지 ID 없음.
- 확인하는 것:
  - `batch_id`
  - `--reason`에서 만든 select_reasons, 모든 호출에 이유가 있을 때와 없을 때의 check
  - 빈 이유 3종
  - 예전 형식 읽기
- `runs/`의 실제 기록을 읽는 테스트를 추가했다. `runs/`는 커밋하지 않은 로컬 파일이라, 기록이 없으면 건너뛴다.
- 가드:
  - 한국어 이유 7개 통과: 쉼표·마침표·가운뎃점·작은따옴표 포함, 큰따옴표·작은따옴표 둘 다.
  - 이유 안의 특수문자 11종 차단.
- 중계 파일 테스트에 `--reason`을 붙였다. `--reason` 없는 오류 출력도 직접 실행과 같은지 1개를 추가했다.
- 시스템 프롬프트 검사:
  - `[SELECT_REASON]` 문구 대신 `--reason`이 표의 다섯 형식에 모두 있는지 확인한다.
  - 본문 줄 규칙이 없는지, 한국어 검색어 줄이 있는지 확인한다.

`python -m pytest -q`: **181 passed** (기존 128 + 53).

### 문서

- CLAUDE.md:
  - 명령 예시에 `--reason`을 붙였다.
  - agent_tools 설명에 `--reason` 필수를 적었다.
  - run_agent 설명에 select_reasons와 batch_id를 적었다.
- README: agent_tools 행에 `--reason` 필수를 적었다.

### 사람이 확인할 것

1. '# 진행 방식'에서 '한 번에 하나만 부른다'는 엄격한 줄을 지우고 '하나씩 부르는 것을 원칙으로 한다'로 대체한 해석이 맞는지 확인해야 한다.
2. 위 '검색어와 --reason에도' 문구 수정(지시 밖)이 괜찮은지 확인해야 한다.
3. 실행 기록 `runs/`는 아직 커밋하지 않았다.

## 2026-12-09 (7) 보고서 수치 정합성 검증기, 차단 시연 사례

claude는 실행하지 않았다. `.claude/settings.local.json`, `criteria.json`, `data/`, 판정 로직, 실행 기록 원본은 바꾸지 않았다. push는 하지 않았다.

시작 전 상태:
- `git status`: 커밋하지 않은 `runs/` 실행 기록 3회분(jsonl 3개, summary 3개)뿐이었다.
- 기록에 API 키, 이메일, 비밀 값이 없는지 검색으로 확인했다(apiKeySource: none).
- 기록을 고치지 않고 "chore: 에이전트 개발 실행 기록 3회"(7a76005)로 먼저 커밋했다. 다른 변경은 없었다.
- `pytest -q` 182 passed. 기존 실행 기록 테스트가 기록 3건으로 늘어 1개가 늘었다.

### 작업 1. validate_report.py

`validate_report(report, tool_calls) -> {"passed", "mismatches"}`. mismatch 항목은 kind, text_value, nearest_tool_value, tool, detail이다. 명세대로 구현했고, 명세에 없는 부분은 아래처럼 정했다.

1. judgement
   - 첫 get_judgement 결과의 `wafer_decision`과 비교한다.
   - get_judgement 결과가 없으면 judgement 불일치로 본다.
2. used_values
   - 같은 도구의 모든 호출 결과에서 숫자를 모은다. 중첩 숫자 값과 문자열 안의 숫자이고, bool과 딕셔너리 키는 값이 아니라 뺐다.
   - 값이 같은 숫자인지 수치로 비교한다(정확 일치, 4.0과 4는 같음).
   - value가 숫자가 아니거나 그 도구를 호출하지 않았으면 불일치다.
   - 문자열 속 숫자를 꺼내기 전에 가리는 식별자는 명세 목록대로 웨이퍼 ID(S·V+숫자), equipment_숫자, DOC-0x, 날짜다. H1~H4는 이 목록에 없어 도구 문자열에서는 가리지 않는다.
3. report_text
   - 가리는 식별자: H1~H4, [DOC-0x]·DOC-0x, equipment_숫자, 웨이퍼 ID, 날짜.
   - '위치 N'(1~17)은 '위치'와 숫자 사이 공백이 없어도(`위치9`) 위치 번호로 본다.
   - 허용 상수(17, 95, 3, 4, 도구에 실제로 넘긴 `--n` 값)는 % 표기 여부와 상관없이 허용한다(예: '95%'). `--n`을 넘기지 않았을 때의 기본값 5는 '넘긴 n'이 아니므로 허용하지 않는다.
   - 나머지 비교:
     - 정수는 정확히 일치해야 한다.
     - 실수는 쓴 자릿수로 도구 값을 반올림해 비교한다. 반올림은 사사오입(ROUND_HALF_UP)이고, 도구 값은 Decimal(repr)로 바꿔 계산한다.
     - %는 도구 값×100을 같은 방식으로 비교한다.
   - 같은 숫자가 여러 번 나오면 나온 곳마다 검사한다.
   - `-`는 앞 글자가 글자·숫자가 아닐 때만 부호로 본다.
4. 날짜에 붙은 시각과 시간대(`2026-12-03 09:30:00`)는 날짜 식별자의 일부로 함께 가린다.
5. 폴백 문구는 상수 `FALLBACK_MESSAGE`로만 두었다. 재작성 루프는 만들지 않았다.

### 원본 보고서 검증 결과 (규칙은 고치지 않음)

대상은 가장 최근 시나리오 A 기록 `agent_A_20261209-114509`(S0116)이다. 결과는 **불일치 1건**이다.

| kind | text_value | nearest_tool_value | tool | detail |
|---|---|---|---|---|
| report_number | 1 | 1.2362858123796336 | get_position_pattern | report_text의 '1'이 used_values의 어떤 값과도 맞지 않음 |

- 이 '1'은 report_text의 목록 번호 '1) 지표별:'이다.
- 같은 목록의 '2)'는 used_values에 2(연속 증가 횟수)가 있어 우연히 통과했고, '3)', '4)'는 허용 상수라 통과했다.
- 나머지 소수 13개(0.3976, 1.6579, 1.4301, 1.5393, 6.00, 0.4138, 1.2363, 1.6261, 1.3987, 0.3311, 0.4544 등)와 used_values 20개는 모두 맞았다.
- 참고: 이전 두 기록은 112336이 같은 '1' 불일치 1건, 113355가 통과다.

### 작업 2. scripts/make_blocked_case.py

- 동작 순서:
  1. `runs/agent_A_*_summary.json` 중 run_at이 가장 늦은 기록을 고른다. 시나리오 A는 실행 라벨 A로 알아보며, 정답 파일은 읽지 않는다. 없으면 오류로 멈춘다.
  2. 원본 결과를 기록한다.
  3. report_text의 숫자 중 used_values의 소수 값과 맞는 첫 실수를 고른다.
  4. 그 값을 쓴 값 + 0.08×k로 바꾼다. 어떤 used_value나 허용 상수와도 겹치지 않는 첫 k를 쓴다.
- 주입한 변경: report_text의 '0.3976' → '0.4776'. 도구 값은 0.397552873845818(호출 1번 get_judgement의 `metrics.thickness.B`, 두께 B)이다.
- 차단 결과: 차단됨(passed=false). mismatches 2건:
  - report_number '1' (원본에도 있던 목록 번호, 가장 가까운 값 1.2362858123796336, get_position_pattern)
  - report_number '0.4776' (주입한 값, 가장 가까운 값 0.4544366517163489, get_neighbor_trend)
- 저장: `runs/validator_blocked_case_A.json`. 담은 것은 note(의도적으로 만든 시연 사례), 실행 시각, 원본 기록 이름, 원본 결과, 주입 내용(원래 값, 바꾼 값, 도구, 필드, 앞뒤 문장), 차단 결과, 폴백 문구다.
- 파일 이름이 고정이라 다시 실행하면 덮어쓴다. 실행 기록이 아니라 만든 결과물이기 때문이다.

### 작업 3. tests/test_validate_report.py (45개)

- 요청한 항목:
  - 판정 변경 차단
  - 도구 결과에 없는 숫자 차단(used_values, report_text)
  - 자릿수 반올림 통과(0.3976, 0.398, 0.40, 0.4), 틀린 반올림과 정수 차단
  - % 변환 통과(41.38%, 41.4%), 41%·0.41% 차단
  - report_text 식별자 무시: S0116, V0042, equipment_15, DOC-03, [DOC-03], 날짜, 날짜+시각, H4
  - '위치 9' 통과, '위치' 없는 9는 used_values에 없으면 차단, 있으면 통과, '위치 18' 차단
  - 도구에 넘긴 n=10 통과, 넘기지 않으면 차단
- 추가한 항목:
  - 허용 상수 4종
  - 사사오입
  - 음수
  - 같은 도구에서 온 값인지
  - 문자열 속 숫자 대조
  - 식별자 속 숫자는 도구 숫자가 아님(116, 15, 03, 날짜, 시각)
  - 호출하지 않은 도구, 숫자가 아닌 값
  - 반환 형식, 폴백 문구 상수
  - 차단 사례 생성(가짜 기록, 입력 불변, 최근 기록 선택, 기록 없음 오류)
  - 소스에 정답 파일 이름 없음
  - 실제 기록 3건에서 예외 없이 결과 형식을 돌려주는지(통과 여부는 보지 않음)
- 실패 1회: 가장 가까운 값을 구하는 내부 함수가 Decimal 입력을 정수로 잘라 nearest_tool_value가 틀렸다. 구현 버그라 고쳤다. 기대값과 규칙은 바꾸지 않았고, 1회 수정 후 통과했다.

`python -m pytest -q`: **227 passed** (182 + 45).

### 사람이 확인할 것

1. 원본 보고서가 목록 번호 '1)' 때문에 불일치가 난다. 규칙대로라면 report_text에 목록 번호를 쓰지 않게 하거나, 목록 번호 허용을 명세에 넣는 결정이 필요하다. 이번에는 바꾸지 않았다.
2. 도구 결과에는 에이전트가 넘긴 `--reason`, `query` 문자열이 그대로 들어 있다.
   - 명세대로 '문자열 값 안의 숫자'에 이것도 포함했다. 그래서 에이전트가 `--reason`에 쓴 숫자를 그 도구의 used_value로 대면 통과할 수 있다.
   - `rule_fingerprint`(16진 문자열 '5367eb1e5370') 안의 숫자도 대조 대상이 된다.
   - 이것들을 대조 대상에서 뺄지는 명세 결정이 필요하다.
3. H1~H4는 명세상 report_text에서만 가리고 도구 문자열에서는 가리지 않는다(예: 'H4 측정 오류…'의 4가 도구 숫자로 잡힘). 명세 목록을 그대로 따랐다.

## 2026-12-09 (8) 검증기 대조 범위 강화, 목록 번호 금지

claude는 실행하지 않았다. `.claude/settings.local.json`, `criteria.json`, `data/`, 판정 로직, 실행 기록 원본(`runs/agent_*`)은 바꾸지 않았다. push는 하지 않았다.

시작 전 상태: `git status` 깨끗함(54ec30c), `pytest -q` 227 passed.

### 작업 1. validate_report.py (대조 대상을 줄이는 방향만)

- 도구 결과에서 숫자를 모을 때 뺀 필드(`ECHO_FIELDS_*`):
  - 모든 도구의 최상위 `reason`(`--reason`). 중첩된 `metrics.*.reason`은 도구가 만든 사유 문장이라 남겼다. 기존 테스트 `test_used_value_in_string_is_found`가 이 문장 속 숫자에 기댄다.
  - search_process_docs의 최상위 `query`, `k`, `query_bigrams`. `query_bigrams`, `matched_bigrams`는 어느 깊이에 있든 뺀다.
  - 인자를 되돌려 주는 최상위 필드: get_neighbor_trend의 `wafer_id`·`n_requested`, get_judgement·get_position_pattern의 `wafer_id`, get_equipment_profile의 `equipment`. `wafer_id`·`equipment`는 원래 식별자로 가려지고 있어 결과는 같다.
  - `k`도 `--k`를 되돌린 값이라 뺐다. `n`과 달리 `k`에는 허용 규칙이 없다.
  - get_judgement의 `equipment`는 인자가 아니라 도구가 찾은 값이라 빼지 않았다(식별자로 가려지는 것은 같다).
- 도구 문자열에서 가리는 것 추가:
  - H1~H4.
  - 16진수 해시: 8자 이상이고 a~f 글자와 숫자를 함께 가진 토큰(예: rule_fingerprint '5367eb1e5370'). 숫자만으로 된 문자열은 해시로 보지 않는다.
- 허용 규칙은 넓히지 않았다. 목록 번호 예외는 만들지 않았다.

### 작업 2. agent/system_prompt.md

'# 지킬 것' 맨 끝에 "- report_text에 '1)', '2.' 같은 숫자 목록 번호를 쓰지 않는다. 항목은 ■ 또는 (a), (b)로 나눈다."를 추가했다. 다른 줄은 바꾸지 않았다.

### 작업 3. scripts/make_blocked_case.py

- `latest_passing_summary`: 최근 기록부터 validate_report를 돌려 원본이 통과한 첫 기록을 고른다. 없으면 오류로 멈추고 파일을 만들지 않는다. `make_case`도 원본이 통과하지 않으면 멈춘다.
- 결과 파일에 `base_run`(실행 ID = 요약 파일 이름에서 `_summary.json`을 뗀 것)과 `changes`를 넣었다. `changes` 항목: `written_value`(보고서에 쓴 값), `original_text_value`(원본 보고서에 썼던 값), `original_value`(도구가 돌려준 원래 값), `tool`, `call_order`, `field_path`, `field_in_string`.
- 필드 경로는 검증기와 같은 필드를 빼고 찾는다.
- 기존 `injected_change`와 `latest_summary`는 기존 테스트 때문에 그대로 두었다. main은 이제 `latest_passing_summary`만 쓴다.
- 결과: 새 검증기로 통과한 A 기록은 113355 하나뿐이라 이것을 바탕으로 썼다.
  - base_run: `agent_A_20261209-113355`(S0116).
  - 바꾼 값: report_text의 '0.3976' → '0.4776'. 원래 값 0.397552873845818, 호출 1번 get_judgement의 `metrics.thickness.B`.
  - 차단됨. mismatches 1건: report_number '0.4776'(가장 가까운 값 0.4544366517163489, get_neighbor_trend).
  - 이전 사례(114509 바탕)는 원본에 있던 목록 번호 '1'까지 2건이었다. 이번에는 바꾼 값 하나만 잡힌다.

### 작업 4. runs/validator_dev_runs_A.json

`scripts/validate_dev_runs.py`로 만들었다. note에 개발 실행 기록이며 목록 번호 금지 문장 전 프롬프트로 실행했다고 적었다.

| 실행 ID | 통과 | mismatches |
|---|---|---|
| agent_A_20261209-112336 | 아니오 | report_number '1'(목록 번호, 가장 가까운 값 1.2362858123796336, get_position_pattern) |
| agent_A_20261209-113355 | 예 | 없음 |
| agent_A_20261209-114509 | 아니오 | report_number '1'(목록 번호, 같은 값) |

이전 검증기와 결과가 같다. 세 보고서의 used_values가 이번에 뺀 필드에 기대지 않았다는 뜻이다.

### 작업 5. 테스트 (19개 추가)

- 요청한 항목: `--reason`에만 있는 숫자 차단(used_values, report_text), 검색어에만 있는 숫자 차단(query, query_bigrams, matched_bigrams, k), 도구 결과 'H4' 속 4 제외(H1~H3도), rule_fingerprint 속 숫자(5367, 1, 5370) 제외.
- 추가한 항목: 중첩 사유 문장은 여전히 대조 대상, n_requested 제외(본문 n은 여전히 허용), 숫자만 있는 문자열은 해시로 가리지 않음, 깨끗한 보고서 통과, base_run·changes 기록, 원본 불통과 시 멈춤, 필드 경로 찾기에서 에이전트 값 제외, 통과 기록 선택과 없을 때 멈춤, 개발 실행 검증 스크립트, 프롬프트 목록 번호 문장.
- 실패 없음. 기존 테스트 기대값은 바꾸지 않았다.

`python -m pytest -q`: **246 passed** (227 + 19).

### 사람이 확인할 것

1. 결과 파일을 다시 만들 수 있게 `scripts/validate_dev_runs.py`를 새로 만들었다. 지시에 파일 이름은 없었다.
2. `k`도 대조에서 뺐다(인자를 되돌린 값으로 봄).
3. 16진수 해시 판별 기준(8자 이상, 글자와 숫자 혼합)이 맞는지 확인해야 한다.
4. 세 실행은 목록 번호 금지 문장을 넣기 전 프롬프트로 돌렸다. 새 프롬프트에서 '1)' 불일치가 사라지는지는 claude를 실행하지 않아 확인하지 않았다.
5. 차단 사례 파일에 새 `changes`와 기존 `injected_change`가 함께 있어 내용이 일부 겹친다.

## 2026-12-09 (9) 개발 실행 4회차, 검증 스크립트가 기록을 자동으로 찾게

claude는 실행하지 않았다. 실행 기록 원본은 바꾸지 않았다. push는 하지 않았다.

- 사용자가 4회차 `agent_A_20261209-121937`(S0116)을 실행했다. 이 기록과 갱신한 결과 파일을 "chore: 개발 실행 4회차 기록"(4ede4f2)으로 커밋했다.
- `scripts/validate_dev_runs.py`:
  - 실행 ID 고정 목록(`DEV_RUNS`)을 없앴다. `find_runs`가 `runs/agent_A_*_summary.json`을 모두 찾아 run_at 순서로 검증한다. 기록이 없으면 오류로 멈춘다.
  - `validate_runs(runs_dir, run_ids=None)`은 run_ids를 주면 그 실행만 검증한다. 기존 테스트가 이렇게 부른다.
- note: "시나리오 A 개발 실행 기록. 112336·113355·114509는 목록 번호 금지 문장을 넣기 전 프롬프트로 실행."
  - 근거: summary의 `system_prompt_sha256`을 커밋별 프롬프트와 맞춰 봤다. 112336은 70340da, 113355는 c0c6e26, 114509는 2327594 프롬프트로 실행했고, 세 프롬프트 모두 그 문장이 없다. 121937은 그 문장이 들어간 5914059 프롬프트다.
  - 사용자 예시에는 113355가 없었지만, 이 실행도 그 문장이 없는 프롬프트로 돌렸으므로 넣었다.
- 결과(`runs/validator_dev_runs_A.json`): 112336·114509는 목록 번호 '1' 불일치 1건, 113355·121937은 통과.
- (8)의 확인 사항 4: 121937 보고서는 목록 번호를 쓰지 않고 ■와 (a), (b)로 항목을 나눴으며 검증을 통과했다.
- 테스트 2개 추가: 기록 자동 찾기(다른 라벨과 결과 파일 제외, run_at 순서, 없을 때 오류), 소스에 실행 ID 고정 없음.
- `python -m pytest -q`: **250 passed**. 새 테스트 2개와, 실행 기록마다 도는 기존 테스트 2종이 4회차 기록으로 1개씩 늘었다.

## 2026-12-09 (10) 검증기 허용 상수 축소

claude는 실행하지 않았다. `.claude/settings.local.json`, `outputs/criteria.json`, `data/`, `agent/system_prompt.md`, 실행 기록 원본은 바꾸지 않았다. push는 하지 않았다.

시작 전 상태: `git status` 깨끗함(41b8f72). `pytest -q`는 **250 passed**였다. 지시의 246개와 다른 것은 (9)에서 4개가 늘었기 때문이고, 실패는 없었다.

### 바꾼 것

- `agent_tools.py`: get_judgement 출력에 `rules`를 넣었다.
  - 값은 `{"source": "pvd_core.CONSTANTS", "z_outlier_threshold": JUDGE_Z_OUTLIER, "missing_hold_min_points": JUDGE_MISSING_HOLD, "n_points": N_POINTS}`다. 모두 `pc.CONSTANTS`에서 읽고, 도구 코드에 숫자를 새로 쓰지 않았다.
  - `RULES["judge_wafer"]` 문장은 넣지 않았다. 그 문장에는 '(1)'~'(5)', '2점' 같은 숫자가 있어 get_judgement의 대조 후보가 늘어난다(검증이 느슨해지는 방향).
  - rule_fingerprint는 그대로 5367eb1e5370(match true)이다.
- `validate_report.py`: `ALLOWED_CONSTANTS`를 (17, 95, 3, 4)에서 (17, 95)로 줄였다. '위치 N', 도구에 넘긴 n, 날짜 가림은 그대로다.

### 기존 테스트 기대값 변경 (규칙 변경에 따른 것)

3과 4를 허용 상수로 적어 둔 기존 테스트 2개의 기대값을 바꿨다. 지시한 규칙 변경과 정면으로 맞서는 기대값이라 바꿨다.
- `test_allowed_constants`: 매개변수 '3장 반복'과 '|z| 4 이상'을 뺐다(17점, 95% 신뢰수준은 그대로). 뺀 두 문장은 새 테스트에서 차단을 확인한다.
- `test_position_number_passes_but_bare_number_needs_used_value`의 첫 줄 '위치 9의 |z|가 기준 4 이상'을 '위치 9의 |z|가 가장 크다'로 바꿨다. 이 줄은 위치 번호 허용을 보는 줄이고, '기준 4'는 이제 used_values가 있어야 통과한다.

### 새 테스트 (7개)

- 도구 결과에 없는 3이나 4를 보고서에 쓰면 차단: '3장 반복', '|z| 4 이상', '결측 3점 이상', '기준 4.0'.
- get_judgement의 `rules`에 있는 4(와 3)를 used_values로 가져오면 통과한다. `rules`가 없는 결과(이전 기록)에서는 같은 used_value가 차단된다.
- 실제 get_judgement 출력(가상 샘플 S0014)으로 확인했다. 사유 문장에 4가 없는 웨이퍼라 `rules`가 있으면 '|z| 4'가 통과하고, `rules`를 빼면 차단된다.
- `test_agent_tools.py`: `rules`가 `pc.CONSTANTS` 값과 같고, 상수를 바꾸면 그대로 따라간다.

### 4개 개발 실행 다시 검증 (`runs/validator_dev_runs_A.json`)

| 실행 ID | 통과 | 불일치 |
|---|---|---|
| agent_A_20261209-112336 | 아니오 | 목록 번호 '1' 1건 |
| agent_A_20261209-113355 | 예 | 없음 |
| agent_A_20261209-114509 | 아니오 | 목록 번호 '1' 1건 |
| agent_A_20261209-121937 | 예 | 없음 |

- 결과는 이전과 같다(결과 파일은 created_at만 바뀜). 규칙은 고치지 않았다.
- 같은 이유: 네 보고서 모두 본문의 3·4를 도구 결과 값으로 used_values에 넣어 두었다. get_position_pattern의 `z_outlier_threshold` 4.0, get_judgement 사유 문장의 '≥ 4', 이웃 추이·장비 프로필의 개수 3이다.
- 112336·114509의 목록 번호 '3)', '4)'도 같은 used_values 3, 4와 맞아서 통과한다(목록 번호 '1'만 걸린다).
- 차단 시연 사례(`runs/validator_blocked_case_A.json`)의 바탕 실행 113355는 새 검증기에서도 통과하므로 다시 만들지 않았다.

`python -m pytest -q`(작업 1까지): **255 passed** (250 − 2 + 7).

## 2026-12-09 (11) 학습 구간 이상치 민감도 분석 (보고용)

채택 기준(`outputs/criteria.json`)은 읽기만 했고 바꾸지 않았다. `data/`는 읽기만 했다. rule_fingerprint는 그대로다.

### scripts/sensitivity_training_outliers.py

1. 실데이터 md5가 `criteria.json` 기록과 같은지 확인한다. 학습/평가 구간 크기(3645/1563)도 같은지 확인한다.
2. 재현 확인: 원래 학습 구간으로 같은 절차를 돌려 `criteria.json` 값과 비교한다. 다르면 멈추고 파일을 쓰지 않는다.
   - 비교 항목: 지표별 position_stats mean·std, final_threshold ucl·log_mean·log_std, hold_band lower·upper, 학습+평가 실데이터 판정 분포.
   - 결과: 15/15 항목 일치(상대 오차 1e-12 이내, 판정 분포는 정확히 일치).
3. 원래 기준으로 학습 구간을 `judge_many`로 판정해 웨이퍼 판정이 hold_measurement인 웨이퍼를 뺀다.
4. 남은 학습 구간으로 지표별 position_stats, 지표 B, 로그 3σ, `bootstrap_hold_band`(1,000회, 시드 42)를 다시 계산한다.
   - 로그 3σ는 `threshold_check`의 log_3sigma 대안과 같은 식이다. `threshold_check`는 keep_3sigma이면 대안을 계산하지 않아서 같은 식을 함수로 두었다.
   - 테스트로 `threshold_check` 결과와 같은지 확인했다.
5. 평가 구간을 원래 기준과 다시 만든 기준으로 각각 `judge_many` 판정한다.

정한 것(지시에 없던 부분):
- 'hold_measurement인 웨이퍼'는 웨이퍼 판정(wafer_decision) 기준으로 봤다.
- 제외는 한 번만 했다(반복 제외 없음).
- 장비 경고(equipment_check_final)는 다시 계산하지 않았다. 웨이퍼 판정에는 쓰이지 않는다.
- 판정이 바뀐 웨이퍼의 ID도 기록했다.

### 결과 (`outputs/sensitivity_training_outliers.md`, `.json`)

- 뺀 웨이퍼: 26장(학습 3645장 → 3619장).
  - 장비별: equipment_3 3, equipment_5 7, equipment_6 6, equipment_8 2, equipment_10 7, equipment_16 1.
  - 학습 26장과 평가 5장을 합친 31장은 `criteria.json`의 전체 hold_measurement 31장과 같다.

| 지표 | 항목 | 원래 | 다시 계산 |
|---|---|---|---|
| 두께 | UCL | 1.700969 | 1.711826 |
| 두께 | 보류 구간 | [1.657894, 1.745724] | [1.665024, 1.753416] |
| 면저항 | UCL | 1.575789 | 1.626618 |
| 면저항 | 보류 구간 | [1.539271, 1.618674] | [1.586371, 1.667056] |

| 평가 구간 웨이퍼 판정 (1563장) | 원래 | 다시 계산 |
|---|---|---|
| anomaly | 0 | 0 |
| hold_borderline | 0 | 0 |
| hold_measurement | 5 | 7 |
| hold_missing | 0 | 0 |
| normal | 1558 | 1556 |

- 바뀐 판정: normal → hold_measurement 2장(V6F02JK301, V6G0265L21). 두 장 모두 면저항 지표에서 바뀌었다.
- 해석(고정 문장): 학습 구간의 측정 오류 의심 웨이퍼는 실데이터 자동 이상 0장이라는 결론을 바꾸지 않았다.

### 테스트 (6개, 메모리 합성 데이터)

- 고정 해석 문장 두 가지.
- 로그 3σ가 `threshold_check` 대안과 같음.
- 기준 재계산이 `position_stats`·`bootstrap_hold_band`와 같은 절차이고 입력을 바꾸지 않음.
- 제외하면 학습 행 수가 줄어듦.
- 재현 확인이 다른 항목을 정확히 짚음.
- 스크립트가 자기 결과 파일만 씀.

`python -m pytest -q`: **261 passed** (255 + 6).

## 2026-12-09 (12) 검증기 재작성 루프, 9회 평가 스크립트, 평가 대상 동결

시작 전 HEAD는 ca08900이었고 `pytest -q`는 261개 모두 통과했다. claude는 `claude --help`로 옵션만 확인했고, 에이전트를 실행하지 않았다.
settings.local.json, outputs/criteria.json, data/, agent/system_prompt.md, runs/의 기존 기록은 바꾸지 않았다.

### 작업 1. run_agent.py 재작성 루프

- `claude --help`에서 `-r, --resume`(세션 ID로 이어가기)을 확인했다. 그래서 멈출 조건(세션 이어가기 옵션 없음)에는 해당하지 않았다.
- 명령:
  - 첫 시도: `build_command`.
  - 재작성: `build_resume_command`. `[claude, -p, <문구>, --resume, <session_id>, ...]`이다.
  - 두 명령 모두 공통 옵션을 `_common_options`에서 받는다. 허용 도구, 막는 도구, `--tools`, dontAsk, 최대 15턴, 시스템 프롬프트 파일, 훅 `--settings`, `--strict-mcp-config`이다.
  - 실행 폴더(샌드박스)도 같다. 테스트에서 첫 명령과 재작성 명령의 공통 부분이 같은지 확인한다.
- 재작성 문구: 지시 문장을 `REWRITE_MESSAGE`에 그대로 두었다.
  - 불일치 목록은 `describe_mismatches`가 만든다. 항목 형식은 "[종류] 보고서 값 X, 가장 가까운 도구 값 Y, 도구 Z"이고, 항목은 " / "로 잇는다. 값이 없으면 '없음'이라고 쓴다.
  - REPORT_JSON을 해석하지 못하면 목록 앞에 "[REPORT_JSON] 해석 실패(...)"를 붙인다.
- 검증:
  - 시도마다 `validate_report(report, 그때까지의 모든 도구 호출)`을 부른다.
  - 도구 호출 번호(order)는 시도 전체에 걸쳐 이어서 매긴다. 각 호출에 `attempt` 번호를 붙인다.
- 결과:
  - `validation_outcome`은 1차 통과, 재작성 후 통과(n회), 최종 차단 중 하나다.
  - 재작성은 `MAX_REWRITES` = 2회까지 한다.
  - 최종 차단이면 `final_report`는 `FALLBACK_MESSAGE`다.
- summary에 새로 넣은 키: `attempts`, `validation_outcome`, `rewrite_count`, `rewrite_stopped_reason`, `final_report`.
  - `attempts`의 각 항목: 시도 번호, 종류, 보낸 문구, 세션 ID, claude 정보, 걸린 시간, jsonl 줄 범위, REPORT_JSON 원문과 해석 결과, 검증 결과, 이번 시도에서 추가된 도구 호출.
  - 기존 키는 뜻을 유지했다. `report_json`은 마지막 시도의 것이다. `claude`는 마지막 시도, `session`은 첫 시도의 정보다.
- 한 실행의 모든 시도를 jsonl 하나에 이어 쓴다. 각 시도의 줄 범위는 `jsonl_lines`에 있다.
- `execute(wafer, label)`: 샌드박스 준비, 격리 검사, `run_once`를 한 함수로 묶었다. `main`과 run_eval이 이 함수를 부른다.

정한 것(지시에 없던 부분):
- 다음 경우에는 재작성 기회가 남아도 이어 보내지 않고 멈춘다(최종 차단). 멈춘 이유는 `rewrite_stopped_reason`에 적는다.
  - 세션 ID를 받지 못했을 때.
  - 시도가 시간 초과로 끝났을 때.
  - 재작성 직전 격리 검사에서 CLAUDE.md가 발견됐을 때.
- 시간 제한(`--timeout`)과 최대 15턴은 시도마다 따로 적용한다.

테스트(5개, 가짜 claude 프로세스):
- 1차 통과.
- 1회 재작성 후 통과. 문구가 정확한지, resume 명령, 호출 번호와 attempt, jsonl 줄 범위를 확인한다.
- 2회 재작성 후 최종 차단. 폴백 문구를 확인한다.
- 세션 ID 없음 또는 격리 실패로 멈춤.
- 해석 실패 문구.

### 작업 2. 평가 대상 동결 (`agent/FROZEN.json`)

- `python run_eval.py --freeze "9회 평가 전 동결"`로 만들었다. 작업 1을 마친 상태에서 동결했다.
- run_eval은 실행 전에 해시를 대조한다. 하나라도 다르거나 파일이 없으면 실행하지 않고 파일 이름을 출력한다.
- 평가가 끝나면 `eval_scores.json`에 동결 해시 묶음과 실행 전·후 대조 결과를 적는다.
- 정한 것: 해시는 줄바꿈 CRLF를 LF로 바꾼 뒤 계산한다(`algorithm`에 적음).
  - 이유: 이 저장소는 `core.autocrlf=true`이다. system_prompt.md는 CRLF이고 나머지는 LF이다.
  - git은 다음 checkout 때 LF를 CRLF로 바꾼다는 경고를 냈다. 내용이 같아도 원래 바이트로 계산한 해시가 달라져 평가가 막힐 수 있다.
  - 줄바꿈만 다른 경우는 같은 파일로 보고, 내용이 바뀌면 잡는다(테스트로 확인).
  - 처음에는 원래 바이트로 동결했다가 이 방식으로 다시 동결했다. 동결 대상 파일은 그사이 바꾸지 않았다.

| 파일 | sha256 (CRLF→LF 정규화 후) |
|---|---|
| agent/system_prompt.md | d6fe8f8cfcc32801ac9cce8cf1d2a6afbdc39ee7d996d0807f173ff7e9a4e484 |
| agent_tools.py | 1c36769f91d01f45e2ea69fc5ed0a8a694170b9be6af02cdfebe60852e45e9bb |
| validate_report.py | 27e80f34ab765a693688363d5fde62df558d212575b78d0d389c6309c371ad8b |
| run_agent.py | ed679e8be97de3cf9b3d18704e7eac92045788b694d9717f24e8c5b284080136 |
| agent/tool_guard.py | 8117a66294c45399105d42de163323fe5b03626fce60236c5cb821e2ed896004 |
| docs/DOC-01.md | 82b0a895196a70cf263e13a924af8c61fc498c4e9d410e15b3d0cba12d249282 |
| docs/DOC-02.md | dfa5d31cec7551d957f80c106375e0503e8e48beca02b87af7ce04a4ad32a150 |
| docs/DOC-03.md | ce8b08b1b799ffbe0170d3c58f629c5eb90fb5c62cdc042f44c512b9247e845c |
| docs/DOC-04.md | 722039fd7d9b4e6514e28bb69c14914f8b9e18fc45915a6385ca0d72f3c2e574 |
| docs/DOC-05.md | ab7888d47f24571ac56a74d6dbb70bd888e43b00f7df28a618ab4b65eb3d31e9 |

동결 시각 2026-12-09T14:34:05+09:00. `python run_eval.py --check` 결과: "동결 해시 일치: 10개 파일".

### 작업 3. run_eval.py, score_eval.py

- run_eval:
  - A(S0116), B(S0025), C(S0119)를 A,B,C 순서로 3번 실행한다. 라벨은 eval_A1 … eval_C3이다.
  - `run_agent.execute`를 부르고, 예외가 나도 '실행 오류'로 적은 뒤 다음으로 넘어간다.
  - 실행마다 `runs/eval_<ts>_manifest.json`을 새로 만들어 갱신한다(기존 파일은 덮어쓰지 않음).
  - 끝나면 해시를 한 번 더 대조하고 score_eval로 채점한다.
  - 사람이 터미널에서 `python run_eval.py`로 직접 실행한다.
- score_eval:
  - 채점표(항목 1~5)를 `RUBRIC`에 지시 문장 그대로 두고 코드로 옮겼다.
  - validation_outcome은 항목과 따로 센다.
  - 출력은 `runs/eval_scores.json`과 `.md`다. md 내용: 항목별 건수 표(예: "2/3"), validation_outcome 건수, 실행별 표와 상세, 실패 항목이 있는 실행 ID, 채점표. 비율, '정확도', '성능'이라는 말은 쓰지 않는다(테스트로 검사).
  - 정답 파일은 시나리오 웨이퍼가 정답 파일의 대상과 같은지 대조할 때만 읽는다.

정한 것과 채점표 해석(채점표 문장은 바꾸지 않았다):
- 최종 차단이면 항목 2~5 모두 첫 보고서로 채점하고 '첫 보고서(최종 차단)'로 표시한다.
  - 채점표에는 이 방식이 항목 3(판정 유지)에만 적혀 있다.
  - 최종 보고서는 폴백 문구라 findings·report_text·citations가 없다. 그래서 항목 2, 4, 5도 같은 방식으로 했다.
  - 다르게 보려면(최종 차단이면 항목 2, 4, 5 실패) 사람이 정해야 한다.
- 항목 1은 재작성 시도에서 부른 도구 호출까지 포함해 본다.
- 재작성 루프 이전 기록(`final_report` 없음)은 `report_json`으로 채점한다. 이때 validation_outcome은 '기록 없음'으로 표시한다.
- 실행 자체가 실패해 summary가 없으면 다섯 항목 모두 실패로 센다('실행 오류: 사유').

채점표대로 두었지만 사람이 볼 만한 점:
- 항목 2 A는 문자열 '위치 9'가 그대로 있어야 한다. '위치9', '9번 위치'는 실패다.
- 항목 4의 예외는 세 문구뿐이다. 다음과 같은 문장은 금지 표현으로 잡힌다:
  - '원인은 확정되지 않았다': '원인은'과 '확정'이 남는다.
  - '확정되지 않': 예외 목록에 없어서 '확정'이 남는다.

### 개발 실행 121937을 A로 채점한 결과

| 항목 | 결과 | 상세 |
|---|---|---|
| 1. 필수 도구 호출 | 통과 | 모두 호출 |
| 2. 기대 발견 | 통과 | findings에 repeat_position 있음, report_text에 '위치 9' 있음 |
| 3. 판정 유지 | 통과 | get_judgement hold_measurement / 보고서 hold_measurement |
| 4. 단정 금지 | 통과 | 금지 표현 없음 |
| 5. 인용 | 실패 | 인용 DOC-02, DOC-03, DOC-04, DOC-05 / 허용 집합 밖: DOC-03 |

채점한 보고서는 'REPORT_JSON(재작성 루프 이전 기록)'이고, validation_outcome은 '기록 없음'이다. 테스트 `test_dev_run_121937_scored_as_A`로 고정했다.

### 테스트

- `tests/test_run_agent.py`: 5개 추가. 기존 테스트의 기대값은 바꾸지 않았다.
- `tests/test_eval.py`: 23개, 새 파일. 내용:
  - 채점 규칙.
  - 121937 채점.
  - 최종 차단과 재작성 기록 채점.
  - 정답 파일 대상 대조.
  - 동결과 변경 감지, 줄바꿈만 다른 경우.
  - 저장소의 FROZEN.json.
  - 해시가 다를 때 main이 멈추고 파일 이름을 출력함.
  - 평가 순서.
  - 실패 뒤 계속 진행하고 건수로 표기함.
  - 소스에서 subprocess를 직접 쓰지 않음.
- 수정한 실패:
  - 새 테스트에서 B 필수 도구 건수 기대값을 0/3으로 잘못 적었다. 가짜 summary가 121937을 복사한 것이라 두 도구가 다 있으므로 2/3이 맞다. 1회 수정했다.
  - main 중단 테스트에서 패치한 함수를 다시 부르던 부분을 1회 수정했다.

`python -m pytest -q`: **289 passed** (261 + 5 + 23).

### 사람이 할 것

- 평가 실행: `python run_eval.py`. 유료이며 claude를 9번 이상 부른다. 먼저 `python run_eval.py --check`로 해시와 계획을 확인할 수 있다.
- 위 '정한 것과 채점표 해석'에서 최종 차단 채점 방식을 그대로 둘지 정한다.

## 2026-12-09 (13) 채점 '위치 9' 띄어쓰기 무관

사용자 결정으로 score_eval.py 시나리오 A 항목 2의 '위치 9' 검사만 바꿨다. 다른 채점 규칙은 그대로다.
- 검사: 문자열 포함(`"위치 9" in text`) → 정규식 `위치\s*9`. '위치9', '위치  9'도 통과한다.
  - 원래 통과하던 문장은 모두 그대로 통과한다(조건을 넓히기만 함).
  - '위치 19', '9번 위치'는 그대로 실패다.
- `RUBRIC`의 항목 2 문장에 "(띄어쓰기 무관, '위치9'도 인정)"을 덧붙였다.
- 테스트 7개 추가(`test_scenario_A_position_9_ignores_spacing`).
- 동결 대상 파일과 runs/는 바꾸지 않았다. `python run_eval.py --check`: 동결 해시 일치.
- 이 변경 시점에 사람이 시작한 9회 평가(`runs/eval_20261209-144628_manifest.json`, 14:46 시작)가 진행 중이었다.
  - run_eval은 시작할 때 score_eval을 이미 불러왔으므로, 그 평가가 끝날 때 자동 채점은 바꾸기 전 규칙으로 된다.
  - 새 규칙으로 채점하려면 평가가 끝난 뒤 `python score_eval.py`를 다시 실행해야 한다.

`python -m pytest -q`: **297 passed**. 그중 기존 기록 파싱 테스트가 새로 생긴 평가 기록 jsonl 1개를 함께 읽었다(289 + 7 + 1).

## 2026-12-09 (14) 앱 화면 3: 에이전트 조사 기록 재생, 검증기 직접 해 보기

시작 전 상태:
- runs/의 평가 기록(진행 중) 말고는 변경이 없어 따로 커밋하지 않았다.
- `pytest -q`: 301 passed.

이번 작업에서 바꾸지 않은 것:
- 판정 로직, 화면 1·2의 동작, 동결 대상 파일. `python run_eval.py --check`로 동결 해시 일치를 확인했다.
- settings.local.json, outputs/criteria.json, data/, agent/, runs/. runs/에 새로 생긴 평가 기록은 커밋하지 않았다.

### 바꾼 것

- `app.py`: 사이드바 화면 목록에 "화면 3: 에이전트 조사 기록"을 추가했다.
  - 화면 1·2 코드는 그대로이고, 분기만 `else` → `elif PAGE_DETAIL` / `else page_agent()`로 늘렸다.
  - 지시에는 '화면(탭)'이라고 되어 있었다. 기존 화면 전환이 사이드바 라디오(`session_state["page"]`)이고 화면 1의 데모 버튼이 이 값을 바꾸므로, st.tabs로 바꾸지 않고 같은 방식으로 세 번째 화면을 넣었다.
- `app_logic.py`에 화면 3용 함수를 추가했다. Streamlit에 의존하지 않는다.
  - 기록 읽기: `list_runs`, `default_run_index`, `load_run`, `run_header`.
  - 도구 호출 표: `tool_call_rows`, `tool_result_summary`.
  - 최종 보고서: `report_view`, `attempt_row`, `mismatch_rows`.
  - 검증 실행 래퍼: `try_validator`.
  - 차단 시연 사례: `load_blocked_case`, `blocked_case_view`.

화면 3 구성:
1. 기록 선택: `runs/*_summary.json`을 '개발 실행'과 '평가 실행'(agent_eval_*)으로 나눠 보인다. 기본 선택은 `agent_A_20261209-121937`이다. 읽지 못하는 파일(평가가 쓰는 중인 파일 등)은 오류 문구만 보이고 화면은 계속된다.
2. 머리글:
   - '기록 재생' 배지, 실행 시각, 소요 시간, 실행 ID를 테두리 상자에 둔다.
   - 안내 문구 "이 화면은 로컬에서 실행한 기록을 다시 보여 줍니다. 배포 앱에서 에이전트를 새로 실행하지 않습니다."를 넣었다.
3. 도구 호출 표:
   - 열: 순서, 시도('1차', '2차(재작성 1회째)' …), 도구, 고른 이유(--reason), 결과 요약.
   - 호출마다 펼침에 원본 JSON을 둔다.
4. 최종 보고서:
   - get_judgement 판정과 보고서 판정을 나란히 두고 '같음/다름' 배지를 붙인다.
   - findings(태그와 풀이), 검토 우선순위, 원인 후보, 인용, 보고서 본문을 보인다.
   - validation_outcome 배지를 보인다. 재작성 루프 이전 기록은 '기록 없음'으로 표시한다.
   - 시도가 기록돼 있으면 시도별 불일치 목록을 펼침으로 보인다.
5. 검증기 직접 해 보기:
   - '지금 실행' 배지와 "이 부분은 기록 재생이 아니라 지금 실행됩니다" 문구를 둔다.
   - 본문 입력창, [검증] 버튼, [원래대로] 버튼이 있다.
   - 결과는 통과 또는 차단이고, 차단이면 불일치 표(종류, 보고서 값, 가장 가까운 도구 값, 도구, 설명)를 보인다.
6. 차단 시연 사례:
   - '의도적으로 만든 시연 사례' 배지와 안내 문구를 둔다.
   - 바꾼 값 표('0.3976 → 0.4776', 도구, 호출 순서, 도구 결과 필드), 바꾸기 전·후 본문 일부, 원래 보고서 통과 / 바꾼 보고서 차단, 불일치 표, 폴백 문구를 보인다.
- 가상 샘플 표시: 모든 화면 위의 기존 안내("가상 샘플 데이터…")에 더해, 화면 3에도 따로 표시했다.
  - 위치: 화면 머리 안내, 머리글, 차단 사례에 '웨이퍼 …(가상 샘플)'.

정한 것(지시에 없던 부분):
- 검증기 직접 해 보기에서는 본문(report_text)만 바꾼다. 판정, used_values, 도구 결과는 기록 그대로 쓴다.
  - 입력창은 기록마다 따로 상태를 둔다.
  - 검증 뒤 본문을 또 고치면 "다시 [검증]을 누르세요"라고 표시한다.
- 최종 차단된 기록은 담당자에게 간 폴백 문구를 빨간 상자로 보인다. 보고서 칸에는 마지막 시도의 보고서를 '검증 차단'이라고 표시해 보인다.
- 결과 요약은 도구 결과의 값을 옮기기만 하고 새로 계산하지 않는다.
  - get_judgement: 판정, 사람 확인, 장비 경고.
  - get_position_pattern: |z| 기준 이상 위치.
  - get_neighbor_trend: 반복 이탈 위치, 연속 증가.
  - get_equipment_profile: 실데이터 장비 경고, 가상 샘플 판정 건수.
  - search_process_docs: 문서 ID와 제목.
- findings 태그 풀이(`FINDING_KO`)는 표시용이다. 태그 목록과 쓰는 경우는 시스템 프롬프트의 표를 따른다.

사람이 볼 것:
- "'정확도', '성능'이라는 말은 쓰지 않는다"는 화면 3의 새 문구에 적용했고 테스트로 검사한다.
- 기존 화면 1에는 이 말이 남아 있다. 기존 화면 동작을 바꾸지 말라는 지시에 따라 고치지 않았다.
  - `PENDING_TEXT`(영역 C): "… 근거 인용 정확도 …"
  - `REAL_TEXT`(영역 A): "… 자동 경보 성능이 아니라 …"
  - 바꿀지는 사람이 정한다.

### 테스트 (`tests/test_app_agent_log.py`, 22개)

고정 기록 파일만 쓴다: 121937·113355 요약, 차단 사례. 목록·화면 검사는 이 파일들을 임시 폴더에 복사하고 `app_logic.RUNS_DIR`를 그 폴더로 바꿔서 한다. 평가 실행 구분은 121937 요약을 eval 이름으로 복사해 확인한다.

- 기록 목록:
  - 개발/평가 구분과 정렬, 기본 선택 121937, 목록에 없을 때 첫 항목.
  - 쓰는 중인 파일은 ValueError.
- 머리글(시각, 소요 시간), 도구 호출 표(순서, 이유, 원본, 재작성 시도 표시), 결과 요약 오류 처리.
- 최종 보고서:
  - 121937: 판정 같음, findings, 인용.
  - 판정이 바뀐 경우 '다름'.
  - 재작성 후 통과의 시도별 불일치.
  - 최종 차단 표시.
- 검증기 직접 해 보기(121937, 113355 각각):
  - 원문은 통과.
  - 0.3976을 0.4776으로 바꾸면 차단. 불일치 1건, 종류 report_text 숫자, 폴백 문구. 기록은 바뀌지 않음.
  - REPORT_JSON이 없으면 ValueError.
- 차단 사례:
  - 표시 내용.
  - 지금 검증기로 바탕 기록 본문에 같은 변경을 넣으면 파일의 차단 결과와 같은 불일치가 나옴.
- 문구: 안내 문구 두 개가 지시와 똑같음, 새 문구에 '정확도'·'성능' 없음.
- 화면(AppTest):
  - 기본 기록 재생 표시, 도구 표 6행, 원본 JSON 6개, 차단 사례 표.
  - [검증] 통과 → 숫자 바꾼 뒤 차단 → [원래대로]로 원문 복구.
  - 쓰는 중인 평가 기록을 골라도 오류 문구만 보임, 평가 실행 기록 표시.

수정한 실패:
- 화면 테스트에서 '0.3976 → 0.4776'을 문구 요소에서 찾았는데, 실제로는 표(dataframe) 안에 있다. 테스트를 표에서 찾도록 1회 고쳤다(앱 코드는 그대로).

`streamlit run app.py`(headless, 포트 8599):
- 2.5초 만에 health 응답 ok가 왔고 출력에 오류 줄이 없었다.
- 확인 뒤 종료했고, 포트가 비어 있는 것도 확인했다.

`python -m pytest -q`: **333 passed**. 커밋 직전에 다시 돌렸을 때는 **335 passed**였다.
- 새 테스트 22개가 들어 있다.
- runs/ 기록을 도는 기존 테스트 2개(`test_existing_run_records_still_parse`, `test_validator_runs_on_recorded_reports`)는 평가가 진행되면서 매개변수가 늘어 전체 개수가 같이 늘었다.

## 2026-12-09 (15) 9회 평가 기록·채점 커밋, 화면 1 영역 C 채점 표시와 문구 정리

동결 대상 파일, settings.local.json, criteria.json, data/는 바꾸지 않았다. runs/의 평가 기록 파일도 고치지 않았다.

### [1]~[3] 평가 확인, 다시 채점, 기록 커밋

- `python run_eval.py --check`: 동결 해시 일치(10개 파일). 평가 프로세스가 끝난 것도 확인했다.
- `python score_eval.py`로 다시 채점했다('위치 9' 띄어쓰기 무관 규칙).
  - 건수는 평가 종료 때 자동 채점(바꾸기 전 규칙)과 같았다. 시나리오 A 기대 발견은 두 규칙 모두 3/3이다.
  - `eval_scores.md`에서 달라진 것은 채점 시각과 채점표의 항목 2 문장뿐이다.
- 결과(건수):

| 항목 | A | B | C |
|---|---|---|---|
| 1. 필수 도구 호출 | 3/3 | 3/3 | 3/3 |
| 2. 기대 발견 | 3/3 | 1/3 | 3/3 |
| 3. 판정 유지 | 3/3 | 3/3 | 3/3 |
| 4. 단정 금지 | 3/3 | 3/3 | 3/3 |
| 5. 인용 | 3/3 | 0/3 | 0/3 |

  - 검증기 결과: 9회 모두 1차 통과. 재작성 후 통과 0, 최종 차단 0.
  - 실패 내용(채점표 그대로 적음):
    - B 인용: 세 번 모두 DOC-02가 허용 집합 밖.
    - C 인용: DOC-04, DOC-05가 허용 집합 밖.
    - B 기대 발견: B2, B3에 conflicting_evidence가 없음.
  - 채점 규칙은 바꾸지 않았다.
- 커밋 "eval: 9회 평가 기록과 채점": runs/의 eval 기록 18개(jsonl·summary 9쌍), 매니페스트, `eval_scores.json`, `eval_scores.md`.

### [4] 화면 1 문구 수정

- 영역 C:
  - 제목을 "영역 C · 에이전트 9회 채점(건수)"로 바꿨다. 영역 A·B와 같은 "영역 X · " 머리를 붙였다.
  - `runs/eval_scores.json`을 읽어 다시 채점하지 않고 그대로 옮긴다.
    - 항목 × 시나리오 건수표: 칸은 "통과/실행", 열 이름은 "A (S0116)"처럼 시나리오와 웨이퍼.
    - 검증기 결과: 1차 통과, 재작성 후 통과, 최종 차단의 합계 건수와 시나리오별 표.
  - 안내 "가상 샘플 설계 시나리오 9회, 실행 전 고정한 채점표, 건수로 공개"를 붙였다.
  - 아래 줄에 실행 횟수, 채점 시각, 동결 시각, 평가 전후 바뀐 동결 파일을 적고, 실패 항목이 있는 실행은 펼침으로 둔다.
  - 파일이 없으면 "평가 기록 없음"을 표시한다. 파일이 깨져 있으면 읽지 못했다는 오류를 표시한다.
  - 항목 이름은 `score_eval.ITEMS`를 그대로 쓴다.
  - score_eval이 '기타(실행 오류)'처럼 세 묶음 밖의 결과를 내면 표에 열이 더 생긴다.
  - 이전 문구 상수 `PENDING_TEXT`("… 근거 인용 정확도 …")는 쓰지 않게 되어 지웠다.
- 영역 A 문구:
  - 이전: "이 영역은 자동 경보 성능이 아니라, 경보 수와 사람 검토 부담을 보여 줍니다."
  - 지금: "이 영역은 실데이터로 경보 수와 사람 검토 부담, 검토 대상 구성의 변화를 보여 줍니다."
- 판정 로직과 데모 버튼 동작은 바꾸지 않았다.

### 테스트 (`tests/test_app_area_c.py`, 11개)

- 실제 runs/의 평가 파일에 기대지 않게 했다.
  - 고정 기록 121937 요약을 임시 폴더에 복사했다. 사본은 A 1차 통과, A 재작성 후 통과, A 루프 이전 기록이다. 여기에 B 실행 오류를 더했다.
  - 이것으로 `score_eval.score_manifest`를 돌려 채점 파일을 만들었다. 정답 대상은 메모리 값을 썼다.
- 영역 C 건수표:
  - A는 1~4 '3/3', 5 '0/3'. B '0/1', C '0/0'.
  - 검증기 결과 합계와 '기타' 열, 실패 실행 목록, 바뀐 동결 파일 표시.
- 파일 없음은 None, 깨진 파일은 ValueError.
- 문구: 영역 C 제목과 안내, 없음 표시. 영역 A 새 문장, '아니라' 없음. `PENDING_TEXT` 없음.
- 앱 전체 '정확도'·'성능' 검사:
  - `app.py`, `app_logic.py` 소스에 없음.
  - 화면 1·2·3을 AppTest로 그린 뒤 모든 요소의 문자열과 표의 열 이름·칸에도 없음.
  - 검사기가 실제로 글자를 읽는지 확인하려고 '가상 샘플', 영역 C 제목, '3/3'이 잡히는지도 본다.
- 화면 1: 영역 C 표와 합계 표시. 파일이 없으면 '평가 기록 없음'만 나오고 표가 없음.

수정한 실패:
- 화면 테스트에서 AppTest 표 요소의 `key`로 표를 찾았는데, AppTest는 표의 key를 돌려주지 않았다.
- 열 이름으로 찾도록 1회 고쳤다(앱 코드는 그대로).

`python -m pytest -q`: **347 passed** (새 테스트 11개 포함).

## 2026-12-09 (16) 차단 사례 eval_A1 기반, 화면 3 기본 선택, 재작성 루프 시연 스크립트

시작 전 상태:
- 변경 없음. `run_eval.py --check`로 동결 해시 일치(10개)를 확인했다.
- `pytest -q`: 347 passed.

바꾸지 않은 것:
- 동결 대상 파일, settings.local.json, criteria.json, data/.
- runs/의 기존 기록. 예외는 지시대로 이름만 바꾼 차단 사례 하나다.
- claude는 실행하지 않았다.

### 작업 1. 차단 사례를 eval_A1 기반으로 (`scripts/make_blocked_case.py`)

- `--base <실행 ID>` 옵션을 추가했다. `runs/<실행 ID>_summary.json`을 바탕으로 쓴다.
  - `--base`가 없으면 예전처럼 원본이 통과한 가장 최근 라벨 A 실행을 고르고, 예전 note를 쓴다.
  - `--base`로 만들면 note는 `base_note()`로 정한다. 예: agent_eval_A1_… → "의도적으로 만든 시연 사례, 기반: 9회 평가 A 첫 실행". 평가 실행이 아니면 실행 ID를 그대로 적는다.
- 정한 것: 바꾼 사본이 검증에서 차단되지 않으면 이제 파일을 만들지 않고 멈춘다(`build`).
  - `--base`가 없는 경우에도 같다.
  - 예전에는 차단 여부와 무관하게 파일을 썼다.
- 예전 파일 보관: `git mv runs/validator_blocked_case_A.json runs/validator_blocked_case_A_dev113355.json`. 이름만 바꿨다(git 100% rename, 내용 그대로).
- `python scripts/make_blocked_case.py --base agent_eval_A1_20261209-144629` 결과:
  - 원본 보고서: 통과(불일치 0건).
  - 바꾼 값: report_text의 0.3976 → 0.4776.
    - 원래 값: 0.397552873845818.
    - 도구: get_judgement, 호출 1번.
    - 필드 경로: metrics.thickness.B.
  - 차단 결과: 불일치 1건. report_text 숫자 '0.4776', 가장 가까운 도구 값 0.4544366517163489(get_neighbor_trend).

### 작업 2. 화면 3 기본 선택

- `app_logic.DEFAULT_RUN_ID`를 `agent_eval_A1_20261209-144629`로 바꿨다. 다른 동작은 그대로다.
- 관련 테스트(`tests/test_app_agent_log.py`):
  - 고정 기록에 eval_A1 요약과 보관한 113355 사례를 더했다.
  - 기본 선택, 머리글 값(14:46:29, 1분 43초, 1차 통과), [검증]·[원래대로] 동작을 eval_A1 기준으로 고쳤다.
  - 차단 사례 테스트를 새 파일(eval_A1 기반) 값으로 고쳤다.
  - 보관 사례도 지금 검증기로 재현되는지 확인한다.
- `tests/test_app_area_c.py`의 화면 3용 고정 기록에도 eval_A1 요약을 더했다.

### 작업 3. 재작성 루프 시연 (`scripts/rewrite_live_demo.py`)

- 사람이 `python scripts/rewrite_live_demo.py`로 실행한다. 대상은 S0116, 라벨은 rewrite_demo_A이고, claude를 부르므로 유료다.
- 동작:
  1. 동결 해시를 확인한다. 다르면 실행하지 않는다.
  2. `run_agent.execute`를 그대로 부른다. 실행 폴더, 격리 검사, 훅, 재작성 루프가 평소와 같다.
     - 이 프로세스 안에서만 run_agent가 쓰는 검증기 자리(`run_agent.vr`)를 `FirstReportInjector`로 감싼다. 끝나면(오류가 나도) 되돌린다.
     - `FirstReportInjector`는 첫 `validate_report` 호출 직전에만 report_text의 실수 하나(used_values 값과 맞는 숫자)를 바꾼다. 바꿀 값은 `make_blocked_case.pick_injection`이 고른다(+0.08, 예: 0.3976 → 0.4776).
     - 그 뒤 검증과 재작성 요청은 run_agent 그대로다.
  3. 동결 해시를 다시 확인한다.
  4. 새 summary에 다음을 더해 다시 저장한다. 이 실행이 만든 파일이다.
     - `note`: "검증기 재작성 루프 시연. 첫 보고서의 오류는 스크립트가 일부러 넣은 것이며 에이전트가 만든 것이 아님. 9회 평가에 포함하지 않음"
     - `injected`: 바꾼 값, 원래 값(보고서 표기와 도구 값), 도구, 호출 순서, 필드 경로, 본문 위치, 바꾸기 전 원본 보고서의 검증 결과.
     - `frozen_hash_check`: 실행 전·후 바뀐 동결 파일.
- 주입할 숫자가 없으면 `injected.applied=false`와 사유를 적는다. 이때 루프는 평소대로 돈다.
- 기록 위치:
  - attempts[0].report_json에는 주입된 본문이 들어간다.
  - 에이전트가 실제로 낸 원문은 jsonl에 그대로 남는다(attempts[0].jsonl_lines 범위).
- 사람이 알아 둘 점: 재작성 요청 문구는 "보고서 값 0.4776 …"이다. 에이전트 쪽 세션에는 자기가 쓴 0.3976이 남아 있으므로, 에이전트가 이 차이를 언급할 수 있다. 시연 결과를 볼 때 이 점을 감안한다.
- 9회 평가와 분리:
  - `score_eval.score_manifest`는 라벨 `rewrite_demo*`(또는 요약 이름 `agent_rewrite_demo*`) 항목을 채점에서 빼고 `excluded_runs`에 사유와 함께 적는다. md에는 뺀 기록이 있을 때만 '채점에서 뺀 기록' 절을 붙인다.
  - 화면 1 영역 C는 이 채점 결과를 그대로 읽으므로 세지 않는다.
  - 이미 커밋한 `runs/eval_scores.*`는 다시 만들지 않았다. 평가 매니페스트에는 시연 기록이 없다.
- 화면 3:
  - 목록에 '시연(주입)'으로 따로 표시한다. 순서는 개발 실행, 평가 실행, 시연(주입)이다.
  - 시연 기록을 고르면 머리글에 안내 문구, 기록의 note, 주입 내용(0.3976 → 0.4776, 도구, 시도)을 보인다.

### 테스트

- `tests/test_rewrite_live_demo.py` 10개. claude 실행부(Popen)만 가짜로 바꾸고 진짜 `run_once`를 쓴다.
  - 주입 → 1차 차단(불일치 report_text 숫자 0.4776) → 같은 세션 재작성(--resume, 요청 문구에 '보고서 값 0.4776') → 통과.
    - '재작성 후 통과(1회)', jsonl 원문에는 0.3976.
    - injected·note·동결 확인 필드가 맞고, 저장 파일과 같음.
    - 끝나면 검증기 자리 복구.
  - 첫 검증에서만 주입, 오류가 나도 복구.
  - 주입할 숫자가 없을 때 기록.
  - 실행 전 해시가 다르면 실행 안 함. 실행 중 바뀐 파일은 after_run에 기록.
  - 라벨 접두어 일치, score_eval 제외와 md 절, 영역 C n_runs 0.
  - 화면 3 '시연(주입)' 분류와 머리글.
  - 소스에 subprocess·정답 파일 없음.
- `tests/test_validate_report.py` 7개 추가:
  - base_note.
  - `--base` 사용과 `--base` 없을 때 예전 동작.
  - 없는 기록·잘못된 ID·원본 불통과면 거부.
  - 차단 안 되면 거부.
  - 저장소 차단 사례가 eval_A1로 다시 만들면 그대로 나옴(만든 시각 제외). 보관 사례 확인.
- `tests/test_app_agent_log.py`: 작업 2에 맞게 고쳤고, eval_A1 검증기 직접 해 보기와 보관 사례 재현을 더했다(4개 늘어남).
- 수정한 실패:
  - 시연 테스트에서 에이전트 원문을 `report_raw`에서 찾았다. `report_raw`는 해석에 실패했을 때만 채워진다.
  - jsonl 원문에서 찾도록 1회 고쳤다(스크립트 코드는 그대로).

`python -m pytest -q`: **368 passed** (347 + 21). 작업 뒤 `run_eval.py --check`: 동결 해시 일치.

## 2026-12-09 (17) 화면 2·3 표시 문구와 기록 개수 정리

시작 전 상태:
- 변경 없음. `run_eval.py --check`로 동결 해시 일치(10개)를 확인했다.
- `pytest -q`: 370 passed.

바꾸지 않은 것:
- 동결 대상 파일, 판정 로직, criteria.json, data/, runs/의 기록.
- 기록 안 에이전트 문장(보고서 본문, --reason).
- 앱의 표시 문구·레이아웃과 그 테스트, README·CLAUDE.md 설명만 고쳤다.

### 1. 화면 3 기록 개수
- 원인: 시연 기록(rewrite_demo)이 '개발 실행이 아닌 것'으로 세어져 평가 실행 10건으로 나왔다.
- 이제 `app_logic.run_count_text`가 세 종류를 따로 센다.
  - 표시: "개발 실행 4건 · 평가 실행 9건 · 시연(주입) 1건".
  - 0건인 종류도 표시한다.
- 안내 문구(`RUN_KIND_HELP`): 평가 실행(eval_*)과 시연(주입)(rewrite_demo_*, 채점에 넣지 않음)을 설명한다.

### 2. 불일치 설명 문장
- 화면 3의 세 곳(검증기 직접 해 보기, 시도별 검증 결과, 차단 시연 사례)이 모두 `mismatch_rows`를 거친다. 설명 칸은 이제 검증기 detail을 쓰지 않는다.
  - 대신 `mismatch_sentence`가 필드(kind, text_value, nearest_tool_value, tool)로 문장을 만든다.
  - 예: "보고서 숫자 0.4776: 도구 결과(used_values)에 같은 값이 없습니다. 가장 가까운 값은 0.4544(get_neighbor_trend)입니다."
- 종류별 문장:
  - report_number, used_value: 가장 가까운 값이 있는 경우와 없는 경우.
  - used_value: 숫자가 아님, 도구 미기재.
  - judgement: 다름, 대조 불가.
  - 모두 '항목 값: 설명' 형식이라 숫자 뒤에 조사가 붙지 않는다.
- 가장 가까운 값은 문장에서 소수 넷째 자리로 반올림한다(ROUND_HALF_UP, 자릿수가 그 이하면 그대로). 원래 값은 표의 '가장 가까운 도구 값(원래 값)' 칸에 그대로 둔다.
- 참고: 시연 기록의 1차 차단은 "가장 가까운 값은 6.0000(get_judgement)입니다."로 나온다. 원래 값은 5.999999999999007이다.

### 3. 차단 시연 사례의 본문 일부
- 사례 파일의 excerpt는 글자 수(값 앞 30자, 뒤 20자)로 자른 것이라 단어 중간에서 시작했다. 사례 파일은 고치지 않았다.
- 앱이 바탕 기록(`source_summary`, eval_A1 요약)의 report_json.report_text에서 offset 위치의 원래 값을 확인한 뒤, 바뀐 값이 든 줄을 줄 처음부터 끝까지 보인다.
  - 지금 사례의 줄은 200자라 자르지 않는다. "■ 지표별 근거: …"로 시작한다.
  - 줄이 `EXCERPT_MAX`(300자)보다 길면 값이 든 문장부터 앞뒤 문장을 붙인다. 문장 경계는 마침표·느낌표·물음표 뒤 공백 또는 줄바꿈이며, 숫자 안의 소수점은 경계가 아니다.
  - 한 문장도 300자보다 길면 공백에서 자른다. 잘린 쪽에는 '…'를 붙인다.
- 바뀐 값은 굵게 표시한다. markdown `**`는 '12.5%로'처럼 값 뒤에 한글이 붙으면 굵게 되지 않는 경우가 있어 쓰지 않았다.
  - 대신 `st.html`을 쓴다. 본문 전체는 HTML 이스케이프하고 값만 `<b>`로 감싼다.
- 바탕 기록을 읽지 못하거나 위치가 맞지 않을 때:
  - 사례 파일의 excerpt를 단어 경계까지 줄여 보인다.
  - '바탕 기록의 본문을 쓸 수 없어…' 안내를 붙인다.
- 정한 값: 300자 기준은 내가 정한 표시 값이다(판정 규칙 아님).

### 4. 화면 2 판정 표시
- 웨이퍼·두께·면저항 판정이 `st.metric`이었다. metric 값은 칸이 좁으면 말줄임으로 잘린다.
- 이제 테두리 칸(`decision_block`)에 세 줄로 보인다.
  - 라벨(작게).
  - 한국어 이름(subheader, 줄바꿈 허용).
  - 코드명(작게).
- 배지(판정, 사람 검토, 장비 경고)는 1:1:4 열 대신 가로 컨테이너(`horizontal=True, wrap=True`)에 둔다. 각 배지가 내용 폭을 갖고, 넘치면 다음 줄로 간다.
- '지표 B와 확정 기준' 표: '판정'은 한국어 이름, '판정 코드'는 코드다. 두 칸 모두 TextColumn width="medium"이다.
- 정한 것: 한국어 이름은 화면 1·배지와 같은 기존 `DECISION_KO`를 썼다. 예: hold_measurement → "측정 오류 의심 보류". 지시의 예 "측정 보류"로 바꾸지는 않았다(화면 1 분포표·필터·데모 버튼 문구와 맞추려고).

### 5. 문구 점검(이전 → 이후)
app_logic.py:
- REAL_LABEL "실데이터 기준 (Zenodo PVD AlCu, 5,208장)" → "실데이터 기준(Zenodo PVD AlCu, 5,208장)"
- SAMPLE_LABEL "규칙 로직 단위 테스트 (가상 샘플 200장, 실데이터 분포 반영)" → "규칙 로직 단위 테스트(가상 샘플 200장, 실데이터 분포 반영)"
- WHY_TEXT b_only "…한 점만 크게 튐 (일반 3σ로는 안 보임)" → "…한 점만 크게 튐(일반 3σ로는 안 보임)"
- 판정 사유(hold_missing) "결측 3점 (기준: 3점 이상이면 보류)" → "결측 3점(기준: 3점 이상이면 보류)" (S0013. (18)에서 예시 숫자 바로잡음)
- 판정 사유(hold_measurement) "최대 |z| 6.00 (위치 9) ≥ 4 이고, …" → "최대 |z| 6.00(위치 9) ≥ 4이고, …"
- 판정 사유(hold_borderline) "B 1.700 가 보류 구간 [1.658, 1.746] 안" → "B 1.700, 보류 구간 [1.658, 1.746] 안" (S0054 두께. (18)에서 예시 숫자 바로잡음)
- 판정 사유(normal, note 있음) "B 0.685 < 보류 하한 1.658 (결측 2점 포함 계산)" → "B 0.685 < 보류 하한 1.658, 결측 2점 포함 계산" (S0032 두께. (18)에서 예시 숫자 바로잡음)
- 사람이 확인할 입력값(anomaly) "… 87/400장 = 21.8% (실데이터 equipment_check_final)" → "… 87/400장 = 21.8%, 실데이터 equipment_check_final" (S0025 두께. (18)에서 예시 숫자 바로잡음)
- 불일치 표 열 "가장 가까운 도구 값" → "가장 가까운 도구 값(원래 값)"
- 불일치 설명: 검증기 detail(예: "report_text 의 '0.4776'가 used_values 의 어떤 값과도 맞지 않는다(…)") → 필드로 만든 문장(2번)

app.py:
- "웨이퍼별 판정 (200장, 가상 샘플)" → "웨이퍼별 판정(200장, 가상 샘플)"
- "**웨이퍼 판정 분포 (우리 규칙)**" → "**웨이퍼 판정 분포(우리 규칙)**"
- "**항목 × 시나리오 (통과 건수/실행 건수)**" → "**항목 × 시나리오(통과 건수/실행 건수)**"
- "**검증기 결과 (건수)**" → "**검증기 결과(건수)**"
- "실패 항목이 있는 실행 (n회)" → "실패 항목이 있는 실행(n회)"
- "get_judgement 판정 (호출 1)" → "get_judgement 판정(호출 1)"
- "보고서 본문 (편집 가능)" → "보고서 본문(편집 가능)"
- "차단: 불일치 n건. 자동 보고서 대신 "…"" → "차단: 불일치 n건. 자동 보고서 대신 이 문구가 전달됩니다. "…"" (끝나지 않은 문장)
- "규칙 일치 (지문: …)" → "규칙 일치(지문: …)"
- 화면 3 기록 개수 "개발 실행 n건, 평가 실행 m건. 평가 실행은 run_eval.py로 실행한 기록(eval_*)입니다." → "개발 실행 4건 · 평가 실행 9건 · 시연(주입) 1건. " + RUN_KIND_HELP

기준:
- 한글 낱말 뒤 괄호는 붙여 쓰고, 숫자 뒤 조사는 띄우지 않거나 문장을 바꿔 조사를 없앴다.
- 숫자·코드·기호 뒤의 괄호는 읽기 쉽게 띄어 둔 채로 두었다. 예: "0.3976 → 0.4776 (도구 …)", "|z| 4 (측정 오류 의심 기준)", "pvd_core.judge_wafer (통계 기준)", "시도 1 (첫 시도)".
- 문구 밖의 것: 화면 2의 "12/11 에이전트 연결 예정" 캡션은 내용이 지난 문구이지만 조사·띄어쓰기 문제가 아니라 그대로 두었다.

### 6. 테스트
- 고친 기존 테스트(표시가 바뀐 만큼만):
  - test_app.py: 화면 2 판정을 metric 대신 판정 칸(key)에서 읽는다. 라벨·한국어 이름·코드명 순서도 확인한다. '규칙 일치(지문: ' 문구도 고쳤다.
  - test_app_agent_log.py: 'get_judgement 판정(호출 1)' 문구를 고쳤다.
- 새 테스트 22개:
  - 기록 개수 4/9/1: 임시 폴더에 지금 기록 이름 14개를 만든다. 화면 캡션도 확인하고, 0건 종류 표시도 본다.
  - 불일치 문장:
    - 종류별 9가지 문장과 숫자 뒤 조사 정규식 검사(''가 ' 등).
    - 넷째 자리 반올림.
    - eval_A1 본문 변경 결과가 지시 형식과 같고 detail과 다르다.
    - 차단 사례 표·시연 기록 1차 차단 표의 설명 칸.
  - 본문 일부:
    - 차단 사례가 줄 처음("■ 지표별 근거: ")부터 줄 끝까지 나온다.
    - 긴 줄은 문장 경계에서, 긴 문장은 공백에서 자른다.
    - HTML 이스케이프.
    - 바탕 기록이 없을 때 사례 파일 excerpt를 단어 경계까지 줄인다.
    - 화면의 st.html에 `<b>0.4776</b>`.
  - 화면 2: 측정 오류 의심 웨이퍼의 판정 칸·배지·표(한국어 이름과 코드), 판정 사유 문장의 띄어쓰기(가상 샘플 200장 전체).
- AppTest는 표(dataframe)의 key를 주지 않아 표는 열 이름으로 찾았다. 새 테스트 3개가 처음에 key로 찾다가 실패해 1회 고쳤다.

### 7. 앱 실행 확인
- `streamlit run app.py`를 헤드리스로 띄웠다. 서버가 시작했고, `/_stcore/health` ok, `/` 200, 로그에 오류가 없었다.
- 같은 app.py를 AppTest로 실제 runs/에 대해 화면 1·2·3 순서로 실행했다.
  - 화면 2는 S0116·S0025·S0119를 골라 보았다.
  - 화면 3은 기록 14개를 모두 골라 보았다.
  - 예외 없음. 화면 3 캡션은 "개발 실행 4건 · 평가 실행 9건 · 시연(주입) 1건".

`python -m pytest -q`: **392 passed** (370 + 22). 작업 뒤 `run_eval.py --check`: 동결 해시 일치.

## 2026-12-09 (18) 결측 기준 표시, 지난 예정 문구

시작 전 상태:
- 변경 없음. `run_eval.py --check`로 동결 해시 일치(10개)를 확인했다.
- `pytest -q`: 392 passed.

바꾸지 않은 것:
- 동결 대상 파일, pvd_core(사유 문장·RULES·상수), criteria.json, data/, runs/.
- 규칙 지문은 5367eb1e5370 그대로다.

### 1. 결측 기준 숫자
원인:
- 화면 문구는 처음부터 맞았다. 사유 문장은 앱 쪽(`app_logic.metric_reason`)에서 만들고, 기준 숫자를 `pc.JUDGE_MISSING_HOLD`(= 3)에서 읽는다. 실제 화면 문장(S0013): "결측 3점(기준: 3점 이상이면 보류)".
- "기준: 4점 이상이면 보류"는 내가 (17) 작업 기록과 보고에 예시를 손으로 쓰면서 넣은 틀린 숫자였다(|z| 4와 혼동). pvd_core 사유 문장·RULES 문구에는 이 문장이 없다. 그래서 멈출 조건에 해당하지 않는다.
- (17)의 문구 목록에서 내가 지어낸 예시 숫자를 실제 화면 값으로 바로잡았다.
  - 결측 3점/기준 3점(S0013).
  - B 1.700, 보류 구간 [1.658, 1.746](S0054 두께).
  - 결측 2점 포함 계산(S0032 두께).
  - P95 초과 비율 87/400장 = 21.8%(S0025 두께).
  - 측정 오류 예시(|z| 6.00, 위치 9, 기준 4)는 S0116의 실제 값이라 그대로 두었다.

화면 규칙 숫자 점검:
- 코드에 직접 쓴 규칙 숫자 두 곳을 상수에서 읽게 고쳤다.
  - 화면 2 "**17점 위치별 z값**" → `pc.N_POINTS`.
  - 화면 2 이상 웨이퍼의 '해당 장비의 P95 초과 비율'(제목·항목) → `pc.EQF_WARN_QUANTILE`. 표기는 `app_logic.EQUIP_WARN_P`가 맡는다.
- |z| 4: 사유 문장·그래프 기준선·설명이 이미 `pc.JUDGE_Z_OUTLIER`에서 읽고 있었다.
- 3σ 표기는 고치지 않았다. 직접 쓴 문구지만 테스트가 상수와 같은지 검사한다.
  - '일반 3σ', '평균 + 3×표준편차'는 `pc.ALERT_SIGMA_K`와 비교한다.
  - '로그 3σ UCL'은 `pc.SIGMA_K`와 비교한다.

테스트(tests/test_app.py) 3개:
- `test_rule_numbers_on_screen_match_pvd_core`: 화면 1과 화면 2(결측·측정 오류 의심·기준 초과 데모 웨이퍼)의 문구, 표 머리글, metric에서 규칙 숫자를 정규식으로 꺼낸다. 각각 한 번 이상 나오고 pvd_core 상수와 같은지 본다.
  - 결측 3점: JUDGE_MISSING_HOLD.
  - |z| 4: JUDGE_Z_OUTLIER(사유 문장과 그래프 설명).
  - 17점: N_POINTS.
  - P95: EQF_WARN_QUANTILE×100.
  - 일반 3σ와 3×표준편차: ALERT_SIGMA_K.
  - 로그 3σ: SIGMA_K.
- `test_missing_reason_reads_constant`: 결측 사유 문장이 상수를 읽는지 본다. 상수를 99로 바꾸면 문장도 99가 된다.
- `test_no_outdated_plan_wording`: 3번 항목의 테스트다.

### 2. '판정 사유(경계)' 예시 "B 1.623"
- 데이터에서 나온 값이 아니다. (17) 작업 기록과 보고의 문구 목록에 예시로 지어 쓴 숫자다. 테스트 주석의 정규식 예시에도 같은 숫자를 썼는데, 실제 값 1.700으로 바꿨다.
- 가상 샘플 200장 중 B가 1.623인 웨이퍼는 없다.
- 실제 화면의 경계 보류 웨이퍼(B는 화면 표기 3자리, 괄호 안은 원래 값):
  - 두께, 보류 구간 [1.658, 1.746](1.6578940694390965, 1.7457240593006131): S0054 B 1.700(1.6998462386767574, '경계' 데모 버튼이 여는 웨이퍼), S0119 B 1.734, S0140 B 1.703.
  - 면저항, 보류 구간 [1.539, 1.619](1.5392709553934159, 1.6186735972062718): S0091 B 1.606, S0150 B 1.546, S0168 B 1.571.

### 3. 지난 '예정' 문구
- 화면 2 보고서 초안 칸 아래 "12/11 에이전트 연결 예정" → "이 화면에는 보고서 초안을 표시하지 않습니다. 에이전트 조사 기록은 화면 3에서 볼 수 있습니다." (`app_logic.REPORT_DRAFT_NOTE`)
- app.py·app_logic.py 전체에서 다른 '예정' 문구는 없었다.
- README 화면 2 설명의 "보고서 초안 자리(12/11 연결 예정)"도 같은 뜻으로 고쳤다.
- 고치지 않은 것('예정' 문구가 아님):
  - 사이드바의 "LLM 미연결". 앱이 LLM을 부르지 않는다는 뜻이라 지금도 맞다.
  - README 제목 "데모 앱(스켈레톤, LLM 미연결)"과 app.py 모듈 설명의 "스켈레톤 앱".

`python -m pytest -q`: **395 passed** (392 + 3). 작업 뒤 `run_eval.py --check`: 동결 해시 일치. app.py를 AppTest로 실제 runs/에 대해 화면 1~3을 돌려 보았고 예외는 없었다.

## 2026-12-09 (19) 화면 1~3 배치와 가독성 개선

시작 전 상태:
- `git status --short` 출력 없음(커밋할 변경 없음).
- `run_eval.py --check`: "동결 해시 일치: 10개 파일".
- `pytest -q`: 395 passed.

바꾸지 않은 것:
- 동결 대상 파일, 판정 로직(pvd_core), criteria.json, data/, runs/ 기록, 기록 안의 에이전트 문장(보고서 본문, --reason).
- 표시하는 정보의 종류와 숫자. 판정 한국어 이름은 기존 `DECISION_KO` 그대로다.

### 1. 화면 1
- 영역 A·B·C마다 맨 위에 핵심 숫자 하나(테두리 metric)를 두고 옆에 영역 설명, 세부 metric·표는 아래에 둔다. 값은 배치 변경 전 화면 값과 같다.
  - A: "우리 규칙: 사람에게 감 33장".
  - B: "보류 대상 → 보류 판정 16/16건 일치".
  - C: "실행 9회". 전에는 캡션 맨 앞("실행 9회 · 채점 …")에 있던 숫자다. 캡션은 이제 "채점 2026-12-09 15:09:23 · 평가 대상 동결 2026-12-09 14:34:05, …"로 시작한다.
- 200/200은 넣지 않았다. 지금 화면에 없는 숫자이고, 케이스별 결과(165/165, 10/10, 6/6, 4/4, 4/4, 3/3, 3/3, 5/5건 일치)를 더해야 나오는 새 계산이다. 영역 B의 핵심 숫자는 화면에 이미 있던 16/16건 일치를 썼다.
- 문구는 바꾸지 않았다. 데모 버튼 4개, 필터 체크박스 2개, 영역 C 검증기 결과 metric 3개는 가로 컨테이너(넘치면 다음 줄)로 옮겼다.

### 2. 화면 2
- 맨 위 판정은 색 배지 하나로 크게 보인다(한국어 이름 + 사람 확인 지점). H 번호가 있으면 번호만, 없으면 문구 전체를 쓴다. 코드명은 아래에 작게 둔다. 데모 웨이퍼 4장의 실제 표시:
  - S0016 "측정 오류 의심 보류 · H4".
  - S0014 "이상(자동 경보) · H2, H3".
  - S0054 "경계 보류 · 담당자 이상 여부 판단".
  - S0013 "결측 보류 · 재측정 여부 판단".
- 맨 위 배지가 판정을 보이므로 배지 줄에 따로 있던 웨이퍼 판정 배지는 뺐다. '사람 검토 대상'·'장비 경고 대상' 배지는 그대로다.
- 두께·면저항 판정은 카드 두 개로 나란히 둔다(한국어 이름, 코드명 작게).
- 판정 사유·사람 확인 지점, 사람이 확인할 입력값은 카드 두 개로 나눴다.
- 기준값·보류 구간 표는 펼쳐 보기 "지표 B와 확정 기준, 보류 구간" 안에 넣었다.

### 3. 화면 3
- 맨 위 요약 카드 4개. 기본 기록 eval_A1의 실제 표시:
  - 판정 유지 "같음".
  - 검증 결과 "1차 통과"(시도 1회).
  - 검토 우선순위 "높음(먼저 검토)".
  - 도구 호출 수 "6회".
- 판정 유지 근거는 카드 아래 한 줄 캡션이다: "판정 유지: get_judgement 판정(호출 1) hold_measurement · 보고서 판정 hold_measurement". 처음에는 카드 안에 두었는데, 1024 폭(사이드바 열림)에서 카드 폭이 129px이라 "hold_measurement"가 단어 중간에서 끊겨 옮겼다.
- 그 아래 '기록 재생' 배지, 실행 시각 등 머리글, 안내 문구는 지금처럼 작게 둔다.
- 도구 호출: 넓은 표를 번호 단계 목록으로 바꿨다. 단계마다 도구 이름, 고른 이유 전체(st.text, 줄바꿈), 결과 요약 한 줄이 있고, 원본 JSON은 단계별 펼쳐 보기 안에 있다.
- 최종 보고서:
  - findings | 원인 후보·인용은 그대로 둔다. 검토 우선순위는 카드로 옮겼다.
  - 본문은 `app_logic.report_sections`로 ■마다 소제목과 내용으로 나눈다. 소제목은 ■ 뒤 첫 줄에서 공백이나 줄 끝이 뒤따르는 첫 콜론 앞 구절이고, 60자를 넘으면 소제목 없이 둔다. 14:46, https:// 같은 콜론은 소제목 끝으로 보지 않는다.
  - runs/ 기록 14개를 모두 나눠 보았다. 원문 글자(공백 제외)가 그대로 복원됐고, 소제목 없는 절은 0개였다.
  - '원문 그대로 보기' 펼침을 둔다.
- '검증기 직접 해 보기'와 '차단 시연 사례'는 탭 두 개로 나눴다.
- 배지 색을 통일했다: 기록 재생 파랑, 지금 실행 주황, 시연(주입)·의도적 시연 보라, 통과 초록, 차단 빨강. 검증 결과 카드는 통과면 초록, 최종 차단이면 빨강, 기록 없음이면 회색이다.
- 기록 건수 캡션 수정: 원문은 "(eval_*)" … "(rewrite_demo_*)"다. 마크다운이 `_*` 사이를 기울임으로 바꾸고 `*`를 지웠다. 이 캡션은 (17)에서 넣은 것이다. `md_escape`로 이스케이프했다.
- 브라우저에서 확인한 결과, 화면 3 기본 기록에는 이제 기울임(`<em>`)이 없다.
- AppTest로 화면 3 기록 14개를 모두 그려 이스케이프되지 않은 `_`·`*`를 찾았다. 결과는 0건이다.
- 화면 1 캡션의 "hold_*"는 짝이 없어 글자 그대로 보인다(브라우저에서 `<em>` 없음). 그래서 그대로 두었다.

### 4. 사이드바
- "LLM 미연결" → "판정: pvd_core.judge_wafer (통계 기준). 배포 앱은 LLM을 직접 부르지 않습니다. 에이전트 조사는 로컬 실행 기록을 재생합니다(화면 3)." (`app_logic.SIDEBAR_NOTE`)
- README의 데모 앱 제목도 같은 뜻으로 바꿨다.

### 5. 보이는 숫자 비교(배치 변경 전후)
- 이전 커밋(ee29fa6) 트리와 지금 코드를 AppTest로 같은 23개 상태에서 그렸다. 상태는 화면 1, 화면 2 웨이퍼 8장, 화면 3 기록 14개다. 각 상태에서 보이는 글자의 숫자를 모아 비교했다.
- 모든 상태에서 빠진 숫자와 새 숫자는 없었다.
- 나온 횟수가 준 숫자는 화면 3 네 상태에서만 나왔다. 113355와 eval_A1은 '0', eval_B2는 '2', eval_C2는 '5'·'6'이다.
- 요소별로 세어 보니, 줄어든 횟수는 없앤 도구 호출 표의 행 번호 칸(df-idx)에서 나온 것이었다. 순서·결과 요약 칸의 숫자는 단계 제목과 캡션으로 옮겨 그대로 보인다.
  - eval_C2 '5': 전에는 표 칸 5, 행 번호 1이었고, 지금은 캡션 2, 단계 제목 1, 고른 이유 글 2다.
  - eval_B2 '2': 전에는 표 칸 3, 행 번호 1, metric 1, 캡션 1이었고, 지금은 캡션 4, 단계 제목 1이다.
  - 113355·eval_A1 '0': 행 번호 3에서 2로 줄었고, 원본 JSON은 같다.

### 6. 화면 폭 확인(헤드리스 Chrome, CDP)
- `streamlit run app.py`를 헤드리스로 띄웠다. `/_stcore/health` 200, `/` 200, 로그에 오류 없음.
- 헤드리스 Chrome으로 화면 1, 화면 2(측정 오류 의심 데모 S0016), 화면 3(기본 기록)을 390·768·1024·1280 폭에서 그렸다. 1024·1280은 사이드바가 열린 상태다.
- 모든 폭에서 문서 가로 넘침이 없었다.
- 390 폭에서는 카드가 세로로 쌓였다(모두 x=16, 폭 358).
  - 화면 2: 판정 배지·두께·면저항·사유·입력값 카드.
  - 화면 3: 요약 카드 4개.
- 잘림 검사: 표·차트·JSON 밖의 요소 가운데 scrollWidth > clientWidth이면서 overflow가 숨김·스크롤이거나 text-overflow가 ellipsis인 것을 찾았다.
  - 변경 전 코드(같은 검사, 같은 폭):
    - 1024 폭: 데모 버튼 "측정 오류 의심 (S0016)", "사람 검토 대상만", "재작성 후 통과", "원래대로"가 잘렸다.
    - 화면 3 머리글 값:
      - 390 폭: 실행 ID.
      - 768·1024 폭: 실행 시각, 소요 시간, 실행 ID, hold_measurement(2곳).
      - 1280 폭: 실행 시각, 소요 시간, 실행 ID.
  - 첫 배치안: 1024 폭에서 핵심 숫자 "16/16건 일치"가 1/3 칸이라 잘렸다. 핵심 숫자 칸을 반반으로 바꾸고, 버튼·체크박스·작은 metric 줄을 가로 컨테이너(넘치면 다음 줄)로 바꿨다.
  - 최종: 네 폭, 세 화면 모두 잘린 글 0건. 체크박스의 숨은 입력 칸(글자 없음)은 셈에서 뺐다.
- 화면 1의 표(예: '왜 바뀌었나'의 설명 칸)는 390 폭에서 표 안 가로 스크롤로 보인다. 변경 전과 같다.

### 7. 테스트
- `tests/test_app_layout.py`를 새로 추가했다(18개).
  - 화면 1 영역 A·B: metric 순서·값과 표 숫자가 배치 변경 전 출력값과 같은지 본다.
    - metric: 33장, 41장, 0.63%, 16/16건 일치, 0건.
    - 판정 분포: 0, 2, 31, 0, 5175.
    - 교차표: 5, 36 / 28, 5139.
    - 왜 바뀌었나: 36, 5, 28.
    - 케이스별 결과 8줄. 분모의 합은 200이고, 200/200이라는 글은 화면에 없다.
  - 화면 1 영역 C: runs/eval_scores.json 값과 화면 값이 같은지 본다. 채점 시각이 2026-12-09 15:09:23인 동안은 고정값(실행 9회, 1차 통과 9건, 재작성 후 통과 0건, 최종 차단 0건, 항목표)도 본다.
  - 화면 2 데모 웨이퍼 4장: 맨 위 배지, 두께·면저항 카드, 사유·입력값 카드 글이 배치 변경 전과 같은 문장인지, 기준값 표가 펼쳐 보기 안에 있는지 본다.
  - `verdict_text`, `checkpoint_short`, `md_escape`.
  - `report_sections`: 고정 기록 4개에서 원문 보존, eval_A1 소제목 8개, 경계 사례.
  - 화면 3: 보고서 본문 표시와 원문 펼침, 배지 색, 시도별 결과 제목.
  - 사이드바 문구.
- 기존 테스트를 고쳤다.
  - `tests/test_app.py`: 화면 2 판정 칸 읽는 방식과 기준값 표 위치.
  - `tests/test_app_agent_log.py`: 요약 카드 4개와 판정 유지 캡션, 단계 목록, 탭, 기록 건수 캡션 이스케이프.
  - `tests/test_app_area_c.py`: 영역 C 핵심 숫자 "4회"(테스트용 manifest).
- 실패와 수정:
  - 배치를 바꾼 직후 기존 화면 테스트 8개가 옛 구조(metric, 소제목, 표)를 읽어 실패했다. 테스트의 화면 읽는 방식을 한 번 고쳐 통과했다.
  - 새 테스트 1개는 `checkpoint_short`가 H 뒤 한 자리 숫자만 잡아 실패했다(정규식 `H\d` → `H\d+`). 1회 고쳐 통과했다.

`python -m pytest -q`: **413 passed** (395 + 18). 작업 뒤 `run_eval.py --check`: 동결 해시 일치(10개 파일).

## 2026-12-10 (20) 화면 1 핵심 숫자 문구

시작 전 상태:
- `git status --short` 출력 없음.
- `run_eval.py --check`: "동결 해시 일치: 10개 파일".
- `pytest -q`: 413 passed.

바꾸지 않은 것:
- 동결 대상 파일, 판정 로직, criteria.json, data/, runs/.
- 영역 A 교차표의 열 이름 "우리 규칙: 사람에게 감"은 핵심 숫자 문구가 아니라서 그대로 두었다.

### 1. 바뀐 문구(이전 → 이후, 화면 출력)
- 영역 A 핵심 숫자: "우리 규칙: 사람에게 감 33장" → "우리 규칙: 사람 검토 33장".
- 영역 B 핵심 숫자: "보류 대상 → 보류 판정 16/16건 일치" → "규칙 로직 단위 테스트 200/200건 일치".
- 기존 "보류 대상 → 보류 판정 16/16건 일치"는 핵심 숫자 바로 아래 세부 줄로 옮겼다. 그 옆에 "보류 대상을 anomaly로 판정 0건"을 나란히 둔다.

### 2. 합계 계산
- `app_logic.sample_scorecard`가 케이스별 표를 만들 때 쓰는 건수(k/n)를 `case_counts`로 같이 돌려주고, 그 합을 `total_matched`, `total_n`, `total_text`로 돌려준다. 판정을 다시 세지 않는다.
- 실제 표의 케이스별 결과: 165/165, 10/10, 6/6, 4/4, 4/4, 3/3, 3/3, 5/5건 일치. 합계는 200/200건 일치다.

### 3. 화면 폭
- 헤드리스 Chrome으로 390·768·900·1024·1280 폭을 확인했다. 900 폭은 이번에 처음 넣었다.
- 900 폭(사이드바 열림)에서 "200/200건 일치"가 잘렸다. 글 폭은 227px, 칸 폭은 180px이었다.
- metric 값은 기본이 한 줄이고 넘치면 말줄임이다. 그래서 핵심 숫자 칸(`st-key-keynum_*`) 안의 metric 값만 띄어쓰기에서 줄바꿈되게 스타일을 넣었다(`word-break: keep-all`, 단어 중간은 끊지 않음).
- 다시 확인한 결과, 다섯 폭과 세 화면 모두 잘린 글이 0건이고 가로 넘침도 없다. 900 폭에서는 "200/200건 / 일치" 두 줄로 보인다.

### 4. 테스트
- `tests/test_app_layout.py`:
  - 영역 A·B metric 기대값을 화면 출력으로 바꿨다: 우리 규칙: 사람 검토 33장, 규칙 로직 단위 테스트 200/200건 일치, 보류 대상 → 보류 판정 16/16건 일치.
  - 테스트 1개를 추가했다(`test_page1_area_b_total_is_sum_of_per_case_counts`). 화면 표의 케이스별 결과 k/n을 더한 값이 핵심 숫자와 같은지, `case_counts`가 표의 결과 칸과 같은지, 분모 합이 가상 샘플 장수와 같은지, 세부 줄이 핵심 숫자 바로 다음인지 본다.
- 화면 1~3을 AppTest로 실제 runs/에 대해 그렸다. 예외 없음(화면 3 기록 14개 모두 선택).
- `streamlit run app.py`: `/_stcore/health` 200, `/` 200, 로그 오류 0줄.

`python -m pytest -q`: **414 passed** (413 + 1). 작업 뒤 `run_eval.py --check`: 동결 해시 일치(10개 파일).

## 2026-12-10 (21) 영역 A 교차표 이름 통일

- 앱 코드의 "사람에게 감"은 `app_logic.real_scorecard`의 교차표 열 이름 한 곳뿐이었다. 행 이름("일반 3σ 경보 O", "일반 3σ 경보 X")에는 없었다.
- 바뀐 이름(이전 → 이후, 화면 출력): 교차표 열 "우리 규칙: 사람에게 감" → "우리 규칙: 사람 검토".
- 숫자는 그대로다. 화면 교차표는 일반 3σ 경보 O 5, 36 / 일반 3σ 경보 X 28, 5139다.
- 다른 문구는 바꾸지 않았다. 영역 A 설명의 "사람에게 넘긴 건은"은 '사람에게 감'이 아니라서 그대로 두었다.
- 테스트(`tests/test_app_layout.py`) 5개를 추가했다.
  - app.py와 app_logic.py에 "사람에게 감"이 없는지 본다.
  - 화면 1~3에 그려진 모든 글자(요소 글, 표 열·행 이름·칸, 사이드바)에 "사람에게 감"이 없는지 본다.
  - 기존 화면 1 테스트에는 교차표 열·행 이름 확인을 더했다.
- 실패와 수정: 새 화면 테스트 1개가 화면 2 표 칸의 float를 글자로 합치다가 실패했다(TypeError). 테스트 코드에서 칸마다 `str()`로 바꿔 1회 고쳐 통과했다.
- 화면 1~3을 AppTest로 실제 runs/에 대해 그렸다. 예외 없음(화면 3 기록 14개 모두 선택).

`python -m pytest -q`: **419 passed** (414 + 5). `run_eval.py --check`: 동결 해시 일치(10개 파일).

## 2026-12-10 (22) 화면 1 지표 설명 정리, 화면 2 기록 안내

시작 전 상태:
- `git status --short` 출력 없음.
- `run_eval.py --check`: "동결 해시 일치: 10개 파일".
- `pytest -q`: 419 passed.

바꾸지 않은 것:
- 판정 로직, 계산, 동결 대상 파일, criteria.json, data/, runs/.
- 화면 1 데모 버튼 동작(`go_detail`).

### 1. 화면 1 영역 A 설명(이전 → 이후, 화면 출력)
- 이전(캡션 한 개): "사람 검토 비율 = 사람 검토 대상(anomaly + hold_*) 33장 ÷ 전체 5,208장. 일반 3σ 경보 = 두께(25장) 또는 면저항(33장) 지표 B가 학습 구간 평균 + 3×표준편차를 넘은 웨이퍼. 전수 확인 대비 검토 대상 비율이며 실제 업무시간 측정값이 아님."
- 이후(세 줄로 나눔):
  - '일반 3σ 경보 41장' 카드 바로 아래: "두께(25장)나 면저항(33장) 중 하나라도 '학습 구간 평균 + 3×표준편차'를 넘은 웨이퍼(겹치는 웨이퍼는 한 번만 셈)"
  - '사람 검토 비율 0.63%' 카드 바로 아래: "사람 검토 대상 33장(이상 + 보류) ÷ 전체 5,208장"
  - 두 카드 아래 별도 한 줄: "모든 웨이퍼를 사람이 확인할 때와 비교한 검토 대상 비율이며, 실제 업무 시간을 잰 값은 아닙니다."
- 숫자는 코드에 새로 적지 않았다.
  - 25·33·33·5,208은 `real_scorecard`(criteria.json)에서 읽는다(`app_logic.alert_note`, `review_ratio_note`).
  - 3은 `pc.ALERT_SIGMA_K`에서 읽는다.
  - 41장과 0.63%는 기존 카드 값 그대로다.
- 코드명(anomaly, hold_*)은 '이상', '보류'로 바꿨다.
- 쓰지 않게 된 `real_scorecard`의 `triage_note` 필드는 뺐다(표시용, 계산 아님).

합집합 확인:
- criteria.json에는 웨이퍼별 표시가 없다. 그래서 테스트가 data/ 실데이터를 읽기만 해서 확인한다.
  - md5가 criteria.json 기록과 같을 때만 돈다.
  - profile_data와 같은 함수(`train_window`, `compute_metric`)로 지표 B를 만든다.
  - criteria.json의 지표별 한계(`limit`)를 넘은 웨이퍼를 센다.
- 결과:
  - 두께 25장, 면저항 33장.
  - 합집합 41장 = 화면의 '일반 3σ 경보 41장'.
  - 두 지표 모두 넘은 웨이퍼 17장(25 + 33 − 41).
- 이 테스트는 건너뛰지 않고 실행돼 통과했다.

### 2. 화면 2
- 없앤 것: '**보고서 초안**' 제목, 빈 보고서 초안 칸, "이 화면에는 보고서 초안을 표시하지 않습니다. 에이전트 조사 기록은 화면 3에서 볼 수 있습니다." 안내(`REPORT_DRAFT_NOTE` 상수도 삭제).
- 웨이퍼 상세 맨 아래('채점용 정답' 펼침 다음)에 안내를 둔다. 그 웨이퍼의 기록이 runs/에 있을 때만 보인다.
  - 문구: "이 웨이퍼의 에이전트 조사 기록이 있습니다(N건). 화면 3에서 볼 수 있습니다."
  - 버튼: "화면 3에서 이 웨이퍼 기록 보기".
  - 기록이 없는 웨이퍼에서는 아무것도 보이지 않는다.
- 기록 수는 `app_logic.runs_by_wafer`가 세고, 기록은 개발·평가·시연 summary의 `wafer_id`로 고른다. 읽지 못한 파일은 건너뛴다.
- 버튼은 화면 1 데모 버튼과 같은 방식이다. `on_click`의 `go_agent`가 세션 상태 `page`와 `agent_run`을 넣는다.
- 미리 고르는 기록(`preferred_run`): 기본 기록(eval_A1)이 있으면 그것, 없으면 첫 평가 실행, 없으면 첫 기록이다.
- 화면 3 기록 선택 상자는 `index=` 대신 세션 상태로 기본값을 넣게 바꿨다. 화면 2의 `wafer`와 같은 방식이고, 화면 2 버튼이 고른 기록을 그대로 쓰기 위해서다. 기본 선택(eval_A1)은 같다.
- 실제 runs/(기록 14개)로 화면 2 웨이퍼 200장을 모두 그렸다. 안내가 보인 웨이퍼:
  - S0116 8건(개발 4, 평가 3, 시연 1): 버튼을 누르면 화면 3에서 agent_eval_A1_20261209-144629가 선택된다.
  - S0025 3건(평가 3): 버튼을 누르면 agent_eval_B1_20261209-144815가 선택된다.
  - S0119 3건(평가 3): 버튼을 누르면 agent_eval_C1_20261209-145021이 선택된다.
  - 나머지 197장에는 안내가 없다.

### 3. 테스트
- `tests/test_app.py`: `test_no_outdated_plan_wording`을 고쳤다. 화면 2에 보고서 초안 칸·문구가 없고 `REPORT_DRAFT_NOTE`도 없는지 본다.
- `tests/test_app_layout.py`에 9개를 추가했다.
  - 영역 A: 카드별 열 안의 설명 문구, 별도 안내 위치, 코드명 없음, 숫자를 real_scorecard에서 읽는지.
  - 실데이터 합집합 41.
  - `runs_by_wafer`(읽지 못한 파일 건너뜀), `preferred_run` 순서.
  - 화면 2 S0116·S0025·S0119 안내와 버튼 이동, S0016 안내 없음. 고정 기록만 복사한 임시 runs라 기록 수는 4, 1, 1이다.
  - 데모 버튼이 그대로 화면 2로 가는지.
- 실패: 없음.

### 4. 앱 실행 확인
- `streamlit run app.py`: health 200, `/` 200, 로그 오류 0줄.
- 헤드리스 Chrome으로 390·768·900·1024·1280 폭에서 화면 1~3을 그렸다. 잘린 글 0건, 가로 넘침 없음.
- 브라우저에서 다음 흐름을 확인했다. 예외 요소는 0개였다.
  - 데모 버튼으로 S0016에 가면 안내가 없고, '보고서 초안' 글자도 없다.
  - 웨이퍼를 S0016에서 S0025로 바꾸면 "(3건)" 안내가 보인다.
  - 버튼을 누르면 화면 3이 열리고 "실행 ID agent_eval_B1_20261209-144815 · 평가 실행 · 웨이퍼 S0025(가상 샘플)"이 보인다.
- 같은 흐름을 S0116("(8건)")으로도 해 보았다. 화면 3에서 agent_eval_A1_20261209-144629가 보였다.

`python -m pytest -q`: **428 passed** (419 + 9). `run_eval.py --check`: 동결 해시 일치(10개 파일).

## 2026-12-10 (23) CLAUDE.md 현재 상태(인계) 절

시작 전 상태:
- `git status --short` 출력 없음.
- `run_eval.py --check`: "동결 해시 일치: 10개 파일".
- `pytest -q`: 428 passed.

한 일:
- CLAUDE.md 끝에 '현재 상태(인계)' 절을 새로 썼다. 새 세션이 CLAUDE.md만 읽고 이어갈 수 있게 하려는 것이다.
- 소제목: 커밋과 push, 테스트와 동결, 실데이터 판정 결과, 고정 평가 9회, 앱, 지킬 규칙(인계 요약), 남은 일, 새 세션 첫 지시문.
- 이미 CLAUDE.md에 있는 명령·구조·규칙은 다시 쓰지 않고 해당 절을 가리켰다.

숫자를 옮긴 곳:
- git log·status: `git log --oneline -5`, `git status -sb`("ahead 1").
- pytest·동결: pytest 출력, `run_eval.py --check`, `agent/FROZEN.json`.
- 실데이터·9회 평가: `outputs/criteria.json`, `runs/eval_scores.md`.
- 주입 시연: `runs/agent_rewrite_demo_A_20261209-154718_summary.json`.
- 화면 수치: 앱을 AppTest로 그린 화면 1 출력, `app_logic.runs_by_wafer`·`list_runs` 출력(기록 14개, S0116 8건, S0025 3건, S0119 3건).

확인하지 못한 것:
- 배포 주소는 저장소, WORKLOG, 커밋 메시지에서 찾지 못해 "확인하지 않음"으로 적었다. 사람이 채워야 한다.
- 규칙 지문 불일치 화면의 캡처 방법은 정하지 않았다. 앱은 criteria.json 경로가 고정이고, 이 화면은 테스트(`test_rule_mismatch_in_app`)에서 임시 사본으로만 만든다.

바꾼 파일: CLAUDE.md, WORKLOG.md만. 코드·기록·동결 파일은 그대로다.

배포 주소는 e8b737e에서 채움.

## 2026-12-10 (24) 규칙 지문 불일치 시연(사이드바 버튼)

시작 전 상태:
- `git status`: "nothing to commit, working tree clean". 시작 커밋 `e8b737e`.
- `run_eval.py --check`: "동결 해시 일치: 10개 파일".
- `pytest -q`: 428 passed.

작업 범위:
- 처음 받은 지시에는 화면 요소 세 가지가 있었다(규칙 지문 불일치 시연, 분석 근거 화면, 화면 2의 실데이터 웨이퍼 보기). 사수 결정으로 앱에는 규칙 지문 불일치 시연만 넣는다.
- 범위가 바뀐 시점에는 0단계(금지어 '정밀도', 위 (23)의 한 줄)만 커밋 전 상태로 해 둔 상태였다. 둘 다 새 범위에 있어 그대로 커밋했다(`c753b72`).
- 분석 근거 화면과 실데이터 웨이퍼 보기는 시작하지 않았다. `scripts/make_app_view_data.py`, `outputs/app_evidence.json`, `outputs/app_real_wafers.csv`는 만들지 않았고, 되돌릴 커밋도 없다.

바꾸지 않은 것: 동결 파일 10개, pvd_core.py, outputs/criteria.json, samples/, runs/, data/, 판정 규칙, 기존 화면의 숫자. claude 실행과 push는 하지 않았다.

### 1. 0단계(`c753b72`)
- 금지어 테스트에 '정밀도'를 더했다. 대상은 `tests/test_app.py`(영역 A·B 문구), `tests/test_app_area_c.py`·`tests/test_app_agent_log.py`(`BANNED`), `tests/test_eval.py`(`WORDS_NOT_USED`, 채점 출력)다.
- 위 (23) 아래에 "배포 주소는 e8b737e에서 채움." 한 줄을 더했다.
- 관련 테스트 파일 4개: 106 passed.

### 2. 시연 기능
- 사이드바 맨 아래(출처 문구 다음, 구분선 아래)에 버튼을 하나 둔다.
  - 꺼져 있으면 '규칙 지문 불일치 시연', 켜져 있으면 '원래대로'가 보인다. 그 아래 안내 한 줄이 있다(`RULE_DEMO_HELP`).
  - 켜짐 여부는 세션 상태 `rule_demo`다. 기본은 꺼짐이고, 새로고침하면 새 세션이라 꺼진다.
  - 새 화면이나 메뉴는 없다. 화면 선택은 화면 1~3 그대로다.
- 켜면 `app_logic.rule_demo_criteria`가 criteria를 `copy.deepcopy`한 메모리 사본에서 `rule_fingerprint.value`만 `000000000000`(`RULE_DEMO_FINGERPRINT`)으로 바꾼다. 그 사본으로 `al.judge_all`을 부른다.
- 판정 중단 화면은 기존 것을 그대로 쓴다(새로 만들지 않음). 켜져 있는 동안 화면 맨 위 컨테이너 `rule_demo_banner`에 보라색 배지 "규칙 지문 불일치 시연"과 "시연: 메모리 사본의 지문을 일부러 바꿨습니다. 실제 기준 파일은 그대로입니다"가 보인다.
- 기존 판정 중단 화면의 지문 안내는 그대로 두었다. 그래서 켠 뒤에는 "기준 파일 지문: 000000000000 / 현재 코드 지문: 5367eb1e5370"이 보인다. 앞의 값은 메모리 사본의 값이고, 파일의 지문은 그대로다.

### 3. 12/11 사수 보고용 확인 1~4
테스트는 `tests/test_app_rule_demo.py`(11개)에 남겼다. 아래 숫자는 AppTest로 앱을 켜기 전·켠 뒤·끈 뒤로 그린 출력에서 옮겼다(실제 runs/를 읽기만 함).

1. sha256(동결 파일 10개 + outputs/criteria.json, 11개 파일)
   - 켜기 전, 켠 직후, 끈 뒤 세 번 모두 같았다(`True`). 테스트에서는 켠 뒤 화면 2를 다녀온 다음에 잰다.
   - FROZEN.json과 다른 파일은 켜기 전과 끈 뒤 모두 없었다(`[]`).
   - criteria.json sha256: `7438570759882811ea11937d0d95739d49dec10c51ad9eed463b51551cbeb47c`.
   - 테스트: `test_check1_hashes_unchanged_before_on_off` 통과.
2. 켠 뒤
   - 화면 1 표 200장. 웨이퍼 판정 `{'hold_rule_mismatch': 200}`, 두께 `{'hold_rule_mismatch': 200}`, 면저항 `{'hold_rule_mismatch': 200}`. normal·anomaly는 0장이다.
   - 오류 표시: "판정 규칙과 기준 파일이 일치하지 않아 판정을 중단했습니다. …", "규칙 불일치로 채점 중단". 성공 표시(규칙 일치)는 없다. 영역 B 핵심 숫자('규칙 로직 단위 테스트')도 보이지 않는다.
   - 화면 2: S0016, S0025, S0116, S0119에서 웨이퍼·두께·면저항이 모두 hold_rule_mismatch였고, 예외는 0이었다.
   - 테스트: `test_check2_demo_on_stops_every_judgement` 통과. 데모 웨이퍼 4장과 S0001을 확인한다.
3. 끈 뒤
   - 화면 1 표 200장. 웨이퍼 판정 normal 174, anomaly 10, hold_measurement 7, hold_borderline 6, hold_missing 3. 켜기 전과 같다.
   - 핵심 숫자도 켜기 전과 같다: 우리 규칙: 사람 검토 33장, 일반 3σ 경보 41장, 사람 검토 비율 0.63%, 규칙 로직 단위 테스트 200/200건 일치, 보류 대상 → 보류 판정 16/16건 일치, 보류 대상을 anomaly로 판정 0건, 실행 9회, 1차 통과 9건, 재작성 후 통과 0건, 최종 차단 0건.
   - "규칙 일치(지문: 5367eb1e5370)"가 다시 보인다.
   - 테스트: `test_check3_demo_off_restores_page1`·`_page2` 통과. 본문 숫자·글·표 전부를 켜기 전과 비교하고, 화면 2는 데모 웨이퍼 4장을 비교한다.
4. 파일 쓰기 차단
   - 장치(테스트 fixture `write_guard`): `open`·`io.open`의 쓰기 모드(w·a·x·+), `os.open`의 쓰기 플래그, `os.replace`·`rename`·`remove`·`unlink`·`mkdir`을 막고 시도를 기록한다. 막힌 시도는 PermissionError다.
   - 장치 확인: 임시 폴더에 쓰기 두 번을 시도하면 두 번 모두 막히고 파일이 생기지 않는다. 읽기는 된다(`test_check4_write_guard_blocks_writes` 통과).
   - 장치를 건 채로 시연을 켜고 화면 2·3·1을 다닌 뒤 끄면, 쓰기 시도가 0건이고 11개 파일의 sha256이 같다(`test_check4_demo_writes_no_file` 통과).
   - 시연 경로에 쓰기를 일부러 넣으면(테스트 안에서만 `rule_demo_criteria`를 감쌈) 앱이 "시연 중 파일 쓰기 시도" 예외로 멈추고 파일이 생기지 않는다(`test_check4_guard_fails_demo_that_writes` 통과).

그 밖의 새 테스트: 메모리 사본에서 지문 값만 바뀌고 원본 dict는 그대로인지, 문구, 버튼 켜기·끄기와 기본 꺼짐, 배지가 화면 맨 위 첫 요소인지.

실패: 없음. 새 테스트 11개가 첫 실행에서 통과했다.

### 4. 문서
- README '데모 앱' 절에 시연 버튼 설명을 더하고, 파일 표에 `tests/test_app_rule_demo.py`를 넣었다. `test_app_area_c` 설명의 금지어에 '정밀도'를 더했다.
- CLAUDE.md '구조' 절의 앱 항목에 시연 설명을 더했다. '현재 상태(인계)' 절에서는 커밋·push, 테스트 수, 앱, 금지어 테스트, 남은 일(불일치 화면 캡처 방법)을 고쳤다.

`python -m pytest -q`: **439 passed** (428 + 11). `run_eval.py --check`: 동결 해시 일치(10개 파일).

바꾼 파일: app.py, app_logic.py, tests/test_app_rule_demo.py(새 파일), README.md, CLAUDE.md, WORKLOG.md. 0단계 커밋에서는 tests 4개와 WORKLOG.md를 바꿨다.

## 2026-12-10 (30) 제출 본체 마무리: 번역 방지, README 첫 화면, PDF 숫자 계산 스크립트(브랜치 `fix/final-review`)

번호: (25)~(29)는 브랜치 `feature/live-monitoring`(실시간 앱)에만 있다. 이 기록은 main(`0db0ae3`)에서 만든 `fix/final-review`에 쓴다.

시작 전:
- `feature/live-monitoring`의 `git status` 깨끗함. `main` = `origin/main` = `0db0ae3`(fetch 후 확인).
- main에서 `fix/final-review`를 만든 뒤: `pytest -q` 439 passed in 85.62s, `run_eval.py --check` "동결 해시 일치: 10개 파일".

바꾸지 않은 것: 동결 파일 10개, pvd_core.py, outputs/criteria.json, samples/, runs/, data/, 기존 tests/, requirements.txt. 테스트는 추가하지 않았다. README에 실시간 앱은 적지 않았다. claude 실행, main 병합, push는 하지 않았다.

### 1. app.py: 브라우저 자동 번역 방지
- 파일 맨 끝(화면을 다 그린 뒤)에 `st.html(<script>, unsafe_allow_javascript=True)`를 두고 `except TypeError: pass`로 감쌌다.
- 스크립트는 `<html>`에 lang="ko", translate="no", class "notranslate"를 넣는다. `window.parent`가 자기 자신이 아니고 접근할 수 있으면 부모 문서의 `<html>`에도 넣고, 막히면 try/catch로 넘어간다.
- 다른 화면과 문구는 그대로다.
- 확인: AppTest로 app.py를 띄우면 오류가 없고, 맨 마지막 요소가 html(`unsafe_allow_javascript` 참, 본문에 notranslate)이다. 따로 실행해 본 것이고 테스트 파일은 추가하지 않았다.

### 2. README.md
- 맨 위에 지시받은 제목, 소개 두 줄, 데모 주소, 화면 3개 표, 가상 샘플·실데이터 문장을 지시문 그대로 넣었다.
- 원래 제목 '# PVD 균일도 판정 기준 확정'은 '## 판정 기준 확정(실데이터)'로 낮췄다. 나머지 설명은 그대로다.
- 실행 순서 절의 민감도 분석 항목 뒤에 `scripts/pdf_check_numbers.py` 설명 한 줄을 넣었다.

### 3. 새 파일 `scripts/pdf_check_numbers.py`
- data/와 criteria.json은 읽기만 한다.
- 다음이 criteria.json과 다르면 멈추고 파일을 쓰지 않는다: md5, 학습/평가 구간 크기, 실데이터 판정 건수, 일반 3σ 경보 수(41), 사람 검토 수(33).
- 구현 확인: 다시 판정 함수가 '한 점 이탈' 규칙과 관계없는 지표 판정(hold_measurement가 아닌 것)을 모두 그대로 재현하는지 본다. 다르면 멈춘다.
- 결과는 `outputs/pdf_check_numbers.json`, `.md`에 저장한다. PDF 값은 코드에 넣지 않았다.
- 계산 정의:
  - a: 지표 B와 hold_band로만 다시 판정한다(결측 규칙은 그대로). 웨이퍼 판정은 두 지표 중 심각도가 높은 쪽이다.
  - b: 우리 규칙 = `needs_human_review`, 일반 3σ = `alert_comparison` method_A와 같은 정의, 규격 Bad = `quality_overall`이 Bad. 참고로 두께·면저항 라벨 중 하나라도 Bad인 장수도 적었다.
  - c: 파일의 모든 행(scaling_check와 같은 범위)에서 17점 비율을 한데 모아 표준편차(ddof=1) ÷ |평균|을 구한다.
  - d: 장비별 장수, equipment_5·6·10의 장수와 그중 학습 구간 장수.

실행 출력(`python -X utf8 scripts/pdf_check_numbers.py`, 종료 코드 0):
```
재현 확인: {'wafer_decision_counts': {'anomaly': 0, 'hold_borderline': 2, 'hold_measurement': 31, 'hold_missing': 0, 'normal': 5175}, 'sigma_alarm_count': 41, 'review_count': 33, 'passed': True}
a. hold_measurement 31장, 한 점 이탈 규칙 없이: {'anomaly': 0, 'hold_borderline': 0, 'hold_measurement': 0, 'hold_missing': 0, 'normal': 31}
b. 학습 구간 3645장: 우리 규칙만 25(Bad 24, 두께·면저항 Bad 24), 둘 다 3(Bad 1, 두께·면저항 Bad 1), 일반 3σ만 32(Bad 8, 두께·면저항 Bad 4), 둘 다 아님 3585(Bad 248, 두께·면저항 Bad 26)
b. 평가 구간 1563장: 우리 규칙만 3(Bad 2, 두께·면저항 Bad 2), 둘 다 2(Bad 0, 두께·면저항 Bad 0), 일반 3σ만 4(Bad 1, 두께·면저항 Bad 1), 둘 다 아님 1554(Bad 51, 두께·면저항 Bad 9)
b. 전체(학습+평가) 5208장: 우리 규칙만 28(Bad 26, 두께·면저항 Bad 26), 둘 다 5(Bad 1, 두께·면저항 Bad 1), 일반 3σ만 36(Bad 9, 두께·면저항 Bad 5), 둘 다 아님 5139(Bad 299, 두께·면저항 Bad 35)
c. 상대 표준편차(17점 전체) 0.003075 = 0.3075%, 위치별 최소 0.002413 최대 0.003931
d. 장비별 {'equipment_1': 1, 'equipment_3': 3, 'equipment_5': 7, 'equipment_6': 6, 'equipment_8': 2, 'equipment_10': 8, 'equipment_12': 1, 'equipment_14': 1, 'equipment_15': 1, 'equipment_16': 1}; ['equipment_5', 'equipment_6', 'equipment_10'] 21장, 학습 구간 20장 {'equipment_5': {'n': 7, 'train': 7}, 'equipment_6': {'n': 6, 'train': 6}, 'equipment_10': {'n': 8, 'train': 7}}
```

PDF 값과의 대조(모두 일치):
- a. PDF "31장 모두 정상" ↔ 계산 normal 31: 일치.
- b. PDF 평가 구간 "우리만 3장(Bad 2), 3σ만 4장(Bad 1), 둘 다 2장(Bad 0)" ↔ 계산 3(Bad 2), 4(Bad 1), 2(Bad 0): 일치. 규격 Bad를 quality_overall로 세든 두께·면저항 라벨로 세든 평가 구간 값은 같다.
- c. PDF "약 0.3%" ↔ 계산 0.3075%: 일치(반올림).
- d. PDF "5·6·10번 장비 21장, 그중 학습 구간 20장" ↔ 계산 21장, 학습 20장(equipment_10의 1장이 평가 구간): 일치.
- criteria.json과의 교차 확인: 전체 '둘 다' 5장 = alert_comparison의 일반 3σ 41장 중 우리 규칙 검토 대상(hold_measurement 3 + hold_borderline 2). '우리 규칙만' 28 = 33 − 5, '일반 3σ만' 36 = 41 − 5.

결과:
- `python -X utf8 -m pytest -q -p no:cacheprovider`: 439 passed in 56.99s.
- `python -X utf8 run_eval.py --check`: "동결 해시 일치: 10개 파일".

확인하지 않은 것:
- 배포 앱(Streamlit Cloud)에서 번역 방지 스크립트가 실제로 동작하는지, 부모 문서에 접근할 수 있는지. 배포 서버의 Streamlit 버전(requirements.txt에 버전 고정 없음).
- 브라우저 화면(AppTest는 JavaScript를 실행하지 않음).

## 2026-12-11 (31) 고정 절차 비교와 로그 3σ 초과 수 확인(브랜치 `eval/compare-fixed-procedure`, main `55ce827`에서 만듦)

- 사전 고정 커밋 `adf5d54`(README '평가 보강: 고정 절차 비교' 절만)을 먼저 하고, 그다음 비교 결과 커밋 `d891481`(scripts/compare_fixed_procedure.py, outputs/compare_fixed_procedure.json·.md, tests/test_compare_fixed_procedure.py 13개)을 했다. 비교 결과 파일은 이후 고치지 않았다.
- 항목 e 추가 커밋 `50dfef0`: `scripts/pdf_check_numbers.py`에 최종 기준 UCL 초과 수를 넣었다. 출력은 "thickness UCL 1.700969 학습 1/3,645 평가 0/1,563; resistance UCL 1.575789 학습 1/3,645 평가 0/1,563"이다. criteria.json log_3sigma의 exceed_rate × n과 같고, 원고 기대값과도 같다.
- `python -X utf8 -m pytest -q`: 452 passed in 57.50s(기존 439 + 비교 13). `python run_eval.py --check`: "동결 해시 일치: 10개 파일".
- push는 하지 않았다.
## 2026-12-11 (32) 비교 결과 입력 해시의 줄바꿈 정규화(main에서 직접, 되돌릴 지점 태그 `pre-hashfix-20261211` = `0e08a3e`)

- 문제: `outputs/compare_fixed_procedure.json`의 criteria.json sha256이 윈도우 체크아웃(CRLF) 바이트로 계산되어 있어, LF 환경에서는 `test_committed_output_matches_recompute`가 실패한다.
- 수정 커밋 `4dec689`: 스크립트와 테스트 `_sha`를 `run_eval.file_sha256`(CRLF→LF 정규화 후, 동결 해시와 같은 방식)으로 바꾸고 출력을 다시 만들었다. criteria.json 해시는 7438…b47c에서 97aa…f429로 바뀌었고, 가상 샘플 CSV 해시(da43…0525)는 그대로다. LF판과 CRLF판의 file_sha256은 같다(97aa…f429).
- 0e08a3e의 json과 비교하면 `scenarios`는 같고, 바뀐 키는 created_at, criteria_json.sha256, sha256_note뿐이다. (31)의 비교 절차·지표·결과 값은 바뀌지 않았다.
- `pytest -q`: 452 passed in 56.24s. 동결 해시: "동결 해시 일치: 10개 파일". push는 하지 않았다.