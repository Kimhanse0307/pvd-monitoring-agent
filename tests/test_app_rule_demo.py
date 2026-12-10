"""사이드바 '규칙 지문 불일치 시연' 검사(12/11 보고용 확인 1~4).

시연은 criteria 의 메모리 사본(al.rule_demo_criteria)에서 지문 값만 바꿔 al.judge_all 로 판정하고, 기존 판정 중단 화면을
그대로 보인다. 확인:
1. 켜기 전, 켠 뒤, 끈 뒤에 동결 파일 10개와 outputs/criteria.json 의 sha256 이 모두 같다.
2. 켜면 화면 1의 200장이 모두 hold_rule_mismatch(normal·anomaly 없음), 화면 2도 판정 중단, 채점 중단.
3. 끄면 판정과 화면 숫자가 켜기 전과 같다.
4. 시연 중 파일 쓰기를 막는 장치(쓰려고 하면 PermissionError)를 건 채로 켜고·이동하고·꺼도 쓰기 시도가 없다.
   장치가 실제로 쓰기를 잡는지도 따로 본다.
runs/ 와 samples/, outputs/ 는 읽기만 한다.
"""
import builtins
import copy
import hashlib
import io
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app_logic as al  # noqa: E402
import pvd_core as pc  # noqa: E402
import run_eval as rev  # noqa: E402

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(ROOT / "app.py")
PAGE_SUMMARY = "화면 1: 판정 요약"
PAGE_DETAIL = "화면 2: 웨이퍼 상세"
PAGE_AGENT = "화면 3: 에이전트 조사 기록"
CRITERIA_REL = "outputs/criteria.json"
WATCHED = (*rev.FROZEN_FILES, CRITERIA_REL)          # 동결 10개 + 기준 파일
DECISION_KEYS = ("decision_wafer", "decision_thickness", "decision_resistance")
TEXT_KINDS = ("markdown", "caption", "info", "warning", "error", "success", "text", "header", "subheader")
# 켜기 전·끈 뒤 화면 1 핵심 숫자(배치 변경 뒤 화면 출력, tests/test_app_layout.py 와 같은 값)
PAGE1_NUMBERS = {"우리 규칙: 사람 검토": "33장", "일반 3σ 경보": "41장", "사람 검토 비율": "0.63%",
                 "규칙 로직 단위 테스트": "200/200건 일치", "보류 대상 → 보류 판정": "16/16건 일치",
                 "보류 대상을 anomaly로 판정": "0건"}


def _sha256s() -> dict:
    return {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in WATCHED}


def _run(**state):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _click(at, key):
    at.button(key=key).click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _go(at, page, **state):
    at.session_state["page"] = page
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _demo_shown(at) -> bool:
    try:
        at.get_by_key("rule_demo_banner")
    except KeyError:
        return False
    return True


def _summary_df(at):
    (df,) = [d.value for d in at.dataframe if "웨이퍼 판정" in d.value.columns]
    return df


def _detail_codes(at) -> dict:
    """화면 2 판정 칸의 코드명(칸마다 두 번째 caption)."""
    return {k: at.get_by_key(k).caption[1].value for k in DECISION_KEYS}


def _snapshot(at) -> dict:
    """본문에 보이는 숫자·글·표 전부(사이드바 제외: 시연 버튼 이름이 켜짐에 따라 바뀐다)."""
    return {"metrics": [(m.label, m.value) for m in at.metric],
            "tables": [d.value.to_csv() for d in at.dataframe],
            "texts": [(k, str(e.value)) for k in TEXT_KINDS for e in getattr(at.main, k)]}


@pytest.fixture(scope="module")
def demo_wafers():
    return [w for w in al.demo_targets(al.load_truth()).values() if w is not None]


