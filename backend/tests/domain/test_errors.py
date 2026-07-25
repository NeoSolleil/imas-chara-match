"""T04: `ErrorCode` と `DomainError`（design.md §5.4・§5.5・R-15・R-27）。

`DomainError` のメッセージは `ErrorCode` ごとの固定テンプレートに、識別子・件数・次元
「だけ」を差し込んで組み立てる。プロフィール文・埋め込みベクトル・ファイルパス・
元例外の文字列を受け取る API を**構造として持たない**ことをここで固定する。
"""

import inspect
from typing import get_type_hints

import pytest

from app.domain.errors import MESSAGE_TEMPLATES, DomainError, ErrorCode

# design.md §5.5 の写像表に現れる ErrorCode。
# O1 の決定で CHARACTER_CATALOG_UNAVAILABLE が加わり、全14コードになった。
EXPECTED_CODE_NAMES = {
    "PREFERENCE_EMPTY",
    "PREFERENCE_TOO_LONG",
    "EMBEDDING_MODEL_ID_MISMATCH",
    "EMBEDDING_DIMENSION_MISMATCH",
    "EMBEDDING_ZERO_NORM",
    "EMBEDDING_INDEX_EMPTY",
    "EMBEDDING_INDEX_UNAVAILABLE",
    "CHARACTER_CATALOG_UNAVAILABLE",
    "CHARACTER_ID_SET_MISMATCH",
    "CHARACTER_COUNT_MISMATCH",
    "CHARACTER_PROFILE_TEXT_EMPTY",
    "EMBEDDING_MODEL_UNAVAILABLE",
    "EMBEDDER_TIMEOUT",
    "SIMILARITY_OUT_OF_RANGE",
}


def test_errorcode_design書の写像表と同じ14コードを定義する() -> None:
    assert {code.name for code in ErrorCode} == EXPECTED_CODE_NAMES
    assert len(list(ErrorCode)) == 14


def test_errorcode_値は名前と同一の文字列である() -> None:
    # API の `code` フィールドとログの語を一致させるため（design.md §5.4）。
    for code in ErrorCode:
        assert code.value == code.name


@pytest.mark.parametrize("code", list(ErrorCode))
def test_全errorcodeにメッセージテンプレートが存在する(code: ErrorCode) -> None:
    assert code in MESSAGE_TEMPLATES
    assert MESSAGE_TEMPLATES[code].strip() != ""


def test_embedding_zero_normのテンプレートは有限性まで述べる() -> None:
    """不変条件は「ノルム>0」ではなく「有限かつノルム>0」である（design.md §3.6）。"""
    assert MESSAGE_TEMPLATES[ErrorCode.EMBEDDING_ZERO_NORM] == (
        "embedding must have a finite, non-zero norm"
    )


def test_メッセージテンプレートに余分なコードが登録されていない() -> None:
    assert set(MESSAGE_TEMPLATES) == set(ErrorCode)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_domainerror_差し込み無しでも全コードのmessageを組み立てられる(code: ErrorCode) -> None:
    error = DomainError(code)

    assert error.code is code
    assert error.message != ""
    assert str(error) == error.message


def test_domainerror_識別子をメッセージへ差し込める() -> None:
    error = DomainError(ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY, identifiers=("char-b", "char-c"))

    # design.md §5.5 のメッセージ例と同じ形。
    assert error.message == "profile_text is empty for character(s): char-b, char-c"


def test_domainerror_件数をメッセージへ差し込める() -> None:
    error = DomainError(ErrorCode.CHARACTER_COUNT_MISMATCH, expected_count=14, actual_count=13)

    assert "14" in error.message
    assert "13" in error.message


def test_domainerror_次元をメッセージへ差し込める() -> None:
    error = DomainError(
        ErrorCode.EMBEDDING_DIMENSION_MISMATCH, expected_dimension=256, actual_dimension=128
    )

    assert "256" in error.message
    assert "128" in error.message


def test_domainerror_差し込み引数は識別子と件数と次元だけに限られる() -> None:
    """任意文字列・例外・パスを受け取る口が構造として存在しないことの検証（R-15・R-27）。"""
    signature = inspect.signature(DomainError.__init__)
    hints = get_type_hints(DomainError.__init__)
    parameters = [name for name in signature.parameters if name not in {"self", "code"}]

    assert set(parameters) == {
        "identifiers",
        "expected_count",
        "actual_count",
        "expected_dimension",
        "actual_dimension",
    }
    # 識別子は str の列、件数・次元は int。それ以外の型を受け取らない。
    assert hints["identifiers"] == tuple[str, ...]
    for name in ("expected_count", "actual_count", "expected_dimension", "actual_dimension"):
        assert hints[name] == int | None


def test_domainerror_差し込み引数はすべてキーワード専用である() -> None:
    signature = inspect.signature(DomainError.__init__)

    for name, parameter in signature.parameters.items():
        if name in {"self", "code"}:
            continue
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY


def test_domainerror_任意文字列を連結する引数を持たない() -> None:
    """元例外・パス・原文を message に載せる経路が無いこと。"""
    signature = inspect.signature(DomainError.__init__)

    for rejected in ("detail", "message", "path", "profile_text", "cause"):
        with pytest.raises(TypeError):
            signature.bind(None, ErrorCode.EMBEDDING_MODEL_UNAVAILABLE, **{rejected: "秘密の原文"})


def test_domainerror_例外として送出できる() -> None:
    with pytest.raises(DomainError) as exc_info:
        raise DomainError(ErrorCode.PREFERENCE_EMPTY)

    assert exc_info.value.code is ErrorCode.PREFERENCE_EMPTY
