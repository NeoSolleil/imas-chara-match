"""漏洩走査の共通ヘルパ（R-14・R-15・R-27）。

**否定形（「〜が現れない」）の主張は、何もしなくても自明に緑になりやすい。**
そこで走査は必ず2段構えにする。

1. **走査語（needle）は実物から取り出す** — 実際に書き出したフィクスチャ（T27）、
   実際に注入した障害（T31）。仕様側の定数を写経して探すのではないため、
   Given が届いていない場合に走査が空回りしない。
2. **走査の前に「走査語が漏洩源に実在すること」「走査対象が非空であること」を主張する**
   （`assert_present_in_source`・`assert_absent`）。片方でも空なら、その時点で失敗させる。

**走査語の最小形は素の文字列（部分一致）である。** 表記ゆれを見分ける必要がある
呼び出し側（`unicode_escape` 形・数値の桁境界＝T27）だけが `pattern` を添え、
照合をその正規表現に委ねる。`literal` は照合には使わず、実在確認と報告に使う。
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Needle:
    """走査語1件。

    `literal` は漏洩源での実在確認と失敗報告に、照合は `pattern`（無ければ素の部分一致）で行う。
    """

    literal: str
    pattern: re.Pattern[str] | None = None

    def search(self, haystack: str) -> bool:
        """走査対象に現れるか。`pattern` があればそちらを正とする。"""
        if self.pattern is None:
            return self.literal in haystack
        return self.pattern.search(haystack) is not None


def plain_needles(literals: Iterable[str]) -> tuple[Needle, ...]:
    """素の部分一致で照合する走査語の列。"""
    return tuple(Needle(literal) for literal in literals)


def assert_present_in_source(needles: tuple[Needle, ...], source: str, label: str) -> None:
    """走査語が漏洩源に**実在する**ことを先に確かめる（空回りの検出）。"""
    missing = [needle.literal for needle in needles if needle.literal not in source]
    assert not missing, f"{label}が漏洩源に存在しない（走査が空回りしている）: {missing}"


def assert_absent(haystack: str, needles: tuple[Needle, ...], label: str, target: str) -> None:
    """走査対象に走査語が1つも現れないこと。走査語・走査対象が空なら、その時点で失敗させる。"""
    assert needles, f"{label}が1つも無い（走査が空回りしている）"
    assert haystack, f"{target}が空である（走査が空回りしている）"

    found = [needle.literal for needle in needles if needle.search(haystack)]
    assert not found, f"{target}に{label}が現れた: {found}"
