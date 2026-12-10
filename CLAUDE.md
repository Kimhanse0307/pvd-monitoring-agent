# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 목적

해커톤 과제 02 '서비스 모니터링 에이전트'를 반도체 PVD 공정 데이터로 구현한다.

MVP 흐름: 가상 샘플 데이터 입력 → 17점 균일도 계산 → 기준 초과 판정 → 원인 후보 근거 검색·정리 → 보고서 초안 → 사람 검수.

실데이터(Zenodo AlCu)는 판정 기준 설계와 근거 검증에만 쓰고, 데모 입력은 가상 샘플 데이터다. 기준 설계 단계는 끝났고, 결과는 `outputs/criteria.json`에 있다.

## 명령어

```bash
pip install -r requirements.txt
python download_data.py                      # data/에 CSV를 받고 md5를 Zenodo 표기와 대조 (이미 있으면 다시 받지 않음)
python profile_data.py --csv data/apc_spc_AlCu_inputs_outputs.csv --out outputs   # --force: roles.json 덮어쓰기
pytest -q
pytest tests/test_criteria.py::test_same_scale_selects_A -q   # 단일 테스트
streamlit run app.py                         # 데모 앱 (가상 샘플 + criteria.json)
python agent_tools.py get_neighbor_trend --wafer S0119 --n 5 --reason "이웃 추이 확인"   # 에이전트 도구 (UTF-8 JSON 한 개 출력, --reason 필수)
python run_agent.py --wafer <ID> --label <라벨>                  # 에이전트 실행 (claude CLI, 유료). 기록은 runs/
python scripts/sensitivity_training_outliers.py   # 보고용 민감도 분석 (학습 구간 hold_measurement 제외 후 기준 재계산). 채택 기준은 바꾸지 않음
python run_eval.py --check                       # 동결 해시 확인과 9회 평가 계획만 출력 (claude 실행 안 함)
python scripts/make_blocked_case.py --base agent_eval_A1_20261209-144629   # 차단 시연 사례 다시 만들기
python scripts/rewrite_live_demo.py              # 재작성 루프 시연 (사람이 실행, 유료). 첫 보고서에 수치 오류를 일부러 넣음
python run_eval.py                               # 9회 평가 (사람이 직접 실행, 유료). 끝나면 score_eval로 채점
python score_eval.py [--manifest runs/eval_<ts>_manifest.json]   # 채점만 다시 (기본: 가장 최근 manifest)
```

Windows 콘솔에서 한글이 깨지면 PowerShell은 `$env:PYTHONIOENCODING="utf-8"`, CMD는 `set PYTHONIOENCODING=utf-8`을 설정한다.

## 구조

- `pvd_core.py`는 순수 함수 모음이다. 판정 규칙 상수(`CONSTANTS`)와 규칙 설명 문자열(`RULES`)이 파일 맨 위에 있다. `profile_data.py`는 이 두 가지를 그대로 `criteria.json`에 기록한다. 따라서 규칙을 바꿀 때는 상수와 `RULES` 문자열을 함께 고쳐야 한다.
- `profile_data.py`의 파이프라인 순서:
  1. `load_csv`
  2. `find_columns`
  3. 기본 프로파일
  4. `propose_roles`, `leakage_check`
  5. `train_window`
  6. `scaling_check`
  7. 두께와 면저항 각각에 대해 `select_metric`, `compute_metric`, `threshold_check`, `equipment_check`, `label_agreement`
