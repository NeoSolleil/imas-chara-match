"""T07: `Preference.from_raw`（design.md §3.3・R-8〜R-12）。

正規化の固定順序: NFKC → `Cc`/`Cf` 除去 → 空白除去 → 判定。
文字数は**正規化後のコードポイント数**であってトークン数ではない。
"""

import pytest

from app.domain.errors import DomainError, ErrorCode
from app.domain.preference import MAX_PREFERENCE_LENGTH, Preference

ZWSP = "​"  # ZERO WIDTH SPACE
ZWNJ = "‌"  # ZERO WIDTH NON-JOINER
ZWJ = "‍"  # ZERO WIDTH JOINER
BOM = "﻿"  # ZERO WIDTH NO-BREAK SPACE (BOM)
IDEOGRAPHIC_SPACE = "　"  # 全角スペース
VS16 = "️"  # VARIATION SELECTOR-16（絵文字の異体字セレクタ）
LINE_SEPARATOR = " "  # LINE SEPARATOR（カテゴリ Zl・改行そのもの）
PARAGRAPH_SEPARATOR = " "  # PARAGRAPH SEPARATOR（カテゴリ Zp）
OGHAM_SPACE = " "  # OGHAM SPACE MARK（カテゴリ Zs・NFKC で変わらない）


def test_定数_上限は200文字である() -> None:
    assert MAX_PREFERENCE_LENGTH == 200


def test_from_raw_通常の文から好み入力を作れる() -> None:
    preference = Preference.from_raw("明るくて元気なアイドルが好き")

    assert preference.value == "明るくて元気なアイドルが好き"


def test_from_raw_空文字は拒否される() -> None:
    """R-8。"""
    with pytest.raises(DomainError) as exc_info:
        Preference.from_raw("")

    assert exc_info.value.code is ErrorCode.PREFERENCE_EMPTY


@pytest.mark.parametrize(
    ("label", "raw"),
    [
        ("半角スペース", "   "),
        ("全角スペース", IDEOGRAPHIC_SPACE * 3),
        ("改行", "\n\n"),
        ("タブ", "\t\t"),
        ("全角スペースと改行", IDEOGRAPHIC_SPACE + "\n" + IDEOGRAPHIC_SPACE),
        ("行区切り", LINE_SEPARATOR * 2),
        ("段落区切り", PARAGRAPH_SEPARATOR * 2),
        ("オガム空白", OGHAM_SPACE * 2),
        ("行区切りと半角スペース", " " + LINE_SEPARATOR + " "),
    ],
)
def test_from_raw_空白文字だけの入力は拒否される(label: str, raw: str) -> None:
    """R-8: 空白のみは正規化後に0文字となる。

    U+2028 / U+2029 / U+1680 は `str.isspace()` が真だが、NFKC 分解を持たず
    カテゴリも `Cc`/`Cf` ではない。空白除去がこれらを落とせないと、
    「空白と改行のみ」の入力が受理されてしまう（U+2028 は改行そのものである）。
    """
    with pytest.raises(DomainError) as exc_info:
        Preference.from_raw(raw)

    assert exc_info.value.code is ErrorCode.PREFERENCE_EMPTY, label


@pytest.mark.parametrize("raw", [ZWSP, ZWNJ, ZWJ, BOM, ZWSP + ZWJ + BOM])
def test_from_raw_ゼロ幅文字だけの入力は拒否される(raw: str) -> None:
    """R-8・R-11: `Cf` は正規化で除去される。"""
    with pytest.raises(DomainError) as exc_info:
        Preference.from_raw(raw)

    assert exc_info.value.code is ErrorCode.PREFERENCE_EMPTY


def test_from_raw_1文字は受理される() -> None:
    """R-10。"""
    assert Preference.from_raw("あ").value == "あ"


def test_from_raw_200文字ちょうどは受理される() -> None:
    """R-10 の境界。"""
    raw = "あ" * 200

    assert Preference.from_raw(raw).value == raw


