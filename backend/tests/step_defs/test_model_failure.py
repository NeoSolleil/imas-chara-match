"""束ね: モデル障害時の扱い（Rule R-27・R-28・T31）。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。backend/ 配下へコピーしない。
束ねるのは T31 が担当する2シナリオのみで、他のシナリオは各束ねタスクが持つ。

各シナリオが確かめること:

- R-27: 埋め込みモデルのロードに失敗しても**アプリは起動し**（design.md §7.2）、推薦要求が
  `EMBEDDING_MODEL_UNAVAILABLE`（**503**）で失敗する。応答本文にモデル名・ファイルパス・
  スタックトレースが現れない。
- R-28: 推論がタイムアウト時間を超えると `EMBEDDER_TIMEOUT`（**504**）で失敗する。

**R-27 は「〜が現れない」という否定形なので、何もしなくても自明に緑になりやすい。**
（T27 の非公開データ走査と同じ危険である。）そこで走査は次の2段構えにしてある。

1. **走査語（needle）は「実際に注入した障害」から取り出す**。Given が送出させる例外は、
   モデル名・ファイルパス・実在するスタックトレースを**持った状態で**作られる
   （`_build_model_load_error`）。仕様側の定数を写経して探すのではないため、
   障害が届いていない場合に走査が空回りしない。
2. **走査の前に「走査語が漏洩源に実在すること」「走査対象が非空であること」を主張する**
   （`_leak_source` と `tests.support.leak_scanning`）。片方でも空なら、その時点で失敗させる。

**R-28 は実時間を待たない**（KT6）。タイムアウトは 0.05 秒、推論の遅延は 0.3 秒に注入する。
既定の 5.0 秒を待つテストは書かない。タイムアウトの裏で走り続ける推論は 0.3 秒で終わるため、
後続テストへの干渉も最小になる。
"""

import traceback
from typing import Final

from pytest_bdd import given, scenario, then

from app.domain.errors import ErrorCode
from tests.conftest import FEATURE_FILE
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import (
    CATALOG_FILE_NAME,
    INDEX_FILE_NAME,
    RecommendationContext,
)
from tests.support.candidates import DEFAULT_MODEL_ID
from tests.support.leak_scanning import (
    Needle,
    assert_absent,
    assert_present_in_source,
    plain_needles,
)

# ロード失敗の元例外が抱える「漏れたら困るもの」。**実在する形で注入する**ことが要点で、
# これらが応答に現れないことをもって R-27 を確かめる。
_WEIGHT_FILE_PATH: Final = f"/opt/models/{DEFAULT_MODEL_ID}/pytorch_model.bin"
_MODEL_LOAD_ERROR_MESSAGE: Final = (
    f"failed to load {DEFAULT_MODEL_ID} from {_WEIGHT_FILE_PATH}: unexpected EOF"
)

# R-28 の注入値（KT6）。遅延はタイムアウトより長く、かつ実用的に短く保つ。
_TIMEOUT_SECONDS: Final = 0.05
_INFERENCE_DELAY_SECONDS: Final = 0.3

# 注入値の関係そのもの（遅延 > タイムアウト）は定数の性質なので、ステップの中で
# 毎回評価せずここで1度だけ言い切る。
assert _INFERENCE_DELAY_SECONDS > _TIMEOUT_SECONDS


def _build_model_load_error() -> RuntimeError:
    """モデル名・ファイルパス・**実在するスタックトレース**を持った例外を作る。

    一度実際に送出して捕まえるのは、`__traceback__` を持たせるためである。
    `__traceback__` が `None` の例外を注入すると「スタックトレースが現れない」の走査語が
    作れず、走査が空回りする。
    """
    try:
        raise RuntimeError(_MODEL_LOAD_ERROR_MESSAGE)
    except RuntimeError as raised:
        return raised


def _formatted_traceback(error: BaseException) -> str:
    return "".join(traceback.format_exception(error))


def _model_name_needles() -> tuple[Needle, ...]:
    return plain_needles((DEFAULT_MODEL_ID,))


def _file_path_needles(context: RecommendationContext) -> tuple[Needle, ...]:
    """ファイルパスの走査語。元例外が抱えるモデルの重みのパスと、設定が持つ実ファイルのパス。"""
    return plain_needles(
        (
            _WEIGHT_FILE_PATH,
            str(context.tmp_path / CATALOG_FILE_NAME),
            str(context.tmp_path / INDEX_FILE_NAME),
        )
    )


