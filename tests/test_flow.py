import json
import os
import uuid
from unittest.mock import Mock

import openpyxl
import pytest

from club import config
from club.config import ReviewError
from club.integrations import sheets
from club.repositories import storage as db
from club.services import evidence as ev
from club.services import review


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    space = uuid.uuid4().hex
    for mod in (db, review):
        monkeypatch.setattr(mod, "SPACE", space)
    for mod in (db, sheets):
        monkeypatch.setattr(mod, "HOME", tmp_path)
    monkeypatch.setattr(db, "DB", os.getenv("TEST_DATABASE_URL", ""))
    db.init()
    ev.load_demo()


def post(n):
    return next(p for p in db.posts() if p["id"] == f"demo-{n}")


def test_fixtures():
    assert len(db.posts()) == 11
    assert ev.extract(post(8), "tech")["yes"] == config.roster("tech")
    assert not ev.extract(post(9), "mentor")["warnings"]
    assert "PDF" in ev.extract(post(10), "mentor")["warnings"][0]
    assert ev.pdf_page(db.blob(post(10)["assets"][0]), 0)[1] == 1
    assert ev.image_preview(db.blob(post(8)["assets"][0])).width > 400


def test_ambiguous():
    p = dict(post(8), body="출석 : 김모비, 손모비, 외부인\n결석 : 김광고, 김모비\n2주차")
    d = ev.extract(p, "tech")
    assert d["week"] is None and d["yes"] == ["손모비"] and d["no"] == ["김광고"]
    assert len(d["warnings"]) >= 4


def test_every_post_and_cross_board():
    s = sheets.Local()
    for p in db.posts():
        k = p["board"]
        if p["id"] == "demo-10":
            db.hold(p, "보고서 확인", "테스터")
            continue
        d = ev.extract(p, k)
        review.approve(s, p, k, d["week"], dict.fromkeys(d["yes"], 1), "검토자")
    assert len([e for e in db.history() if e["stage"] == "done"]) == 10
    assert [v[0][1] for v in sheets.grid(s, "task").values()] == [1] * 7 + [None] * 2
    for k in ["tech", "task", "mentor"]:
        assert sheets.grid(s, k)["김모비"][0][1] == 1
    assert sheets.grid(s, "mentor")["이모비"][0][1] is None
    review.approve(s, None, "mentor", 2, {"김모비": 0}, "검토자", "결석 확인")
    assert sheets.grid(s, "mentor")["김모비"][1][1] == 0
    ev.load_demo()
    assert post(10)["stage"] == "hold" and post(1)["stage"] == "done"


def test_conflict_and_repeat():
    s = sheets.Local()
    p = post(1)
    review.approve(s, p, "task", 1, {"김모비": 1}, "담당")
    with pytest.raises(ReviewError):
        review.approve(s, p, "task", 1, {"김모비": 1}, "담당")
    with pytest.raises(ReviewError):
        review.approve(s, None, "task", 1, {"김모비": 0}, "담당", "충돌")
    assert sheets.grid(s, "task")["김모비"][0][1] == 1
    s.write("task", "엔지", {"D3": "=1"})
    with pytest.raises(ReviewError):
        review.approve(s, None, "task", 2, {"김모비": 1}, "담당", "수식")
    assert openpyxl.load_workbook(s.path("task"))["엔지"]["D3"].value == "=1"


@pytest.mark.parametrize(
    "k,w,m",
    [
        ("tech", 1, {"손개발": 1}),
        ("mentor", 2, {"손개발": 1, "김개발": 1}),
        ("task", 8, {"김모비": 1}),
        ("task", 1, {"김모비": -1}),
    ],
)
def test_bad_input(k, w, m):
    with pytest.raises(ReviewError):
        review.approve(sheets.Local(), None, k, w, m, "담당", "확인")


def test_retry_after_lost_response():
    s = sheets.Local()
    write = s.write

    def lost(*args):
        write(*args)
        raise TimeoutError()

    s.write = lost
    with pytest.raises(TimeoutError):
        review.approve(s, post(9), "mentor", 1, {"김모비": 1}, "담당")
    assert post(9)["stage"] == "pending"
    eid = db.history()[0]["id"]
    review.retry(s, eid)
    review.retry(s, eid)
    assert post(9)["stage"] == "done"
    assert len(db.history()) == 1


