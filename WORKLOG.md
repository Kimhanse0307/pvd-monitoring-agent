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