def _traceback_needles(error: BaseException) -> tuple[Needle, ...]:
    """スタックトレースの走査語。整形結果の各行そのもの（フレーム行・末尾の型付き行を含む）。

    行はいずれも `File "…/test_model_failure.py", line …` のように十分に特徴的で、
    正規のエラー本文（`{"code": …, "message": …}`）と偶然一致しない。
    """
    lines = (line.strip() for line in _formatted_traceback(error).splitlines())
    return plain_needles(line for line in lines if line)


def _leak_source(context: RecommendationContext, error: BaseException) -> str:
    """走査語が**実在する**ことを確かめるための照合先（＝漏れたらこう現れる、という形）。"""
    return "\n".join(
        (
            _formatted_traceback(error),
            str(context.tmp_path / CATALOG_FILE_NAME),
            str(context.tmp_path / INDEX_FILE_NAME),
        )
    )


def _injected_model_load_error(context: RecommendationContext) -> BaseException:
    error = context.model_load_error
    assert error is not None, "先に「埋め込みモデルの初期化が失敗する状態である」を置くこと"
    return error


# --- Rule 固有のステップ ----------------------------------------------------------------------


@given("埋め込みモデルの初期化が失敗する状態である")
def 埋め込みモデルの初期化が失敗する(recommendation_context: RecommendationContext) -> None:
    """偽 `SentenceTransformer` の構築時に送出させる（R-27）。

    アプリは**起動する**（design.md §7.2）。`RuriEmbedder` が未ロード状態を保持し、
    推薦要求のたびに `EMBEDDING_MODEL_UNAVAILABLE` として表面化する。
    """
    recommendation_context.model_load_error = _build_model_load_error()


@given("埋め込み器の推論が設定されたタイムアウト時間を超えて応答しない状態である")
def 推論がタイムアウト時間を超える(recommendation_context: RecommendationContext) -> None:
    """短いタイムアウトと、それより長い（が実用的に短い）推論遅延を注入する（KT6）。"""
    recommendation_context.timeout_seconds = _TIMEOUT_SECONDS
    recommendation_context.inference_delay_seconds = _INFERENCE_DELAY_SECONDS


@then("失敗が返る")
def 失敗が返る(recommendation_context: RecommendationContext) -> None:
    """モデル使用不能は 503（design.md §5.5）。**注入した障害が届いたこと**も確かめる。"""
    _injected_model_load_error(recommendation_context)

    assert recommendation_context.recorder.construction_count >= 1, (
        "モデルの構築が試みられていない（障害の注入が届いていない）"
    )
    assert_error_body(recommendation_context, ErrorCode.EMBEDDING_MODEL_UNAVAILABLE)


@then("失敗メッセージにモデル名・ファイルパス・スタックトレースが現れない")
def 失敗メッセージに内部情報が現れない(recommendation_context: RecommendationContext) -> None:
    """`message` だけでなく**応答本文の全体**を見る（`code` 等へ紛れ込んだ場合も捕まえる）。"""
    error = _injected_model_load_error(recommendation_context)
    source = _leak_source(recommendation_context, error)
    haystack = recommendation_context.response.text

    body: dict[str, object] = recommendation_context.response.json()
    assert str(body["message"]), "失敗メッセージが空である"

    for needles, label in (
        (_model_name_needles(), "モデル名"),
        (_file_path_needles(recommendation_context), "ファイルパス"),
        (_traceback_needles(error), "スタックトレース"),
    ):
        assert_present_in_source(needles, source, label)
        assert_absent(haystack, needles, label, "失敗の応答本文")


@then("タイムアウトを示す失敗が返る")
def タイムアウトを示す失敗が返る(recommendation_context: RecommendationContext) -> None:
    """タイムアウトは 504（design.md §5.5）。**推論が実際に試みられたこと**も確かめる。"""
    assert recommendation_context.recorder.encoded_texts, (
        "推論が試みられていない（遅延の注入が届いていない）"
    )
    assert_error_body(recommendation_context, ErrorCode.EMBEDDER_TIMEOUT, status=504)


# --- 束ね -------------------------------------------------------------------------------------


@scenario(FEATURE_FILE, "埋め込みモデルの初期化に失敗すると内部情報を出さずに失敗する")
def test_埋め込みモデルの初期化に失敗すると内部情報を出さずに失敗する() -> None:
    """@R-27: ロード失敗は 503。応答に内部情報（モデル名・パス・スタック）が現れない。"""


@scenario(FEATURE_FILE, "推論がタイムアウト時間を超えるとタイムアウトとして失敗する")
def test_推論がタイムアウト時間を超えるとタイムアウトとして失敗する() -> None:
    """@R-28: 推論がタイムアウト時間を超えると 504（`EMBEDDER_TIMEOUT`）。"""
