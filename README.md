# 공간 균일도 이탈을 사람 검토로 넘기는 PVD 보조 모니터링 에이전트

반도체 웨이퍼 한 장을 17곳에서 잰 값이 고르지 않으면 담당자의 검토로 넘깁니다.
**판정은 코드가, 조사는 에이전트가, 결정은 사람이** 합니다.

- 데모: https://pvd-monitoring-agent-gwgd8tvsauqvms4mdhgqi7.streamlit.app

| 화면 | 볼 수 있는 것 | 실행 방식 |
|---|---|---|
| 화면 1 판정 요약 | 실데이터 집계, 가상 샘플 판정, 에이전트 평가 건수 | 판정은 지금 실행 |
| 화면 2 웨이퍼 상세 | 17점 그래프와 판정 사유 | 지금 실행 |
| 화면 3 에이전트 조사 기록 | 도구를 고른 이유와 보고서, 검증기 직접 해 보기 | 조사는 기록 재생, 검증기는 지금 실행 |

웨이퍼 판정과 에이전트 조사의 시연에는 가상 샘플을 쓰고, 실데이터(5,208장)는 판정 기준 설계와 검토 부담 확인에만 썼습니다.

## 판정 기준 확정(실데이터)

실데이터로 균일도 지표와 3σ 기준 유지 여부를 정하고, 근거와 함께 `outputs/criteria.json`에 저장한다.
실데이터는 판정 기준 설계와 근거 검증에만 쓴다. 해커톤 데모 입력은 가상 샘플 데이터다.

## 실행 순서

```bash
pip install -r requirements.txt
python download_data.py
python profile_data.py --csv data/apc_spc_AlCu_inputs_outputs.csv --out outputs
pytest -q
```

- `download_data.py`: 파일이 이미 있으면 다시 받지 않는다. 받은 파일의 md5를 Zenodo 표기와 대조한다. 다운로드에 실패하면 Zenodo 페이지에서 직접 받아 `data/`에 두면 된다.
- `profile_data.py`: `outputs/data_profile.md`, `outputs/criteria.json`, `outputs/roles.json`을 만든다.
  - `roles.json`은 이미 있으면 덮어쓰지 않는다. 덮어쓰려면 `--force`를 붙인다.
  - `roles.json`은 자동 제안이라 `confirmed=false`로 저장된다. 사람이 확인한 뒤 `true`로 바꾼다.
  - 실행할 때마다 `roles.json`에 누수 점검(`leakage_check`)을 한다.
- `python scripts/sensitivity_training_outliers.py`: 보고용 민감도 분석이다. 학습 구간에서 원래 기준으로 hold_measurement인 웨이퍼를 빼고 같은 절차로 기준을 다시 만든 뒤 평가 구간 판정을 비교해 `outputs/sensitivity_training_outliers.md`·`.json`에 저장한다.
  - `data/`와 `criteria.json`은 읽기만 하며, 채택 기준은 바꾸지 않는다.
  - 먼저 원래 학습 구간으로 `criteria.json` 값이 재현되는지 확인하고, 재현되지 않으면 멈춘다.
- `python scripts/pdf_check_numbers.py`: 제출 문서에 적은 실데이터 숫자(한 점 이탈 규칙이 없을 때의 hold_measurement 판정, 학습·평가·전체 구간의 우리 규칙과 일반 3σ 교차와 규격 Bad 장수, 비저항 ÷ (두께 × 면저항)의 상대 표준편차, hold_measurement 장비별 장수)를 다시 계산해 `outputs/pdf_check_numbers.md`·`.json`에 저장한다. `data/`와 `criteria.json`은 읽기만 하고, md5나 실데이터 판정 건수가 `criteria.json`과 다르면 멈춘다.
- Windows 콘솔에서 한글이 깨지면 `set PYTHONIOENCODING=utf-8`을 설정한다.

## 데모 앱 (앱은 LLM을 직접 부르지 않음, 화면 3은 로컬 실행 기록 재생)