# ---------------------------------------------------------------------------
# 메모리 사본
# ---------------------------------------------------------------------------
def test_rule_demo_criteria_changes_only_fingerprint_in_memory():
    wafers, crit = al.load_inputs()
    original = copy.deepcopy(crit)
    demo = al.rule_demo_criteria(crit)
    assert crit == original                                          # 원본 dict 그대로
    assert crit["rule_fingerprint"]["value"] == pc.rule_fingerprint()["value"]
    assert demo["rule_fingerprint"]["value"] == al.RULE_DEMO_FINGERPRINT != pc.rule_fingerprint()["value"]
    restored = copy.deepcopy(demo)
    restored["rule_fingerprint"]["value"] = crit["rule_fingerprint"]["value"]
    assert restored == crit                                          # 바뀐 것은 지문 값 하나뿐
    assert demo["thickness"] is not crit["thickness"]                # 깊은 복사
    results, check = al.judge_all(wafers, demo)
    assert check["match"] is False and check["stored"] == al.RULE_DEMO_FINGERPRINT
    assert {r["wafer_decision"] for r in results} == {pc.RULE_MISMATCH}


def test_rule_demo_texts():
    assert al.RULE_DEMO_NOTICE == "시연: 메모리 사본의 지문을 일부러 바꿨습니다. 실제 기준 파일은 그대로입니다"
    texts = (al.RULE_DEMO_BUTTON, al.RULE_DEMO_OFF_BUTTON, al.RULE_DEMO_BADGE, al.RULE_DEMO_NOTICE, al.RULE_DEMO_HELP)
    assert not [t for t in texts for w in ("정확도", "성능", "정밀도") if w in t]


# ---------------------------------------------------------------------------
# 사이드바 버튼: 기본 꺼짐(새 세션 = 새로고침), 누르면 켜짐, '원래대로'로 꺼짐. 새 화면·메뉴 없음
# ---------------------------------------------------------------------------
def test_sidebar_button_default_off_and_toggle():
    at = _run()
    assert not _demo_shown(at)
    assert [b.label for b in at.sidebar.button] == [al.RULE_DEMO_BUTTON]          # 사이드바 맨 아래 버튼 하나
    assert at.sidebar.caption[-1].value == al.RULE_DEMO_HELP
    pages = list(at.sidebar.radio[0].options)
    assert pages == [PAGE_SUMMARY, PAGE_DETAIL, PAGE_AGENT]                       # 화면 메뉴는 그대로

    _click(at, "rule_demo_on")
    assert _demo_shown(at)
    banner = at.get_by_key("rule_demo_banner")
    assert [m.value for m in banner.markdown] == [f":violet-badge[:material/science: {al.RULE_DEMO_BADGE}]"]
    assert [w.value for w in banner.warning] == [al.RULE_DEMO_NOTICE]
    assert [b.label for b in at.sidebar.button] == [al.RULE_DEMO_OFF_BUTTON]
    assert list(at.sidebar.radio[0].options) == pages

    _click(at, "rule_demo_off")
    assert not _demo_shown(at)
    assert [b.label for b in at.sidebar.button] == [al.RULE_DEMO_BUTTON]
    assert not _demo_shown(_run())                                                # 새 세션(새로고침)은 꺼짐


def test_banner_is_first_on_screen():
    """켜져 있는 동안 배지와 문구는 화면 맨 위(가상 샘플 안내·판정 중단 메시지보다 앞)."""
    at = _click(_run(), "rule_demo_on")
    first = list(at.main.children.values())[0]
    assert first is at.get_by_key("rule_demo_banner")
    assert [w.value for w in first.warning] == [al.RULE_DEMO_NOTICE]


# ---------------------------------------------------------------------------
# 확인 1: 동결 파일 10개와 criteria.json 의 sha256 이 켜기 전·켠 뒤·끈 뒤 모두 같다
# ---------------------------------------------------------------------------
def test_check1_hashes_unchanged_before_on_off():
    frozen = rev.load_frozen(rev.FROZEN_PATH)
    before = _sha256s()
    assert len(before) == 11 and rev.changed_files(frozen, ROOT) == []
    at = _run()
    _click(at, "rule_demo_on")
    _go(at, PAGE_DETAIL)
    _go(at, PAGE_SUMMARY)
    assert _demo_shown(at)
    on = _sha256s()
    _click(at, "rule_demo_off")
    assert not _demo_shown(at)
    off = _sha256s()
    assert before == on == off
    assert rev.changed_files(frozen, ROOT) == []
    assert al.load_inputs()[1]["rule_fingerprint"]["value"] == pc.rule_fingerprint()["value"]     # 파일의 지문 그대로


