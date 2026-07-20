"""好み入力の正規化と検証（design.md §3.3・R-8〜R-12）。

正規化は**固定順序**で行う。順序が変わると境界値の判定が変わるため、仕様の一部である。

1. NFKC 正規化
2. Unicode カテゴリ `Cc`（制御）・`Cf`（書式・ZWSP/ZWNJ/ZWJ/BOM）の除去
   （改行・タブなど空白扱いの制御文字は、次段の空白除去へ委ねるため半角スペースへ畳む）
3. 前後の空白除去（`str.strip()` の既定＝`str.isspace()` が真の全文字）
4. 判定（0文字 → `PREFERENCE_EMPTY`／201文字以上 → `PREFERENCE_TOO_LONG`）

**文字数は正規化後の Python 文字数（コードポイント数）で数える。** トークン数ではない
（domain にトークナイザ依存を持ち込まず、境界値テストを書けるようにするため）。

R-9 の「推論の前に」は実行順序で保証する（application のユースケースが `from_raw` を最初に呼ぶ）。
"""

import unicodedata
from dataclasses import dataclass
from typing import Final

from app.domain.errors import DomainError, ErrorCode

MAX_PREFERENCE_LENGTH: Final = 200


def _remove_invisible(text: str) -> str:
    """制御文字・書式文字を除去する（空白扱いの制御文字は半角スペースへ畳む）。"""
    characters: list[str] = []
    for character in text:
        category = unicodedata.category(character)
        if category == "Cf":
            continue
        if category == "Cc":
            if character.isspace():
                characters.append(" ")
            continue
        characters.append(character)
    return "".join(characters)


def normalize_preference(raw: str) -> str:
    """好み入力の正規化のみを行う（判定は `Preference` の不変条件が担う）。

    空白除去は **`str.strip()` の既定**（`str.isspace()` が真の全文字）に委ねる。
    除去対象を明示列挙すると既定の真部分集合にしかならず、U+2028（行区切り）・
    U+2029（段落区切り）・U+1680（オガム空白）のような
    「NFKC 分解を持たず `Cc`/`Cf` でもない空白」を取りこぼす。
    既定は全角スペース U+3000 も NBSP U+00A0 も含むため、design.md §3.3 の要求を満たす。
    """
    return _remove_invisible(unicodedata.normalize("NFKC", raw)).strip()


@dataclass(frozen=True, slots=True)
class Preference:
    """正規化済みの好み入力。生成口は `from_raw` のみ。"""

    value: str

    def __post_init__(self) -> None:
        length = len(self.value)
        if length == 0:
            raise DomainError(ErrorCode.PREFERENCE_EMPTY)
        if length > MAX_PREFERENCE_LENGTH:
            raise DomainError(ErrorCode.PREFERENCE_TOO_LONG)

    @classmethod
    def from_raw(cls, raw: str) -> "Preference":
        return cls(normalize_preference(raw))
