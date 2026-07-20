"""共通ステップの文言が Gherkin 原本と一字一句一致していることの回帰テスト。

**なぜ要るか**: ステップ定義の文言が原本と1文字でも違うと、pytest-bdd はそれを
「別のステップ」として扱う。T23〜T31 が束ねた瞬間に `StepDefinitionNotFoundError` で
落ちるが、原因が共通土台側にあることは束ねてみるまで分からない。
ここで原本と突き合わせておけば、ずれは束ねる前に露見する。

原本は `specs/0001-preference-recommendation/acceptance.feature`（相対参照・コピー禁止）。
"""

import re
from pathlib import Path
from typing import Final

import pytest

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import (
    BASELINE_REQUEST_PATTERN,
    PREFERENCE_REPEATED_REQUEST_PATTERN,
    PREFERENCE_REQUEST_PATTERN,
)

# Gherkin のステップ行から先頭のキーワードを落として本文だけを取り出す。
_STEP_LINE: Final = re.compile(r"^\s*(?:Given|When|Then|And)\s+(?P<text>.+?)\s*$")

# 共通ステップとして conftest に置いた文言（リテラル）。
_SHARED_LITERAL_STEPS: Final = (
    "14人のキャラクターについて有効な埋め込みインデックスが読み込まれている",
    "キャラクターB のプロフィール文が空である埋め込みインデックスが読み込まれている",
    "推薦一覧が返る",
    "推薦一覧は返らない",
    "推薦一覧の件数は14件である",
    "推薦一覧の順位は先頭から 1, 2, 3, ... 14 の連番である",
    "推薦一覧の類似度は先頭から末尾に向かって単調非増加である",
    "推薦一覧は取得済みの推薦一覧と識別子の並びも類似度の値も同一である",
    "データ不備を示す失敗が返る",
)

# パラメータを取る共通ステップ（正規表現で照合する）。
_SHARED_PATTERN_STEPS: Final = (
    BASELINE_REQUEST_PATTERN,
    PREFERENCE_REQUEST_PATTERN,
    PREFERENCE_REPEATED_REQUEST_PATTERN,
)


def _feature_step_texts() -> list[str]:
    lines = Path(FEATURE_FILE).read_text(encoding="utf-8").splitlines()
    return [matched.group("text") for line in lines if (matched := _STEP_LINE.match(line))]


@pytest.mark.parametrize("step_text", _SHARED_LITERAL_STEPS)
def test_共通ステップの文言が原本に存在する(step_text: str) -> None:
    assert step_text in _feature_step_texts()


@pytest.mark.parametrize("pattern", _SHARED_PATTERN_STEPS)
def test_共通ステップの正規表現が原本の文にマッチする(pattern: str) -> None:
    assert any(re.fullmatch(pattern, text) for text in _feature_step_texts())


def test_原本のステップ行を実際に読み取れている() -> None:
    """パーサが空振りしていれば上の2つは無意味に緑になる。件数で歯止めをかける。"""
    assert len(_feature_step_texts()) > 100