def test_from_raw_201文字は拒否される() -> None:
    """R-9 の境界。"""
    with pytest.raises(DomainError) as exc_info:
        Preference.from_raw("あ" * 201)

    assert exc_info.value.code is ErrorCode.PREFERENCE_TOO_LONG


def test_from_raw_文字数は正規化後に数える() -> None:
    """200文字＋末尾改行は、正規化で改行が落ちるため受理される（design.md §5.2）。"""
    assert Preference.from_raw("あ" * 200 + "\n").value == "あ" * 200


def test_from_raw_前後の空白と改行の有無で等価になる() -> None:
    """R-11: 同一の正規化結果は同一の推薦を生む。"""
    base = Preference.from_raw("元気なアイドル")

    assert Preference.from_raw("  元気なアイドル  ") == base
    assert Preference.from_raw("\n元気なアイドル\n") == base
    assert Preference.from_raw(IDEOGRAPHIC_SPACE + "元気なアイドル" + IDEOGRAPHIC_SPACE) == base
    assert Preference.from_raw("\t 元気なアイドル \n") == base


def test_from_raw_ゼロ幅文字と制御文字が混ざっても等価になる() -> None:
    """R-11。"""
    base = Preference.from_raw("元気なアイドル")
    noisy = f"{BOM} 元気{ZWSP}なアイドル{ZWJ}\x00 "

    assert Preference.from_raw(noisy) == base


@pytest.mark.parametrize(
    ("label", "raw"),
    [
        ("記号のみ", "!!!???"),
        ("絵文字", "\U0001f600\U0001f496"),
        ("英語", "I like cheerful idols"),
        ("数字", "12345"),
    ],
)
def test_from_raw_文字種を理由に拒否しない(label: str, raw: str) -> None:
    """R-12。"""
    assert Preference.from_raw(raw).value != "", label


def test_from_raw_異体字セレクタ付きの絵文字は保持される() -> None:
    """K4 の固定: U+FE0F はカテゴリ `Mn` であり `Cc`/`Cf` 除去の対象にならない。"""
    raw = "❤" + VS16  # ❤️

    preference = Preference.from_raw(raw)

    assert preference.value == raw
    assert len(preference.value) == 2


def test_from_raw_nfkcの全角から半角への変換を行う() -> None:
    """K4 の固定: NFKC の副作用を期待値として明示する。"""
    assert Preference.from_raw("ＡＢＣ").value == "ABC"
    assert Preference.from_raw("１２３").value == "123"


def test_from_raw_nfkcで合成文字が展開され文字数が増える() -> None:
    """K4 の固定: 文字数は**正規化後**のコードポイント数で数える。"""
    preference = Preference.from_raw("㍿")

    assert preference.value == "株式会社"
    assert len(preference.value) == 4


def test_from_raw_nfkcの展開で上限を超えると拒否される() -> None:
    """K4 の固定: 展開後に201文字となる入力は拒否される。"""
    raw = "㍿" * 51  # 正規化後 204 文字

    with pytest.raises(DomainError) as exc_info:
        Preference.from_raw(raw)

    assert exc_info.value.code is ErrorCode.PREFERENCE_TOO_LONG


def test_from_raw_文中の改行は保持される() -> None:
    """前後の空白除去であって、文中の内容を落とすわけではない。"""
    preference = Preference.from_raw("明るい子\nかわいい子")

    assert "明るい子" in preference.value
    assert "かわいい子" in preference.value


def test_preference_不変条件は直接構築でも守られる() -> None:
    with pytest.raises(DomainError) as exc_info:
        Preference("")

    assert exc_info.value.code is ErrorCode.PREFERENCE_EMPTY

    with pytest.raises(DomainError) as too_long:
        Preference("あ" * 201)

    assert too_long.value.code is ErrorCode.PREFERENCE_TOO_LONG


def test_from_raw_同一入力は毎回同一の結果を返す() -> None:
    """R-25: 正規化が決定的であること。"""
    raw = f" {BOM}明るくて{ZWSP}元気なアイドル\n"

    results = [Preference.from_raw(raw).value for _ in range(10)]

    assert len(set(results)) == 1