# ---------------------------------------------------------------------------
# 확인 2: 켜면 화면 1의 200장이 모두 hold_rule_mismatch, 화면 2도 판정 중단, 채점 중단
# ---------------------------------------------------------------------------
def test_check2_demo_on_stops_every_judgement(demo_wafers):
    at = _click(_run(), "rule_demo_on")
    assert any(e.value == pc.RULE_MISMATCH_MESSAGE for e in at.error)               # 기존 판정 중단 메시지
    assert any(e.value == al.SCORING_STOPPED for e in at.error)                     # 채점 중단
    assert not at.success
    assert "규칙 로직 단위 테스트" not in [m.label for m in at.metric]
    df = _summary_df(at)
    assert len(df) == 200
    for col in ("웨이퍼 판정", "두께 판정", "면저항 판정"):
        assert set(df[col]) == {pc.RULE_MISMATCH}
    shown = set(df["웨이퍼 판정"]) | set(df["두께 판정"]) | set(df["면저항 판정"])
    assert not shown & {"normal", "anomaly"}
    assert df["사람 검토 대상"].all() and not df["장비 경고"].any()

    for wid in [*demo_wafers, "S0001"]:
        _go(at, PAGE_DETAIL, wafer=wid)
        assert _demo_shown(at)
        assert _detail_codes(at) == {k: pc.RULE_MISMATCH for k in DECISION_KEYS}, wid
        top = re.sub(r"\\(.)", r"\1", at.get_by_key("decision_wafer").markdown[0].value)   # 이스케이프 제거
        assert al.DECISION_KO[pc.RULE_MISMATCH] in top
        assert any(e.value == pc.RULE_MISMATCH_MESSAGE for e in at.error)
        assert any("규칙 불일치 상태이므로 z값은 참고로만" in c.value for c in at.caption)


# ---------------------------------------------------------------------------
# 확인 3: 끄면 판정과 숫자가 켜기 전과 같다
# ---------------------------------------------------------------------------
def test_check3_demo_off_restores_page1():
    at = _run()
    before = _snapshot(at)
    assert {k: v for k, v in before["metrics"] if k in PAGE1_NUMBERS} == PAGE1_NUMBERS
    assert any(s.value.startswith("규칙 일치(지문: ") for s in at.success)
    wafers, crit = al.load_inputs()
    expected = al.summary_table(wafers, al.judge_all(wafers, crit)[0])
    assert _summary_df(at).reset_index(drop=True).equals(expected.reset_index(drop=True))

    _click(at, "rule_demo_on")
    assert _snapshot(at) != before
    _click(at, "rule_demo_off")
    assert _snapshot(at) == before
    assert _summary_df(at).reset_index(drop=True).equals(expected.reset_index(drop=True))


def test_check3_demo_off_restores_page2(demo_wafers):
    for wid in demo_wafers:
        at = _run(page=PAGE_DETAIL, wafer=wid)
        before, codes = _snapshot(at), _detail_codes(at)
        assert pc.RULE_MISMATCH not in codes.values()
        _click(at, "rule_demo_on")
        assert set(_detail_codes(at).values()) == {pc.RULE_MISMATCH}
        _click(at, "rule_demo_off")
        assert _detail_codes(at) == codes and _snapshot(at) == before, wid


# ---------------------------------------------------------------------------
# 확인 4: 시연 중 파일 쓰기를 막는 장치. 쓰려고 하면 PermissionError 로 실패한다
# ---------------------------------------------------------------------------
class WriteBlocked(PermissionError):
    pass