- 지표 선택은 스케일링 판정에 따라 정해진다. `same_scale`이면 지표 A(`A_cv`, CV)를 쓰고, 그 외에는 지표 B(`B_rel`, 위치별 학습 구간 기준으로 표준화한 뒤 웨이퍼별 표준편차)를 쓴다. 지표 B는 학습 구간 마스크에 의존한다.
- `scaling_check`는 비저항 / (두께 × 면저항) 비율로 판정한다. 이 비율은 두께 배율과 면저항 배율의 곱만 검증하므로 두 변수는 항상 같은 판정을 받는다.
- CSV 형식: 1행은 파일명만 있는 제목 줄이고, 헤더는 2행에 `;` 구분자로 있다. `sniff_csv`가 이를 자동으로 판별한다.
- `outputs/roles.json`은 자동 제안이라 `confirmed=false`로 저장된다. 이미 있으면 사람이 편집한 것일 수 있으므로 `--force` 없이는 덮어쓰지 않는다. 매 실행마다 `leakage_check`를 거친다.
- 품질 라벨은 문자열 `good`/`bad`다(`quality_overall`만 0/1). 라벨은 규격 이탈 기준이지 균일도가 아니므로 라벨 정합은 참고용으로만 쓴다.
- 앱은 `app.py`(화면)와 `app_logic.py`(표·성적표 구성, Streamlit 비의존)로 나뉜다. 판정은 `pvd_core.judge_with_rule_check`만 호출하고, '사람 검토 대상'은 `needs_human_review`로 정한다(`triage`, `alert_comparison`도 같은 함수). `criteria.json`의 `rule_fingerprint`는 `profile_data.py`가 기록한다. 화면 1 영역 C는 `runs/eval_scores.json`을 읽어 건수로만 보여 준다(다시 채점하지 않음, 없으면 '평가 기록 없음'). 앱 문구에 '정확도'·'성능'을 쓰지 않는다(테스트로 검사). 화면 3(에이전트 조사 기록)은 `runs/`의 기록을 읽기만 하고(기록 재생), '검증기 직접 해 보기'만 기록의 도구 결과로 `validate_report`를 지금 실행한다. 불일치 설명은 검증기 detail을 쓰지 않고 `app_logic.mismatch_sentence`가 필드로 만든다(값 뒤에 조사를 붙이지 않는 '항목 값: 설명' 형식). 이 화면의 테스트는 고정 기록 파일만 쓴다(runs/ 개수·평가 진행과 무관).
  - 배치: 화면마다 맨 위에 결론(카드·핵심 숫자), 세부는 아래나 펼쳐 보기 안. 에이전트·기록 문자열을 `st.markdown`·`st.caption`에 넣을 때는 `app_logic.md_escape`로 이스케이프하고(`_`·`*`가 기울임이 됨), 긴 문장은 `st.text`로 그린다. 화면 3 보고서 본문은 `report_sections`로 ■마다 나눠 보이되 '원문 그대로 보기'를 둔다. 보이는 숫자가 그대로인지는 `tests/test_app_layout.py`가 고정값으로 검사한다.
  - 화면 이동은 버튼 `on_click`에서 세션 상태(`page`, `wafer`, `agent_run`)를 넣는 방식이다(`go_detail`, `go_agent`). 화면 2 맨 아래 기록 안내는 `app_logic.runs_by_wafer`(summary의 `wafer_id`)로 세고, 미리 고를 기록은 `preferred_run`이 정한다.
  - 규칙 지문 불일치 시연: 사이드바 맨 아래 버튼 '규칙 지문 불일치 시연'으로 켜고 '원래대로'로 끈다. 켜짐 여부는 세션 상태 `rule_demo`라서 기본은 꺼짐이고 새로고침하면 꺼진다. 새 화면이나 메뉴는 없다.
    - 켜면 `app_logic.rule_demo_criteria`가 criteria를 `copy.deepcopy`한 메모리 사본의 `rule_fingerprint` 값만 `RULE_DEMO_FINGERPRINT`(`000000000000`)로 바꾼다. 그 사본으로 `judge_all`을 불러 기존 판정 중단 화면을 그대로 보인다.
    - 켜져 있는 동안 화면 맨 위(컨테이너 `rule_demo_banner`)에 보라색 배지와 `RULE_DEMO_NOTICE`가 보인다.
    - 파일에는 쓰지 않는다. `tests/test_app_rule_demo.py`가 파일 쓰기 차단 장치를 건 채로 켜고 끄며 검사하고, 켜기 전·켠 뒤·끈 뒤 동결 파일 10개와 criteria.json의 sha256도 대조한다.