```bash
streamlit run app.py
```

- 입력은 `samples/sample_wafers_SYNTHETIC.csv`(가상 샘플)와 `outputs/criteria.json`뿐이다. `data/`는 읽지 않는다.
- 판정은 `pvd_core.judge_with_rule_check`가 `judge_wafer`를 호출해 얻는다. 앱은 판정 로직을 다시 구현하지 않는다.
- `criteria.json`의 `rule_fingerprint`가 현재 코드의 규칙 지문과 다르면 판정을 중단한다. 이때 모든 웨이퍼는 `hold_rule_mismatch`로 표시하고 가상 샘플 채점도 하지 않는다.
- 사이드바 맨 아래 '규칙 지문 불일치 시연' 버튼: 누르면 `criteria.json`을 `copy.deepcopy`한 메모리 사본에서 `rule_fingerprint` 값만 바꿔(`app_logic.rule_demo_criteria`) 다시 판정하고, 위의 판정 중단 화면을 그대로 보여 준다. 켜져 있는 동안 화면 맨 위에 보라색 배지와 "시연: 메모리 사본의 지문을 일부러 바꿨습니다. 실제 기준 파일은 그대로입니다"가 보인다. '원래대로' 버튼으로 끈다. 기본은 꺼짐이고 새로고침하면 꺼진다. 파일에는 아무것도 쓰지 않는다. 판정 중단 화면의 '기준 파일 지문' 칸에는 사본에 넣은 값 `000000000000`이 보인다.
- 배치 원칙: 각 화면 맨 위에 결론(카드·큰 숫자)을 두고, 세부(표, 원본 JSON, 원문)는 아래나 펼쳐 보기 안에 둔다. 카드는 좁은 화면(휴대폰 폭)에서 세로로 쌓인다.
- 화면 1(판정 요약): 데모 버튼 4개, 200장 판정 표, 결과 요약(영역 A 실데이터 집계, B 가상 샘플 채점, C 에이전트 9회 채점 건수). 영역마다 맨 위에 핵심 숫자 하나(A: 우리 규칙: 사람 검토 장수, B: 규칙 로직 단위 테스트 건수 = 케이스별 결과 건수의 합, C: 실행 횟수)를 두고 세부(영역 B는 보류 대상 → 보류 판정 건수부터)와 표는 그 아래에 둔다.
  - 영역 A의 '일반 3σ 경보'와 '사람 검토 비율' 카드 바로 아래에 각각 한 줄 설명(두께·면저항 건수와 합집합, 사람 검토 대상 ÷ 전체)이 있고, 그 아래 검토 대상 비율이 실제 업무 시간 측정값이 아니라는 안내가 있다. 숫자는 criteria.json에서 읽는다.
  - 영역 C는 `runs/eval_scores.json`(score_eval.py 결과)을 읽어 항목 × 시나리오 건수표와 검증기 결과 건수를 보여 준다. 파일이 없으면 '평가 기록 없음'으로 표시한다.