_WRITE_MODE = set("wax+")
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


@pytest.fixture
def write_guard(monkeypatch):
    """켜면(guard['on'] = True) open·io.open·os.open 의 쓰기 모드와 os.replace·rename·remove·unlink·mkdir 를
    막고 시도를 기록한다. Path.write_text 등은 io.open 을 거치므로 함께 막힌다."""
    guard = {"on": False, "attempts": []}
    real_open, real_os_open = builtins.open, os.open

    def block(what, target):
        guard["attempts"].append((what, str(target)))
        raise WriteBlocked(f"시연 중 파일 쓰기 시도: {what} {target}")

    def guarded_open(file, mode="r", *args, **kwargs):
        if guard["on"] and not isinstance(file, int) and set(str(mode)) & _WRITE_MODE:
            block(f"open({mode})", file)
        return real_open(file, mode, *args, **kwargs)

    def guarded_os_open(path, flags, *args, **kwargs):
        if guard["on"] and flags & _WRITE_FLAGS:
            block("os.open", path)
        return real_os_open(path, flags, *args, **kwargs)

    def wrap(name):
        real = getattr(os, name)

        def guarded(*args, **kwargs):
            if guard["on"]:
                block(f"os.{name}", args[0] if args else kwargs)
            return real(*args, **kwargs)
        return guarded

    monkeypatch.setattr(builtins, "open", guarded_open)
    monkeypatch.setattr(io, "open", guarded_open)
    monkeypatch.setattr(os, "open", guarded_os_open)
    for name in ("replace", "rename", "remove", "unlink", "mkdir"):
        monkeypatch.setattr(os, name, wrap(name))
    return guard


def test_check4_write_guard_blocks_writes(write_guard, tmp_path):
    """장치가 실제로 쓰기를 잡는지(임시 폴더에 쓰기를 시도해 본다). 읽기는 그대로 된다."""
    write_guard["on"] = True
    with pytest.raises(WriteBlocked):
        (tmp_path / "x.txt").write_text("x", encoding="utf-8")
    with pytest.raises(WriteBlocked):
        open(tmp_path / "y.bin", "ab")
    assert len(write_guard["attempts"]) == 2
    assert al.load_inputs()[1]["rule_fingerprint"]["value"]                         # 읽기는 막지 않음
    assert not (tmp_path / "x.txt").exists() and not (tmp_path / "y.bin").exists()


def test_check4_demo_writes_no_file(write_guard, demo_wafers):
    """쓰기를 막은 채로 시연을 켜고 화면 1~3을 오가고 끈다. 쓰기 시도가 하나라도 있으면 앱 예외로 실패한다."""
    at = _run()
    before = _sha256s()
    write_guard["on"] = True
    _click(at, "rule_demo_on")
    assert _demo_shown(at)
    _go(at, PAGE_DETAIL, wafer=demo_wafers[0])
    _go(at, PAGE_AGENT)
    _go(at, PAGE_SUMMARY)
    _click(at, "rule_demo_off")
    assert not _demo_shown(at)
    write_guard["on"] = False
    assert write_guard["attempts"] == []
    assert _sha256s() == before


def test_check4_guard_fails_demo_that_writes(write_guard, monkeypatch, tmp_path):
    """시연 경로가 파일을 쓰도록 바꾸면 장치에 걸려 앱이 예외로 멈춘다(검사가 쓰기를 놓치지 않는지)."""
    real = al.rule_demo_criteria

    def writing_demo(crit):
        (tmp_path / "leak.json").write_text("{}", encoding="utf-8")
        return real(crit)

    monkeypatch.setattr(al, "rule_demo_criteria", writing_demo)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    write_guard["on"] = True
    at.button(key="rule_demo_on").click().run()
    write_guard["on"] = False
    assert at.exception and "시연 중 파일 쓰기 시도" in at.exception[0].value
    assert write_guard["attempts"] and write_guard["attempts"][0][1].endswith("leak.json")
    assert not (tmp_path / "leak.json").exists()