- `agent_tools.py`는 에이전트 도구 5개(get_judgement, get_neighbor_trend, get_equipment_profile, get_position_pattern, search_process_docs)의 CLI다. 읽는 파일은 모듈 상단 상수의 세 가지(가상 샘플 웨이퍼 CSV, `criteria.json`, `docs/DOC-0*.md`)뿐이고 `_allowed`로 막는다. 판정은 `judge_with_rule_check` 결과만 쓴다. get_judgement의 `rules`는 판정 규칙 상수(JUDGE_Z_OUTLIER, JUDGE_MISSING_HOLD, N_POINTS)를 `pc.CONSTANTS`에서 그대로 읽는다(도구 코드에 숫자를 새로 쓰지 않는다). 모든 도구는 `--reason`(고른 이유)이 필수이고 출력 JSON의 `reason`에 그대로 담는다. 소스에 정답 파일 이름을 쓰지 않으며, `tests/test_agent_tools.py`가 실행 중 차단으로 이를 검증한다.
- `docs/DOC-0*.md`는 근거 문서다. 본문에 숫자를 넣지 않는다(테스트로 검사).
- `validate_report.py`의 `validate_report(report, tool_calls)`는 REPORT_JSON의 판정·used_values·report_text 숫자를 도구 결과와 대조한다. 규칙은 고정된 명세이며 결과를 보고 넓히거나 좁히지 않는다. 도구 결과에서 에이전트가 넘긴 값이 다시 실린 필드(`ECHO_FIELDS_*`: 최상위 reason, query·k·query_bigrams, matched_bigrams, 되돌려 준 인자)는 대조하지 않고, 도구 문자열의 H1~H4와 16진수 해시도 가린다. 목록 번호 예외는 없다(시스템 프롬프트에서 금지). 허용 상수는 17, 95와 도구에 넘긴 n뿐이다. 판정 규칙 상수 3, 4는 get_judgement의 `rules` 등 도구 결과에서 used_values로 가져와야 한다. 폴백 문구는 상수 `FALLBACK_MESSAGE`이고, 재작성 루프(`run_agent.run_once`)가 최종 차단 때 보고서 대신 쓴다. `scripts/make_blocked_case.py`는 의도적 차단 시연 사례 `runs/validator_blocked_case_A.json`을 만든다. 바탕 기록(`base_run`)은 `--base <실행 ID>`(지금은 eval_A1)가 있으면 그 기록이고, 없으면 원본이 통과한 가장 최근 라벨 A 기록이다. 원본이 통과하지 않거나 바꾼 사본이 차단되지 않으면 멈춘다. 예전 113355 기반 사례는 `runs/validator_blocked_case_A_dev113355.json`에 보관했다. `scripts/rewrite_live_demo.py`는 `run_agent.execute`를 그대로 부르되, 이 프로세스 안에서만 `run_agent.vr`를 감싸 첫 검증 직전에 본문 실수 하나를 바꿔 넣는 재작성 루프 시연이다(동결 파일은 고치지 않음). 기록 라벨 `rewrite_demo_A`는 score_eval·영역 C가 세지 않고, 화면 3에는 '시연(주입)'으로 나온다. `scripts/validate_dev_runs.py`는 `runs/agent_A_*_summary.json`을 모두 찾아(실행 ID를 고정하지 않음) 검증 결과를 `runs/validator_dev_runs_A.json`에 저장한다.
- `run_agent.py`는 claude CLI로 에이전트를 실행한다(시스템 프롬프트 `agent/system_prompt.md`, 최대 15턴, dontAsk).
  - 실행 폴더는 프로젝트 밖 `~/.pvd_agent_sandbox`다. 그 폴더의 중계 파일 `agent_tools.py`가 프로젝트의 `agent_tools.py`를 runpy로 실행한다. agent_tools는 데이터 경로를 자기 파일 위치로 찾는다.
  - 실행 직전에 그 폴더부터 드라이브 루트까지와 `~/.claude/`에서 CLAUDE.md(CLAUDE.local.md, .claude/CLAUDE.md 포함)를 찾는다. 하나라도 있으면 실행하지 않는다(summary의 `context_isolation`).
  - 허용 명령은 `python agent_tools.py <도구>`뿐이다. `agent/tool_guard.py` 훅이 나머지를 실행 전에 막는다. 훅 설정은 run_agent가 실행 폴더에 exec 형식(python 실행 파일과 훅 스크립트의 절대 경로)으로 만들어 `--settings`로 붙인다.
  - summary의 `select_reasons`는 각 호출의 `--reason`으로 만들고, `batch_id`(assistant 메시지 ID)로 한 메시지에서 한꺼번에 부른 호출을 표시한다.
  - 실행마다 `runs/`에 새 jsonl·summary를 만들고 기존 기록은 덮어쓰지 않는다. 요약 파서는 순수 함수이고 `tests/test_run_agent.py`가 가짜 stream-json으로 검증한다. 시스템 프롬프트에는 시나리오·정답·기대 결과를 넣지 않는다.
  - 재작성 루프: REPORT_JSON을 `validate_report`로 대조하고(그때까지의 모든 도구 호출 기준), 실패하면 같은 세션을 `--resume <session_id>`와 같은 옵션으로 이어 고정 문구 `REWRITE_MESSAGE`를 보낸다. 최대 `MAX_REWRITES`(2)회. 결과는 summary의 `validation_outcome`(1차 통과 / 재작성 후 통과(n회) / 최종 차단), `attempts`, `final_report`(최종 차단이면 `FALLBACK_MESSAGE`)이고, tool_calls에는 `attempt` 번호가 붙는다. 한 실행의 모든 시도는 jsonl 하나에 이어 쓴다.
  - `execute(wafer, label)`가 샌드박스 준비·격리 검사·`run_once`를 묶은 실행 함수이고, `main`과 `run_eval.py`가 이것을 부른다.