- 화면 2(웨이퍼 상세): 맨 위에 웨이퍼 판정을 색 배지 하나로 크게(화면 1과 같은 한국어 이름 + 사람 확인 지점, 예: '측정 오류 의심 보류 · H4', 코드명은 작게), 그 아래 두께·면저항 판정 카드, 판정 사유와 사람이 확인할 입력값 카드 두 개, 17점 위치별 z값 막대 그래프. 기준값·보류 구간 표는 펼쳐 보기 안에 있다. 맨 아래에는 그 웨이퍼의 에이전트 조사 기록(runs/의 개발·평가·시연 summary의 `wafer_id`)이 있을 때만 "이 웨이퍼의 에이전트 조사 기록이 있습니다(N건). 화면 3에서 볼 수 있습니다."와 화면 3으로 가는 버튼을 보인다. 버튼은 그 웨이퍼의 기록(기본 기록 → 첫 평가 실행 → 첫 기록 순)을 미리 고른 채 화면 3을 연다.
- 화면 3(에이전트 조사 기록): `runs/`의 실행 기록(`*_summary.json`)을 다시 보여 준다. 에이전트를 새로 실행하지 않는다.
  - 기록 선택: 개발 실행, 평가 실행(eval_*), 시연(주입, rewrite_demo_*)을 구분해 종류별 건수를 보인다(시연 기록은 평가 실행으로 세지 않음). 기본 선택은 9회 평가 A 첫 실행 `agent_eval_A1_20261209-144629`이다.
  - 맨 위 요약 카드 4개: 판정 유지(get_judgement 판정과 보고서 판정이 같으면 유지됨, 다르면 바뀜), 검증기 결과(1차 통과 등), 검토 우선순위, 도구 호출 수. 그 아래 작게 '기록 재생' 배지, 실행 시각·소요 시간·실행 ID, 안내 문구.
  - 시연(주입) 기록은 머리글에 기록의 note와 주입 내용(원래 값 → 바꾼 값)을 함께 보인다.
  - 도구 호출: 번호 단계마다 도구 이름, 고른 이유(--reason 전체 문장), 결과 요약 한 줄, 펼치면 원본 JSON.
  - 최종 보고서: findings, 원인 후보, 인용, 보고서 본문. 본문은 ■로 시작하는 항목마다 소제목(■ 뒤 첫 구절)과 내용으로 나눠 보이고, '원문 그대로 보기'를 펼치면 원문 전체를 보인다(문장은 바꾸지 않음). 아래에 시도별 검증 결과와 불일치.
  - 불일치 설명은 검증기의 detail 문자열이 아니라 앱이 필드로 만든 문장이다. 가장 가까운 값은 소수 넷째 자리로 반올림해 문장에 쓰고, 원래 값은 표의 별도 칸에 둔다.
  - 탭 '검증기 직접 해 보기': 보고서 본문을 고쳐 이 기록의 도구 결과로 `validate_report`를 지금 실행한다.
  - 탭 '차단 시연 사례': `runs/validator_blocked_case_A.json`의 바꾼 값과 차단 결과를 보여 준다. 본문 일부는 바탕 기록에서 바뀐 값이 든 줄을 줄 처음부터 보이고(줄이 길면 문장 경계에서 자름), 바뀐 값을 굵게 표시한다.
  - 배지 색: 기록 재생=파랑, 지금 실행=주황, 시연(주입)·의도적 시연=보라, 통과=초록, 차단=빨강.

## 파일

