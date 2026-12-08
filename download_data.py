"""Zenodo에서 AlCu APC/SPC CSV를 data/ 로 받고 md5를 대조한다.

데이터 출처: Mević, Laber & Krivić (2025), https://doi.org/10.3233/FAIA251482
Zenodo DOI 10.5281/zenodo.23442538 (CC BY 4.0)
"""
import shutil
import sys
import urllib.request
from pathlib import Path

from pvd_core import CSV_NAME, ZENODO_MD5, md5_of

URL = f"https://zenodo.org/records/23442538/files/{CSV_NAME}?download=1"
PAGE = "https://zenodo.org/records/23442538"


def main() -> int:
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(exist_ok=True)
    dest = data_dir / CSV_NAME
    if dest.exists():
        print(f"이미 있음, 다시 받지 않음: {dest}")
    else:
        tmp = dest.with_suffix(".csv.part")
        print(f"다운로드: {URL}")
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "python-urllib"})
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
            tmp.replace(dest)
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            print(f"다운로드 실패: {e}")
            print(f"브라우저로 Zenodo 페이지({PAGE})에서 {CSV_NAME} 를 직접 받아 {data_dir} 에 두세요.")
            return 1
    md5 = md5_of(dest)
    ok = md5 == ZENODO_MD5
    print(f"md5 계산값: {md5}")
    print(f"Zenodo 표기: {ZENODO_MD5}")
    print("md5 일치" if ok else "md5 불일치 — 파일이 손상되었거나 다른 버전일 수 있음")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
