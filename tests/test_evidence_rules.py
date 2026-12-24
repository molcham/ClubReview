from unittest.mock import Mock

import pytest

from club.services import evidence as ev


def post(**overrides):
    return {
        "title": "1주차 인증",
        "body": "",
        "author": "36기 김모비",
        "assets": [],
        "warnings": [],
        **overrides,
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("36기 김모비, 김개발", {"김모비", "김개발"}),
        ("김모비님, 김개발자", set()),
        ("A김모비1 / 김광고", {"김모비", "김광고"}),
        ("김모비김광고", set()),
        ("김모비, 김모비", {"김모비"}),
    ],
)
def test_member_matching_preserves_hangul_boundaries(text, expected):
    assert ev.names_in(text) == expected


def test_task_author_is_normalized_and_unknown_author_warns():
    normalized = ev.extract(post(author="36기  김모비"), "task")
    assert normalized["yes"] == ["김모비"]
    assert normalized["warnings"] == []
    unknown = ev.extract(post(author="외부인"), "task")
    assert unknown["yes"] == []
    assert unknown["warnings"] == ["카페 닉네임이 명단과 일치하지 않습니다."]


def test_attendance_conflicts_and_missing_evidence_keep_warning_order():
    result = ev.extract(
        post(
            title="1주차 / 2주차",
            body="출석: 김모비, 외부인 결석: 김모비, 손모비",
        ),
        "tech",
    )
    assert result["week"] is None
    assert result["yes"] == []
    assert result["no"] == ["손모비"]
    assert result["warnings"] == [
        "주차가 없거나 여러 주차가 보입니다. 1~7주 중 선택하세요.",
        "명단 외 이름이나 설명이 있습니다. 본문과 대조하세요.",
        "참여와 불참에 같은 사람이 있습니다.",
        "인증 사진이 없습니다.",
    ]


def test_pdf_text_names_are_extracted_once_and_ai_disagreement_is_retained(monkeypatch):
    monkeypatch.setattr(ev.db, "blob", Mock(return_value=b"pdf"))
    read = Mock(return_value="김모비, 김개발")
    monkeypatch.setattr(ev, "pdf_text", read)
    original_names_in = ev.names_in
    find_names = Mock(side_effect=original_names_in)
    monkeypatch.setattr(ev, "names_in", find_names)
    result = ev.extract(
        post(
            body="출석: 김모비, 김광고",
            assets=[{"type": "pdf"}, {"type": "image"}],
            ai={"people": 1, "names": ["김모비"], "week": 2, "caution": "추가 확인"},
        ),
        "mentor",
    )
    assert result["yes"] == ["김모비", "김광고"]
    assert result["papers"] == ["김모비, 김개발"]
    assert result["warnings"] == [
        "본문 참여자와 PDF에서 찾은 이름이 다르거나 판독할 수 없습니다.",
        "본문 참여 2명과 사진 추정 1명이 다릅니다.",
        "추가 확인",
        "AI와 규칙의 주차 또는 참여자 판단이 다릅니다.",
    ]
    read.assert_called_once_with(b"pdf")
    assert find_names.call_count == 2  # One attendance field, one joined PDF text.


def test_pdf_failure_does_not_drop_manual_review_warning(monkeypatch):
    monkeypatch.setattr(ev.db, "blob", Mock(side_effect=ValueError("invalid PDF")))
    result = ev.extract(
        post(body="출석: 김모비", assets=[{"type": "pdf"}]), "mentor"
    )
    assert result["papers"] == []
    assert result["warnings"] == [
        "PDF 텍스트 추출 실패. 원본을 확인하세요.",
        "본문 참여자와 PDF에서 찾은 이름이 다르거나 판독할 수 없습니다.",
    ]
