"""`reachable_text` 自体のテスト。この道具が漏洩を見落とさないことを先に固定する。"""

import json

import pytest

from tests.support.exception_chain import reachable_text, traceback_locals_text


def _decode_error(document: str) -> json.JSONDecodeError:
    try:
        json.loads(document)
    except json.JSONDecodeError as error:
        return error
    raise AssertionError("document unexpectedly parsed")


def test_例外自身のメッセージを含む() -> None:
    assert "見つからない" in reachable_text(ValueError("見つからない"))


def test_causeを辿る() -> None:
    cause = ValueError("原因")
    error = RuntimeError("結果")
    error.__cause__ = cause

    assert "原因" in reachable_text(error)


def test_contextを辿る() -> None:
    context = ValueError("文脈")
    error = RuntimeError("結果")
    error.__context__ = context

    assert "文脈" in reachable_text(error)


def test_causeとcontextが両方設定されていても両方を辿る() -> None:
    """連鎖は**単線ではなく木**である。片方だけを辿ると偽陰性になる。

    `except` の中で `raise X from Y` と書くと、`__cause__`（= Y）と
    `__context__`（= 捕捉中の例外）の**両方**がセットされる。`__cause__` を優先して
    そこで打ち切ると、`__context__` 側にぶら下がった原文を「漏れていない」と誤判定する。
    この道具は「漏れていない」と言い切るために使うので、偽陰性は害が大きい。
    """
    with pytest.raises(RuntimeError) as raised:
        try:
            raise ValueError("文脈の秘密")
        except ValueError:
            raise RuntimeError("結果") from ValueError("原因の秘密")

    text = reachable_text(raised.value)

    assert "原因の秘密" in text
    assert "文脈の秘密" in text


def test_json_decode_errorのパース対象文字列を暴く() -> None:
    """`repr` にも `str` にも出ないが `.doc` から到達できる文字列を捕まえる。"""
    decode_error = _decode_error('{"profile_text": "目印" ')

    assert "目印" not in repr(decode_error)
    assert "目印" in reachable_text(decode_error)


def _raise_holding(secret: str) -> None:
    """`secret` をフレームローカルに掴んだまま失敗する（引数もフレームローカルである）。"""
    raise ValueError("失敗")


def test_トレースバックのフレームローカルを暴く() -> None:
    """連鎖に何も残っていなくても、トレースバック経由では原文へ到達できる。"""
    with pytest.raises(ValueError) as raised:
        _raise_holding("フレームローカルの目印")

    assert "フレームローカルの目印" not in reachable_text(raised.value)
    assert "フレームローカルの目印" in traceback_locals_text(raised.value)


def test_トレースバックを落とせば何も到達しない() -> None:
    with pytest.raises(ValueError) as raised:
        _raise_holding("フレームローカルの目印")

    cleared = raised.value.with_traceback(None)

    assert traceback_locals_text(cleared) == ""


def test_連鎖が循環しても停止する() -> None:
    first = RuntimeError("一")
    second = RuntimeError("二")
    first.__context__ = second
    second.__context__ = first

    text = reachable_text(first)

    assert "一" in text
    assert "二" in text