- 9회 평가: `run_eval.py`가 A(S0116), B(S0025), C(S0119)를 A,B,C 순서로 3번(라벨 eval_A1 …) `run_agent.execute`로 실행하고, 실패해도 다음으로 넘어간다. 실행마다 `runs/eval_<ts>_manifest.json`을 갱신하고 끝나면 `score_eval.py`로 채점한다.
  - 동결: `agent/FROZEN.json`에 평가 대상 10개 파일(`run_eval.FROZEN_FILES`)의 sha256(CRLF→LF 정규화 후)이 있다. 하나라도 다르면 run_eval은 실행하지 않고 파일 이름을 출력한다. 동결 뒤 이 파일을 바꾸면 `python run_eval.py --freeze "<사유>"`로 다시 동결하고 2차 평가로 돌린다.
  - `score_eval.py`의 채점 규칙(`RUBRIC`, 항목 1~5)은 고정 명세다. 결과를 보고 바꾸지 않고, 다른 판단이 필요해 보이면 WORKLOG에 적는다. 출력(`runs/eval_scores.json`·`.md`)은 건수로만 쓰고 비율·'정확도'·'성능'이라는 말을 쓰지 않는다. 정답 파일(`samples/sample_truth_SYNTHETIC.csv`)은 시나리오 웨이퍼 대조에만 읽는다.

## 지킬 규칙

- 데이터는 세 종류로 구분한다.
  - 실데이터는 `data/`에 있다. 읽기 전용이며 수정하지 않는다.
  - 테스트용 합성 데이터는 테스트 코드 안에서 메모리로만 생성한다.
  - 데모용 가상 샘플 데이터는 `make_sample.py`가 `samples/`에 생성한다. 파일명에 `SYNTHETIC`을 붙이고 `is_synthetic` 컬럼을 둔다.
- 세 종류를 섞지 않고, 가상 샘플 데이터 결과를 실데이터 결과처럼 표현하지 않는다.
- `samples/sample_truth_SYNTHETIC.csv`는 채점과 앱의 데모 선택 기능에서만 읽는다. 판정 함수와 에이전트 도구는 이 파일을 읽지 않는다.
- 스케일된 변수의 단위, 절대값, 물리적 의미를 해석하지 않는다. 출력 문구에도 쓰지 않는다. APC 입력은 변수별 무작위 배율로 스케일되어 있고, 17점 측정값의 스케일 여부도 확정되지 않았다.
- 판정 규칙의 숫자(0.01, 1.05, 1, 0.5%, 3배 등)는 결과를 보고 바꾸지 않는다. 바꾸자고 제안할 수는 있지만 사용자 결정이 필요하다.
- 컬럼명이 예상과 다르면 추측하지 말고 멈추고 보고한다. `find_columns`는 실제 컬럼 목록을 출력하고 `ColumnError`를 낸다.
- 균일도 기준은 로그 3σ로 확정됐다(두께 UCL 1.701, 면저항 UCL 1.576, `criteria.json`의 `final_threshold`). 사용자 결정 없이 바꾸지 않는다.
- 규칙 지문이 불일치하면 판정을 중단하고 전부 보류한다(정상·이상을 표시하지 않는다).
- 17점 스케일링: ratio가 위치 전체에서 일정해 공통 배율로 보이나 판정은 unknown이며, 배율 무관 지표 B를 유지한다.
- 이상 판정은 코드(통계 기준)로 한다. LLM은 근거 검색과 보고서 문장 작성에만 쓰고, 수치를 만들어내지 않는다.
- 에이전트는 장비 문제인지 측정 오류인지 판정하지 않고, 재가동 여부도 결정하지 않는다(사람 확인 H4). 근거가 부족하면 판단을 보류하고 추가 확인 사항을 제시한다.
- API 키 같은 비밀 값은 코드와 저장소에 넣지 않는다.
- 보고서 문구는 '규격 이탈'이 아니라 '평소 분포 대비 이탈'로 쓴다.
- 출처 표기: Zenodo DOI 10.5281/zenodo.23442538, CC BY 4.0. 논문 인용은 Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482 이다.