| 파일 | 내용 |
|---|---|
| `pvd_core.py` | 함수 모음. 판정 규칙 상수는 파일 맨 위에 있다. |
| `profile_data.py` | 실데이터 프로파일을 만들고 기준을 확정한다. |
| `tests/test_criteria.py` | 합성 데이터로 판정 규칙을 검증한다. 합성 데이터는 메모리에서만 쓰고 `outputs/`에 쓰지 않는다. |
| `tests/test_sensitivity_training_outliers.py` | 민감도 분석 스크립트의 기준 재계산 절차, 재현 확인, 고정 해석 문장을 메모리 합성 데이터로 검증한다. |
| `make_sample.py` | 데모용 가상 샘플 200장을 `samples/`에 만든다. |
| `app_logic.py` | 앱 표시용 데이터 구성(판정 호출, 요약 표, 결과 요약, 웨이퍼 상세, 화면 3의 기록 목록·보고서 표시·검증 실행 래퍼, 규칙 지문 불일치 시연용 메모리 사본). Streamlit에 의존하지 않는다. |
| `app.py` | Streamlit 화면. |
| `tests/test_app.py` | 앱 표시 판정과 `judge_wafer` 일치, 규칙 지문, 규칙 불일치 처리를 검증한다. |
| `tests/test_app_rule_demo.py` | 사이드바 '규칙 지문 불일치 시연'을 검증한다. 메모리 사본에서 지문 값만 바뀌는지, 버튼 켜기·끄기(기본 꺼짐), 켜기 전·켠 뒤·끈 뒤 동결 파일 10개와 `criteria.json`의 sha256이 같은지, 켜면 200장이 모두 `hold_rule_mismatch`이고 화면 2도 판정 중단·채점 중단인지, 끄면 화면 숫자가 켜기 전과 같은지 본다. 파일 쓰기를 막는 장치(쓰기 시도 시 PermissionError)를 건 채로 시연해 쓰기 시도가 없는지와, 쓰기를 넣으면 장치에 걸리는지도 본다. |
| `tests/test_app_area_c.py` | 화면 1 영역 C 건수표(score_eval 결과로 만든 임시 채점 파일, 파일 없음)와 영역 A 문구를 검증한다. 앱 소스와 세 화면의 표시 글자에 '정확도'·'성능'·'정밀도'가 없는지도 검사한다. |
| `tests/test_app_agent_log.py` | 화면 3을 검증한다. 고정 기록(121937, 113355, 차단 사례)만 임시 폴더에 복사해 쓴다. 검사 내용: 기록 목록 구분, 원문 통과, 숫자 하나를 바꾼 본문 차단, 차단 사례 재현, 화면 동작. |
| `tests/test_app_layout.py` | 화면 1~3 배치 검사: 보이는 숫자가 배치 변경 전 화면에서 출력한 값과 같은지(영역 A·B·C, 화면 2 카드), 영역마다 핵심 숫자가 먼저인지, 보고서 본문 ■ 나누기(원문 글자 보존), 배지 색, 사이드바 문구. |
| `agent_tools.py` | 에이전트 도구 5개 CLI. `python agent_tools.py <도구이름> [인자] --reason "<고른 이유>"`(`--reason` 필수, 출력 JSON의 `reason`에 그대로 담음), 결과는 UTF-8 JSON 한 개, 오류는 `{"error": ...}`와 종료 코드 1. 가상 샘플 웨이퍼, `criteria.json`, `docs/DOC-0*.md`만 읽는다. get_judgement 출력의 `rules`에는 판정 규칙 상수(측정 오류 의심 \|z\| 기준, 결측 보류 최소 점 수, 측정점 수)를 `pvd_core.CONSTANTS`에서 읽어 넣는다. |
| `docs/DOC-01.md`~`DOC-05.md` | 근거 문서(요약, 확인할 것). `search_process_docs`가 검색한다. |
| `tests/test_agent_tools.py` | 정답 파일 차단 상태에서 도구 실행, 문서에 숫자 없음, 이웃 추이 값 대조, JSON 출력을 검증한다. |
| `run_agent.py` | 에이전트 실행기. `python run_agent.py --wafer <ID> --label <라벨>`. claude CLI를 `-p`, stream-json으로 프로젝트 밖 폴더(`~/.pvd_agent_sandbox`)에서 띄운다. 원본을 `runs/agent_<라벨>_<YYYYMMDD-HHMMSS>.jsonl`, 요약을 같은 이름의 `_summary.json`으로 새로 만든다(덮어쓰지 않음). 실행 직전에 그 폴더부터 드라이브 루트까지와 `~/.claude/`에 CLAUDE.md가 있는지 검사해 `context_isolation`에 적고, 있으면 실행하지 않는다. 보고서가 검증기를 통과하지 못하면 같은 세션을 이어(`--resume`) 최대 2회 다시 쓰게 하고, 결과를 `validation_outcome`(1차 통과 / 재작성 후 통과(n회) / 최종 차단)과 `attempts`에 적는다. 최종 차단이면 `final_report`는 폴백 문구다. |
| `agent/system_prompt.md` | 에이전트 시스템 프롬프트. 시나리오·정답·기대 결과는 넣지 않는다(테스트로 검사). |
| `agent/tool_guard.py` | 에이전트 실행에만 붙는 PreToolUse 훅. `python agent_tools.py <도구>` 외의 명령과 도구를 실행 전에 막는다. 훅 설정은 run_agent가 실행 폴더에 절대 경로로 만들어 `--settings`로 붙인다. |
| `tests/test_run_agent.py` | 직접 만든 stream-json 예시로 요약 파서(도구 호출, `[SELECT_REASON]`, REPORT_JSON, 판정 대조), 새 파일 생성, 명령 옵션, 훅, 중계 파일(직접 실행과 같은 결과, 허용 파일만 읽음), CLAUDE.md 검사를 검증한다. claude는 실행하지 않는다. |
| `validate_report.py` | 보고서 수치 정합성 검증. 판정 일치, used_values가 도구 결과 숫자와 일치, report_text 숫자가 used_values와 일치(식별자·'위치 N'·허용 상수 17과 95·도구에 넘긴 n 제외)하는지 본다. 판정 규칙 상수 3, 4는 허용 상수가 아니라 get_judgement의 `rules` 등 도구 결과에서 가져와야 한다. 도구 결과 중 에이전트가 넘긴 값이 다시 실린 필드(--reason, 검색어와 그 2글자 조각, 되돌려 준 인자)와 H1~H4, 16진수 해시는 대조 대상이 아니다. |
| `scripts/make_blocked_case.py` | 검증기 차단을 보이는 시연 사례(`runs/validator_blocked_case_A.json`)를 만든다. 바탕 실행(`base_run`)의 보고서 숫자 하나를 일부러 바꾼다. 원본이 통과하지 않거나 바꾼 사본이 차단되지 않으면 멈춘다. 바탕 실행 고르기: `--base <실행 ID>`가 있으면 그 실행, 없으면 원본이 통과한 가장 최근 라벨 A 실행. 지금 파일은 `--base agent_eval_A1_20261209-144629`로 만들었다. 예전 113355 기반 사례는 `runs/validator_blocked_case_A_dev113355.json`에 보관했다. |
| `scripts/rewrite_live_demo.py` | 재작성 루프 실제 동작 시연(사람이 실행, 유료): `python scripts/rewrite_live_demo.py`. 대상은 S0116, 라벨은 `rewrite_demo_A`. `run_agent.execute`를 그대로 쓰되, 첫 REPORT_JSON을 검증하기 직전에만 본문의 실수 하나를 바꿔 넣는다(이 프로세스 안에서 run_agent의 검증기 자리만 감쌈, 동결 파일은 그대로). summary에 `note`, `injected`(바꾼 값·원래 값·도구·필드), 실행 전후 동결 해시 확인을 적는다. 9회 평가 채점과 화면 1 영역 C에는 세지 않는다. |
| `tests/test_rewrite_live_demo.py` | claude 실행부만 가짜로 바꾸고 진짜 재작성 루프로 시연 흐름을 검증한다: 주입 → 1차 차단 → 재작성 통과. 기록 필드, 동결 해시 확인, 채점·화면 분리도 본다. |
| `scripts/validate_dev_runs.py` | `runs/agent_A_*_summary.json`(시나리오 A 개발 실행 기록)을 모두 찾아 현재 검증기를 돌린 결과를 `runs/validator_dev_runs_A.json`에 저장한다. |
| `tests/test_validate_report.py` | 검증 규칙(판정 변경, 없는 숫자, 반올림, %, 식별자, 위치 번호, n 값, 대조에서 빼는 필드)과 차단 사례·개발 실행 검증 스크립트를 검증한다. |
| `run_eval.py` | 9회 평가 실행기. A(S0116)·B(S0025)·C(S0119)를 A,B,C 순서로 3번 실행하고(라벨 eval_A1 …), 실패해도 다음으로 넘어간 뒤 `score_eval.py`로 채점한다. 사람이 터미널에서 `python run_eval.py`로 직접 실행한다. `--check`는 동결 해시 확인과 계획 출력만 한다. |
| `score_eval.py` | 고정 채점 규칙(항목 1~5)으로 9회 실행을 채점해 `runs/eval_scores.json`·`.md`에 건수로 기록한다. 검증 결과(`validation_outcome`)는 따로 센다. 재작성 루프 시연 기록(라벨 `rewrite_demo*`)은 세지 않고 `excluded_runs`에 적는다. |
| `agent/FROZEN.json` | 평가 대상 10개 파일(시스템 프롬프트, 도구, 검증기, 실행기, 훅, 근거 문서 5개)의 sha256과 동결 시각·사유. 해시가 하나라도 다르면 `run_eval.py`는 실행하지 않는다. |
| `tests/test_eval.py` | 채점 규칙(개발 실행 121937 채점 포함), 동결·변경 감지, 평가 순서, 실패 뒤 계속 진행, 건수 표기를 가짜 실행 함수로 검증한다. claude는 실행하지 않는다. |
| `runs/` | 에이전트 실행 기록. `outputs/`와 별도다. |

