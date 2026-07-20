"""束ね: 非公開データの非流出（Rule R-14・R-15・T27）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する。

**この Rule は「〜が現れない」という否定形ばかりで、何もしなくても自明に緑になりやすい。**
そこで走査は2段構えにしてある。

1. **走査語（needle）はフィクスチャが実際に書き出したファイルから取り出す**。
   `tmp_path` の台帳 JSON に書かれたプロフィール文そのもの、埋め込みインデックス JSON に
   書かれたベクトル成分そのものを読み、それを探す。仕様側の定数を写経して探すのではないため、
   Given が候補へ届いていない場合（＝目印が存在しない場合）に走査が空回りしない。
2. **各走査で「走査語が非空であること」「走査対象が非空であること」を先に主張する**
   （`tests.support.leak_scanning`）。片方でも空なら、その時点で失敗させる。
   加えて、目印を指定したシナリオでは**目印が台帳に実在すること**を明示的に主張する。

走査語は生の形（UTF-8 のまま）と `unicode_escape` の形の両方で探す。
`json.dumps(..., ensure_ascii=True)` を経由して漏れた場合、本文には `\\u30e0...` の
形で現れるため、生の形だけを見る走査はすり抜けられる。

**埋め込みベクトルは候補側と好み入力側の両方を走査する。** R-15 の「`embedding` を
一切含めない」は候補側だけの話ではない。好み入力側（クエリ）のベクトルは
**ユーザーが書いた好み入力そのものに由来する**ため、プライバシーの観点ではむしろ
慎重に扱うべき対象である。走査語は `tests.support.vectors` が好み入力側の単位ベクトルへ
特徴的な成分値を持たせている（1-hot にしていない）ことに乗っている。

**正規の出力（類似度）と重なる走査語は捨てる。** 類似度は API 契約上の正規の出力
（`similarity`）であり、それに一致する走査語を残すと必ず「漏れている」と誤検出する。
除外の照合先は**実際の類似度**（フィクスチャの指定値と、200 応答が載せた値）から採る。

**`logging` を経由しない出力も走査する。** `caplog` はハンドラ経由のログしか捕捉しない。
`print` や `sys.stdout`／`sys.stderr` への直接書き込みは素通りするため、走査対象は
`RecommendationContext.captured_output_text`（ログ ＋ `capfd` の stdout/stderr）とする。
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Final

from pytest_bdd import given, scenario, then

from tests.conftest import FEATURE_FILE
from tests.step_defs.seam import (
    CATALOG_FILE_NAME,
    INDEX_FILE_NAME,
    PROFILE_TEXT_MARKER,
    RecommendationContext,
    character_id_for_label,
)
from tests.support.leak_scanning import Needle, assert_absent, assert_present_in_source

# 数値の走査語に使う短縮形の長さ。`repr` そのままの17桁だけでなく、整形を挟んで
# （例: numpy の既定の8有効桁）漏れた場合も拾えるようにするための前方一致。
_TRUNCATED_LENGTH: Final = 9

# 数値の走査語は**桁の境界**で照合する。単純な部分文字列照合だと、直交成分 `0.8`
# （類似度 0.60 の相方）が正規の出力 `"similarity":0.85` に一致して誤検出になる。
_LEFT_BOUNDARY: Final = r"(?<![\d.])"
_RIGHT_BOUNDARY: Final = r"(?![\d.])"


def _text_needle(text: str) -> Needle:
    """文字列の走査語。生の形と `unicode_escape` の形（`\\u30e0...`）の両方を探す。

    `json.dumps(..., ensure_ascii=True)` を経由して漏れた場合、本文には後者の形で
    現れるため、生の形だけを見る走査はすり抜けられる。
    """
    escaped = text.encode("unicode_escape").decode("ascii")
    forms = (text,) if escaped == text else (text, escaped)
    return Needle(text, re.compile("|".join(re.escape(form) for form in forms)))


def _number_needles(value: float, legitimate: tuple[str, ...]) -> tuple[Needle, ...]:
    """数値の走査語。`repr` の完全一致と、短縮形の前方一致。

    **正規の出力語彙（類似度）と重なる走査語は捨てる。** 直交成分には
    `sqrt(1 - 0.60^2) = 0.8` のように、別のキャラクターの類似度 `0.80` と
    値そのものが一致するものがあり、走査語に残すと必ず誤検出になる。
    短縮形も同様に、`0.8` が `0.85` の前方一致になる形は捨てる。
    """
    full = repr(value)
    forms = [full] if len(full) <= _TRUNCATED_LENGTH else [full, full[:_TRUNCATED_LENGTH]]
    return tuple(
        Needle(form, re.compile(_LEFT_BOUNDARY + re.escape(form) + _RIGHT_BOUNDARY))
        if form == full
        else Needle(form, re.compile(_LEFT_BOUNDARY + re.escape(form)))
        for form in forms
        if not any(similarity.startswith(form) for similarity in legitimate)
    )


def _read_payload(context: RecommendationContext, file_name: str) -> dict[str, Any]:
    assert _fixture_path(context, file_name).exists(), (
        "先に推薦を要求してフィクスチャを書き出すこと"
    )
    payload: dict[str, Any] = json.loads(_fixture_text(context, file_name))
    return payload


def _fixture_path(context: RecommendationContext, file_name: str) -> Path:
    return context.tmp_path / file_name


def _fixture_text(context: RecommendationContext, file_name: str) -> str:
    return _fixture_path(context, file_name).read_text(encoding="utf-8")


def _profile_text_needles(context: RecommendationContext) -> tuple[Needle, ...]:
    """台帳ファイルへ**実際に書き出された**プロフィール文（空でないもの）。

    目印を埋めた行はその本文ごと走査語になる（目印はその部分文字列である）。

    **走査語は台帳の生テキストをパースして作るため、`assert_present_in_source` の実在確認は
    ここでは恒真である**（同じファイルを照合先にしている）。目印が実際に書かれたかどうかは
    別途 `_assert_profile_text_absent` が `PROFILE_TEXT_MARKER` で明示的に主張する。
    実在確認がここで働くのは、走査語が1件も採れない（＝台帳が空）場合である。
    """
    records: list[dict[str, Any]] = _read_payload(context, CATALOG_FILE_NAME)["characters"]
    texts = dict.fromkeys(
        str(record["profile_text"]) for record in records if record["profile_text"]
    )
    return tuple(_text_needle(text) for text in texts)


def _legitimate_similarity_forms(context: RecommendationContext) -> tuple[str, ...]:
    """応答が**正規に**載せる類似度の文字列表現（走査語から除くための照合先）。

    フィクスチャに指定した目標値と、200 応答が実際に載せた値の両方を採る。後者は
    計算結果なので最下位ビットが目標値とずれうる。片方だけでは取りこぼす。
    """
    forms = [repr(spec.similarity) for spec in context.specs]
    if context.response.status_code == 200:
        forms += [repr(float(item["similarity"])) for item in context.items]
    return tuple(forms)


def _index_embedding_needles(context: RecommendationContext) -> tuple[Needle, ...]:
    """**候補側**（インデックスファイルへ書き出されたベクトル）の成分の文字列表現。"""
    records: list[dict[str, Any]] = _read_payload(context, INDEX_FILE_NAME)["embeddings"]
    legitimate = _legitimate_similarity_forms(context)
    values = dict.fromkeys(
        float(value) for record in records for value in list(record["vector"]) if value
    )
    return tuple(needle for value in values for needle in _number_needles(value, legitimate))


def _query_embedding_needles(context: RecommendationContext) -> tuple[Needle, ...]:
    """**好み入力側**（クエリ）のベクトルの成分の文字列表現。

    走査語は**アプリへ実際に渡ったベクトル**（偽モデルが返す値）から採る。
    好み入力側は 1-hot ではなく特徴的な成分値を持つため（`tests.support.vectors`）、
    正規の出力とも候補側の成分とも重ならない走査語になる。
    """
    legitimate = _legitimate_similarity_forms(context)
    values = dict.fromkeys(value for value in context.recorder.vector if value)
    return tuple(needle for value in values for needle in _number_needles(value, legitimate))


def _assert_profile_text_absent(context: RecommendationContext, haystack: str, target: str) -> None:
    catalog_text = _fixture_text(context, CATALOG_FILE_NAME)
    # **目印を指定したシナリオでは、それが台帳に実在することを言い切る。** 走査語自体は
    # 同じファイルから採るので実在確認が恒真になり、「Given が届かず目印が書かれなかった」
    # 空回りをそれだけでは暴けない。この1行がその歯止めである（R-14・R-15）。
    if context.marked_profile_ids:
        assert PROFILE_TEXT_MARKER in catalog_text, (
            "目印が台帳に書かれていない（Given が届いていない＝走査が空回りしている）"
        )

    needles = _profile_text_needles(context)
    assert_present_in_source(needles, catalog_text, "プロフィール文")
    assert_absent(haystack, needles, "プロフィール文", target)


def _assert_embedding_absent(context: RecommendationContext, haystack: str, target: str) -> None:
    """候補側と好み入力側の**両方**の埋め込みベクトルが現れないこと（R-15）。

    好み入力側を別立てで走査するのは、候補側の走査語では**クエリベクトルの漏洩を
    一切捕まえられない**ためである（成分が重ならない）。
    """
    index_needles = _index_embedding_needles(context)
    assert_present_in_source(
        index_needles, _fixture_text(context, INDEX_FILE_NAME), "候補側の埋め込みベクトルの数値列"
    )
    assert_absent(haystack, index_needles, "候補側の埋め込みベクトルの数値列", target)

    query_needles = _query_embedding_needles(context)
    assert_present_in_source(
        query_needles,
        repr(list(context.recorder.vector)),
        "好み入力側の埋め込みベクトルの数値列",
    )
    assert_absent(haystack, query_needles, "好み入力側の埋め込みベクトルの数値列", target)


# --- Rule 固有のステップ ----------------------------------------------------------------------


@given("キャラクターA のプロフィール文に一意の目印となる語句が含まれている")
def プロフィール文に目印が含まれている(recommendation_context: RecommendationContext) -> None:
    recommendation_context.marked_profile_ids = (character_id_for_label("キャラクターA"),)


@given("ログレベルがデバッグに設定されている")
def ログレベルがデバッグである(recommendation_context: RecommendationContext) -> None:
    """最も冗長な水準で捕捉する。ここで初めて INFO/DEBUG が `caplog` に載る。"""
    recommendation_context.caplog.set_level(logging.DEBUG)


@then("推薦レスポンスの全体にプロフィール文の目印となる語句が現れない")
def レスポンスにプロフィール文が現れない(recommendation_context: RecommendationContext) -> None:
    assert recommendation_context.response.status_code == 200
    _assert_profile_text_absent(
        recommendation_context, recommendation_context.response.text, "推薦レスポンス"
    )


@then("推薦レスポンスの全体に埋め込みベクトルの数値列が現れない")
def レスポンスに埋め込みベクトルが現れない(recommendation_context: RecommendationContext) -> None:
    assert recommendation_context.response.status_code == 200
    _assert_embedding_absent(
        recommendation_context, recommendation_context.response.text, "推薦レスポンス"
    )


@then("失敗メッセージにプロフィール文の目印となる語句が現れない")
def 失敗メッセージにプロフィール文が現れない(recommendation_context: RecommendationContext) -> None:
    body: dict[str, Any] = recommendation_context.response.json()
    message = str(body["message"])

    assert message, "失敗メッセージが空である"
    # 本文全体を見る。`message` だけでなく `code` 等へ紛れ込んだ場合も捕まえる（§5.4）。
    _assert_profile_text_absent(
        recommendation_context, recommendation_context.response.text, "失敗の応答本文"
    )


@then("出力されたログに埋め込みベクトルの数値列が現れない")
def ログに埋め込みベクトルが現れない(recommendation_context: RecommendationContext) -> None:
    """走査対象は `logging` だけでなく stdout/stderr まで含む（`captured_output_text`）。"""
    _assert_embedding_absent(
        recommendation_context,
        recommendation_context.captured_output_text,
        "捕捉したログと標準出力・標準エラー出力",
    )


@then("出力されたログにプロフィール文の目印となる語句が現れない")
def ログにプロフィール文が現れない(recommendation_context: RecommendationContext) -> None:
    _assert_profile_text_absent(
        recommendation_context,
        recommendation_context.captured_output_text,
        "捕捉したログと標準出力・標準エラー出力",
    )


# --- 束ね -------------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "推薦レスポンスにプロフィール文と埋め込みベクトルが現れない")
def test_推薦レスポンスにプロフィール文と埋め込みベクトルが現れない() -> None:
    """@R-14: 成功応答の本文に `profile_text`・`embedding` が一切現れない。"""


@scenario(FEATURE_FILE, "データ不備の失敗メッセージにプロフィール文の断片が含まれない")
def test_データ不備の失敗メッセージにプロフィール文の断片が含まれない() -> None:
    """@R-15: 503 の応答本文に原文の断片が現れない（`JSONDecodeError.doc` 経路を含む）。"""


@scenario(FEATURE_FILE, "デバッグログレベルでも埋め込みベクトルがログに出力されない")
def test_デバッグログレベルでも埋め込みベクトルがログに出力されない() -> None:
    """@R-15: 最も冗長な水準のログにも `embedding`・`profile_text` が現れない。"""