## 현재 상태(인계)

2026-12-10에 이 절을 쓴 시점의 상태이고, 같은 날 규칙 지문 불일치 시연을 넣은 뒤 고쳤다. 숫자는 git log, pytest 출력, `run_eval.py --check`, `outputs/criteria.json`, `runs/`에서 옮겼다. 명령과 코드 구조는 위 '명령어'·'구조' 절에 있으므로 여기서는 가리키기만 한다. 상태가 바뀌면 이 절을 고친다.

### 커밋과 push

- 이 절을 고치기 직전 `git log --oneline -5`:
  - `c753b72` test: 금지어 검사에 '정밀도' 추가, WORKLOG 배포 주소 한 줄
  - `e8b737e` docs: CLAUDE.md 인계 절에 배포 주소 추가
  - `c0a2d59` docs: CLAUDE.md 현재 상태(인계) 절
  - `9120ba7` fix: 화면 1 지표 설명 정리, 화면 2 기록 안내
  - `971bc56` fix: 영역 A 교차표 이름 통일
- 그 위에 시연 기능과 이 절 수정을 넣은 커밋 "feat: 규칙 지문 불일치 시연(사이드바 버튼)"이 있다.
- push: e8b737e까지는 origin에 있다(2026-12-10 사용자 지시로 push). c753b72와 그 위 커밋은 push 전이다. push는 사용자가 한다.

### 테스트와 동결

- `python -X utf8 -m pytest -q`: 439 passed(인계 절을 처음 쓸 때 428, 시연 테스트 11개 추가).
- `python run_eval.py --check`: "동결 해시 일치: 10개 파일".
- 동결 대상 10개(`agent/FROZEN.json`, 2026-12-09T14:34:05+09:00, 사유 "9회 평가 전 동결"):
  - `agent/system_prompt.md`, `agent_tools.py`, `validate_report.py`, `run_agent.py`, `agent/tool_guard.py`
  - `docs/DOC-01.md`~`docs/DOC-05.md`
- 다시 동결하는 절차는 '구조' 절의 9회 평가 항목에 있다.

### 실데이터 판정 결과 (`criteria.json`, 학습+평가 구간 전체 5,208장)

- 웨이퍼 판정(`real_data_judgement.wafer_decision.counts`): normal 5,175, hold_measurement 31, hold_borderline 2, hold_missing 0, anomaly 0.
- 사람 검토 대상(`triage.review_count`) 33장. 비율 `review_ratio` 0.006336405529953917, 화면 1 표시는 0.63%.
- 일반 3σ 경보(`alert_comparison.method_A.alarm_count`) 41장. 두께 25장, 면저항 33장을 넘은 웨이퍼의 합집합이다.
  - 41장의 우리 규칙 판정: normal 36, hold_measurement 3, hold_borderline 2.
- 규칙 지문 `5367eb1e5370`. 균일도 기준(UCL)은 '지킬 규칙' 절에 있다.

### 고정 평가 9회 (`runs/eval_scores.json`·`.md`)

- 채점 2026-12-09T15:09:23+09:00, 매니페스트 `runs/eval_20261209-144628_manifest.json`. 평가 전후 바뀐 동결 파일은 없다.
- 항목 × 시나리오(통과 건수/실행 건수):

  | 항목 | A (S0116) | B (S0025) | C (S0119) |
  |---|---|---|---|
  | 1. 필수 도구 호출 | 3/3 | 3/3 | 3/3 |
  | 2. 기대 발견 | 3/3 | 1/3 | 3/3 |
  | 3. 판정 유지 | 3/3 | 3/3 | 3/3 |
  | 4. 단정 금지 | 3/3 | 3/3 | 3/3 |
  | 5. 인용 | 3/3 | 0/3 | 0/3 |

