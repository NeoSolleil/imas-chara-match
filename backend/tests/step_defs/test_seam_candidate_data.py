"""受け入れシナリオの土台（候補データ側）の単体テスト。

**なぜ土台にテストが要るか**: このモジュールはシナリオを1件も束ねない。
`RecommendationContext` のフィールドが `_build_settings` に届かず空回りしていても、
後続タスク（T23〜T31）が束ねるまで誰も気づけない。そこで「フィールドを立てると
期待の `ErrorCode` に到達する」ことをここで固定する。

観測点は **API 境界の応答**である（tasks.md §0.3）。土台が壊れれば
後続タスクのシナリオも壊れるので、ここが緑であることが前提条件になる。
"""

from app.domain.errors import MESSAGE_TEMPLATES, ErrorCode
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import (
    CATALOG_FILE_NAME,
    PROFILE_TEXT_MARKER,
    RecommendationContext,
    request_recommendation,
    start_client,
)
from tests.support.candidates import DEFAULT_CHARACTER_COUNT
from tests.support.vectors import is_similarity_close

_PREFERENCE = "努力家で不器用だけど芯が強い子"


def _dimension_mismatch_message(*, expected: int, actual: int) -> str:
    """次元不一致の期待メッセージ。**テンプレートから導く**（文言の写経をしない）。

    2つの失敗点（インデックス内の**混在** vs 宣言次元と設定の不一致）は同じ `ErrorCode` を
    持つため、コードだけでは見分けがつかない。区別に必要なのは差し込まれた次元の組であって
    定型文そのものではないので、文言は `MESSAGE_TEMPLATES` から取る。
    """
    return MESSAGE_TEMPLATES[ErrorCode.EMBEDDING_DIMENSION_MISMATCH].format(
        expected_dimension=expected, actual_dimension=actual
    )


class Test既定の文脈:
    def test_既定_200で14件返る(self, recommendation_context: RecommendationContext) -> None:
        request_recommendation(recommendation_context, _PREFERENCE)

        assert recommendation_context.response.status_code == 200
        assert len(recommendation_context.items) == DEFAULT_CHARACTER_COUNT

    def test_類似度の指定_指定した値がそのまま返る(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.similarity_overrides = {
            "char-a": 0.90,
            "char-b": 0.70,
            "char-c": 0.50,
        }

        request_recommendation(recommendation_context, _PREFERENCE)

        by_id = {item["character_id"]: item for item in recommendation_context.items}
        assert is_similarity_close(by_id["char-a"]["similarity"], 0.90)
        assert is_similarity_close(by_id["char-b"]["similarity"], 0.70)
        assert is_similarity_close(by_id["char-c"]["similarity"], 0.50)

    def test_同値の類似度_厳密に一致する(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.similarity_overrides = {"char-a": 0.75, "char-b": 0.75}

        request_recommendation(recommendation_context, _PREFERENCE)

        by_id = {item["character_id"]: item for item in recommendation_context.items}
        assert by_id["char-a"]["similarity"] == by_id["char-b"]["similarity"]


class Test候補データの不備:
    def test_モデル識別子の不一致(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.index_model_id = "other-embedding-model"

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.EMBEDDING_MODEL_ID_MISMATCH)

    def test_次元の混在_混在そのもので失敗する(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.index_dimension = 768
        recommendation_context.odd_dimension = 1024

        request_recommendation(recommendation_context, _PREFERENCE)

        body = assert_error_body(recommendation_context, ErrorCode.EMBEDDING_DIMENSION_MISMATCH)
        # **失敗点の区別が要る。** 宣言次元（768）と設定の期待（256）の不一致でも同じコードに
        # なるため、コードだけを見ると `odd_dimension` が効いていなくても緑になる。
        # 「768 を期待して 1024 を得た」＝インデックス内の**混在**が検出された証拠を要求する。
        assert body["message"] == _dimension_mismatch_message(expected=768, actual=1024)

    def test_次元が一様なら混在ではなく宣言次元の不一致になる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.index_dimension = 768

        request_recommendation(recommendation_context, _PREFERENCE)

        body = assert_error_body(recommendation_context, ErrorCode.EMBEDDING_DIMENSION_MISMATCH)
        assert body["message"] == _dimension_mismatch_message(expected=256, actual=768)

    def test_インデックスが0件(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.index_empty = True

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.EMBEDDING_INDEX_EMPTY)

    def test_ノルム0の埋め込み(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.zero_norm_ids = ("char-b",)

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.EMBEDDING_ZERO_NORM)

    def test_識別子集合の不一致(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.catalog_missing_ids = ("char-c",)

        request_recommendation(recommendation_context, _PREFERENCE)

        body = assert_error_body(recommendation_context, ErrorCode.CHARACTER_ID_SET_MISMATCH)
        assert "char-c" in body["message"]

    def test_件数が13件(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.character_count = 13

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.CHARACTER_COUNT_MISMATCH)

    def test_空のプロフィール文_識別子を特定できる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.empty_profile_text_ids = ("char-b",)

        request_recommendation(recommendation_context, _PREFERENCE)

        body = assert_error_body(recommendation_context, ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY)
        assert "char-b" in body["message"]


class Testプロフィール文の目印:
    def test_目印が台帳ファイルに実際に書かれている(
        self, recommendation_context: RecommendationContext
    ) -> None:
        """**この検証を省くと後続の走査が空回りする。**

        「目印がレスポンスに現れない」は、目印がどこにも存在しなければ自明に成り立つ。
        R-14・R-15 が意味を持つのは、目印が非公開データ側に**確かに置かれている**ときだけ。
        """
        recommendation_context.marked_profile_ids = ("char-a",)

        start_client(recommendation_context)

        catalog = (recommendation_context.tmp_path / CATALOG_FILE_NAME).read_text(encoding="utf-8")
        assert PROFILE_TEXT_MARKER in catalog

    def test_目印を埋めても正常に推薦できる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.marked_profile_ids = ("char-a",)

        request_recommendation(recommendation_context, _PREFERENCE)

        assert recommendation_context.response.status_code == 200

    def test_目印は応答本文に現れない(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.marked_profile_ids = ("char-a",)

        request_recommendation(recommendation_context, _PREFERENCE)

        assert PROFILE_TEXT_MARKER not in recommendation_context.response.text

    def test_目印は失敗メッセージに現れない(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.marked_profile_ids = ("char-a",)
        recommendation_context.empty_profile_text_ids = ("char-b",)

        request_recommendation(recommendation_context, _PREFERENCE)

        assert recommendation_context.response.status_code == 503
        assert PROFILE_TEXT_MARKER not in recommendation_context.response.text