동결 뒤 `agent/FROZEN.json`에 적힌 파일을 바꾸면 그 전 평가 결과는 쓸 수 없고, `python run_eval.py --freeze "<사유>"`로 다시 동결해 2차 평가를 돌려야 한다.

## 데이터 형식 메모

CSV 1행은 파일명만 적힌 제목 줄이다. 실제 헤더는 2행에 있고 구분자는 `;`이다.
`load_csv`가 이 형식을 자동으로 판별한다. 판별 결과는 `criteria.json`의 `source.load`에 기록된다.

## 데이터 출처 (CC BY 4.0)

- Mević, Laber & Krivić (2025). Application of Multi-Output Regression and Feature Selection Methods in Semiconductor Manufacturing. ECAI 2025. https://doi.org/10.3233/FAIA251482
- Zenodo DOI: [10.5281/zenodo.23442538](https://doi.org/10.5281/zenodo.23442538), 파일 `apc_spc_AlCu_inputs_outputs.csv`, md5 `e62fe8e15a1fa330588ef1b30765c5fa`

공정 입력 변수(APC)는 변수별 무작위 배율로 스케일되어 있다. 따라서 절대값, 단위, 물리적 크기는 해석하지 않는다.

## 평가 보강: 고정 절차 비교(사전 고정, 2026-12-11)

- 입력: 고정 평가와 같은 시나리오 웨이퍼 A(S0116), B(S0025), C(S0119). 웨이퍼 번호는 runs/eval_20261209-144628_manifest.json에서 읽고, 같은 가상 샘플·기준 파일·동결된 도구 5개를 쓴다.
- 고정 절차: get_judgement → get_position_pattern → get_neighbor_trend(--n 5) → get_equipment_profile(get_judgement가 돌려준 장비) → search_process_docs(--query "균일도 이탈 원인 확인 항목" --k 3). 도구마다 한 번씩, 앞 결과에 따라 순서·범위를 바꾸지 않음. AI 미사용, 보고서 문장 없음. 결정적이므로 시나리오마다 1회.
- 비교 지표: ① 조회한 직전 웨이퍼 수 ② 도구 결과에 나온 사실(반복 이탈 위치, 지표별 연속 상승 장수, 장비 경고 여부) ③ 연속 상승이 시작된 웨이퍼(연속 상승 2장 이상일 때 그 구간의 첫 장, 그 장이 조회 범위의 첫 장이면 "범위 밖에서 시작했을 수 있음") ④ 검색된 문서 번호와 시나리오별 허용 문서의 겹침. 에이전트 쪽도 그 실행의 도구 결과에서 같은 방법으로 뽑고, 같은 도구를 여러 번 불렀으면 가장 넓은 범위의 결과를 쓴다(검색 문서는 합집합).
- 제외 기준: 비교 대상은 매니페스트의 eval_A1~C3 9회뿐, 개발 중 실행·주입 시연 기록은 뺀다. 고정 절차 도구가 오류를 내면 재시도 없이 "오류"로 적는다. 채점표 5항목은 고정 절차에 매기지 않는다.
- 공개 원칙: 결과가 에이전트에 불리해도 그대로 적는다. 영상 촬영 시간을 침범하면 중단하고 결과 표 없이 한계 문장만 남긴다.
