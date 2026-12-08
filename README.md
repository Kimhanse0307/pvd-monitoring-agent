# PVD 균일도 판정 기준 확정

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
- Windows 콘솔에서 한글이 깨지면 `set PYTHONIOENCODING=utf-8`을 설정한다.

## 파일

| 파일 | 내용 |
|---|---|
| `pvd_core.py` | 함수 모음. 판정 규칙 상수는 파일 맨 위에 있다. |
| `profile_data.py` | 실데이터 프로파일을 만들고 기준을 확정한다. |
| `tests/test_criteria.py` | 합성 데이터로 판정 규칙을 검증한다. 합성 데이터는 메모리에서만 쓰고 `outputs/`에 쓰지 않는다. |

## 데이터 형식 메모

CSV 1행은 파일명만 적힌 제목 줄이다. 실제 헤더는 2행에 있고 구분자는 `;`이다.
`load_csv`가 이 형식을 자동으로 판별한다. 판별 결과는 `criteria.json`의 `source.load`에 기록된다.

## 데이터 출처 (CC BY 4.0)

- Mević, Laber & Krivić (2025). APC and SPC Data for Thickness Prediction of AlCu and WTi Metal Layer. https://doi.org/10.3233/FAIA251482
- Zenodo DOI: [10.5281/zenodo.23442538](https://doi.org/10.5281/zenodo.23442538), 파일 `apc_spc_AlCu_inputs_outputs.csv`, md5 `e62fe8e15a1fa330588ef1b30765c5fa`

공정 입력 변수(APC)는 변수별 무작위 배율로 스케일되어 있다. 따라서 절대값, 단위, 물리적 크기는 해석하지 않는다.
