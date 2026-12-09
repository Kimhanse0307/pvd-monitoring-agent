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