def test_revision():
    p = post(1)
    db.remember(
        dict(
            {k: p[k] for k in ["id", "title", "author", "date", "board", "url", "warnings"]},
            body="변경",
        ),
        [],
    )
    with pytest.raises(ReviewError):
        review.approve(sheets.Local(), p, "task", 1, {"김모비": 1}, "담당")


def test_google_contract(monkeypatch):
    from urllib.parse import unquote

    local = sheets.Local()
    g = object.__new__(sheets.Google)
    monkeypatch.setattr(sheets, "IDS", dict(task="task", study="study", members="members"))
    g.http = Mock()

    def get(url, params, timeout):
        assert params["valueRenderOption"] == "FORMULA"
        key = url.split("/")[-3]
        tab = unquote(url.split("/")[-1]).split("!")[0].strip("'")
        return Mock(json=lambda: {"values": local.read(key, tab)})

    def send(url, json, timeout):
        assert url.endswith("/study/values:batchUpdate") and json["valueInputOption"] == "RAW"
        assert len(json["data"]) == 3
        for item in json["data"]:
            tab, cell = item["range"].split("!")
            local.write("study", tab.strip("'"), {cell: item["values"][0][0]})
        return Mock()

    g.http.get.side_effect = get
    g.http.post.side_effect = send
    review.approve(g, post(9), "mentor", 1, dict.fromkeys(config.NAMES[:3], 1), "담당")
    assert g.http.post.call_count == 1 and post(9)["stage"] == "done"


def test_ai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("AI_MODE", "vision")
    result = dict(summary="확인", week=1, people=3, names=config.roster("tech"), caution="")
    api = Mock(
        return_value=Mock(
            json=lambda: {"choices": [{"message": {"content": json.dumps(result)}}]}
        )
    )
    monkeypatch.setattr(ev.requests, "post", api)
    p = post(8)
    p["ai"] = ev.analyze(p)
    assert len(api.call_args.kwargs["json"]["messages"][1]["content"]) == 2
    assert "3명" in ev.extract(p, "tech")["warnings"][0]
    monkeypatch.setenv("AI_MODE", "text")
    assert ev.analyze(p)["people"] is None
    assert len(api.call_args.kwargs["json"]["messages"][1]["content"]) == 1


def test_dashboard(monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(config, "MODE", "demo")
    monkeypatch.setattr(config, "SINK", "local")
    monkeypatch.setattr(config, "DB", "")
    monkeypatch.setattr(sheets, "SINK", "local")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("AI_MODE", "off")
    original = st.get_option
    monkeypatch.setattr(
        st,
        "get_option",
        lambda key: "127.0.0.1" if key == "server.address" else original(key),
    )
    a = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20).run()
    a.button(key="card_demo-10").click().run()
    assert a.warning and a.checkbox
    next(b for b in a.button if "보류하고" in b.label).click().run()
    assert post(10)["stage"] == "hold"
    a.button(key="card_demo-1").click().run()
    next(b for b in a.button if "확인 완료" in b.label).click().run()
    assert not a.error and not a.exception and post(1)["stage"] == "done"


def test_reordered_rows_and_header_guard():
    s = sheets.Local()
    s.write("task", "엔지", {"B3": "김광고", "B4": "김모비"})
    assert sheets.plan(s, "task", 1, {"김모비": 1})["김모비"]["cell"] == "C4"
    s.write("task", "엔지", {"C2": "2주차"})
    with pytest.raises(ReviewError):
        review.approve(s, post(1), "task", 1, {"김모비": 1}, "검토자")
    assert not db.history()


def test_release_keeps_sheet_unchanged():
    s = sheets.Local()
    s.write = Mock(side_effect=TimeoutError)
    with pytest.raises(TimeoutError):
        review.approve(s, post(1), "task", 1, {"김모비": 1}, "검토자")
    review.release(db.history()[0]["id"], "검토자", "재확인 필요")
    assert post(1)["stage"] == "hold" and sheets.grid(s, "task")["김모비"][0][1] is None