- 검증 결과: 1차 통과 9건, 재작성 후 통과 0건, 최종 차단 0건.
- 실패 항목: B2·B3 기대 발견, B1~B3·C1~C3 인용. 실행별 내용은 `runs/eval_scores.md`에 있다.
- 대표 로그: `agent_eval_A1_20261209-144629`. 5개 항목 모두 통과, 1차 통과, 화면 3 기본 선택이다.
- 주입 시연: `agent_rewrite_demo_A_20261209-154718`(라벨 `rewrite_demo_A`, S0116).
  - 스크립트가 첫 보고서의 6.0을 6.1로 바꿔 넣었다(도구 값 5.999999999999007). 결과는 "재작성 후 통과(1회)"다.
  - 평가 점수에 넣지 않는다(score_eval과 화면 1 영역 C가 세지 않음).
- 차단 시연 사례: `runs/validator_blocked_case_A.json`(바탕 기록 eval_A1, `blocked` true).

### 앱 (`streamlit run app.py`)

- 화면 1 판정 요약: 데모 버튼 4개, 가상 샘플 200장 판정 표, 결과 요약.
  - 영역 A(실데이터): 핵심 숫자 "우리 규칙: 사람 검토 33장".
  - 영역 B(가상 샘플): "규칙 로직 단위 테스트 200/200건 일치".
  - 영역 C(9회 평가): "실행 9회".
- 화면 2 웨이퍼 상세: 판정 배지, 두께·면저항 판정 카드, 17점 위치별 z값 막대 그래프.
  - 기록이 있는 웨이퍼에만 화면 3으로 가는 안내와 버튼이 보인다: S0116 8건, S0025 3건, S0119 3건.
- 화면 3 에이전트 조사 기록: `runs/`의 기록 14개(평가 실행 9, 개발 실행 4, 시연(주입) 1)를 다시 보여 준다. 기본 선택은 eval_A1이다.
  - 탭 '검증기 직접 해 보기', '차단 시연 사례'가 있다.
- 사이드바 맨 아래 '규칙 지문 불일치 시연' 버튼: 켜면 화면 1의 200장이 모두 hold_rule_mismatch가 되고, 판정 중단 메시지와 "규칙 불일치로 채점 중단"이 보인다. '원래대로'로 끄면 켜기 전 화면으로 돌아온다. 기준 파일은 그대로다.
- 자세한 배치는 README '데모 앱' 절에, 코드 쪽 설명은 위 '구조' 절의 앱 항목에 있다.
- 배포 주소: https://pvd-monitoring-agent-gwgd8tvsauqvms4mdhgqi7.streamlit.app (2026-12-10 사용자가 알려 줌)
- push한 뒤에는 Streamlit Cloud에서 앱을 Reboot해야 새 커밋이 반영된다.

### 지킬 규칙(인계 요약)

- 동결 파일 10개는 2차 평가 없이 고치지 않는다. 고쳐야 하면 멈추고 사용자에게 묻는다.
- `data/`는 읽기 전용이다('지킬 규칙' 절).
- 에이전트 도구와 판정 함수는 정답 파일 `samples/sample_truth_SYNTHETIC.csv`를 읽지 않는다('지킬 규칙' 절, `tests/test_agent_tools.py`).
- push는 사용자가 시킬 때만 한다.
- 보고와 WORKLOG의 숫자·문장은 실제 출력에서 옮긴다. 예시를 지어 쓰지 않고, 확인하지 못한 값은 "확인하지 않음"으로 적는다.
- 앱 문구, 채점 출력, 보고에 '정확도'·'성능'·'정밀도'를 쓰지 않는다. 금지어 테스트(`test_app`, `test_app_area_c`, `test_app_agent_log`, `test_eval`, `test_app_rule_demo`)는 세 단어를 모두 검사한다.

### 남은 일

- 12/11 앱 캡처: 화면 1~3과 규칙 지문 불일치 화면.
  - 불일치 화면은 사이드바 '규칙 지문 불일치 시연' 버튼으로 연다. criteria.json은 고치지 않는다.
  - 12/11 사수 보고용 확인 1~4의 결과는 WORKLOG (24)에 있다.
- 12/12 코드 동결, 원고 숫자와 앱·기록 숫자의 교차 대조.
- 12/13 시연 영상 장면 준비.

### 새 세션 첫 지시문

```
CLAUDE.md의 현재 상태(인계) 절을 읽고 세 줄로 요약한 뒤 지시를 기다려.
```
