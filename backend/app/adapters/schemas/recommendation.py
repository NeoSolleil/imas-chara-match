"""推薦 API の Pydantic v2 DTO と domain からの変換（design.md §5.2〜§5.4）。

**domain のエンティティをそのまま返さない。** ここで宣言した項目だけが外へ出る。

R-14（プロフィール文と埋め込みベクトルを返さない）は、注意ではなく**構造**で守る（§5.3）:

1. domain の `RecommendationItem` に `profile_text` / `embedding` のフィールドが存在しない。
   変換元に無いものは変換先に現れようがない。
2. `RecommendationItemResponse` は5項目を明示宣言し、`response_model` がそれ以外を除外する。
3. **ベクトルを表せる `list[float]` 型のフィールドがレスポンススキーマのどこにも無い。**
"""

from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.recommendation import Recommendation

# 好み入力の**粗い**上限（G6 の決定）。
#
# **これは R-9 の 200 文字とは目的の異なる、二重の上限である。**
#
# - ここ（10,000 文字）: DoS 対策。巨大な本文を正規化処理へ通す前に、境界で切り落とす。
# - domain（200 文字・`Preference.from_raw`）: 仕様上の受理範囲。**正規化した後**に数える。
#
# DTO 側に `max_length=200` を付けてはならない。正規化前に数えると
# 「200文字＋末尾改行」が誤って拒否され、R-10／R-11 に反するためである。
# 文字数判定の場所は `Preference.from_raw` の1箇所に集約する。
MAX_RAW_PREFERENCE_LENGTH: Final = 10_000


class RecommendRequest(BaseModel):
    """推薦要求の本文（`POST /api/recommendations`）。

    `preference` は**生の文字列**のまま domain へ渡す。正規化（NFKC・制御文字除去・
    空白除去）と長さ判定は `Preference.from_raw` の責務であり、ここでは行わない。
    """

    model_config = ConfigDict(extra="forbid")

    preference: Annotated[str, Field(max_length=MAX_RAW_PREFERENCE_LENGTH)]


class RecommendationItemResponse(BaseModel):
    """推薦項目1件。**ちょうど5項目**（R-5）。ここに項目を足さない。"""

    character_id: str
    display_name: str
    rank: int
    similarity: float
    character_kind: Literal["idol", "producer"]


class RecommendationResponse(BaseModel):
    """推薦一覧（200 応答）。`rank` 昇順に並んだ全キャラクター分の項目を持つ。"""

    items: list[RecommendationItemResponse]


class ErrorResponse(BaseModel):
    """全ての失敗が取る唯一の形（§5.4・トップレベル・フラット）。

    本文の生成は `adapters/api/error_handling.py` の1箇所に絞る。
    """

    code: str
    message: str


def to_recommendation_response(recommendation: Recommendation) -> RecommendationResponse:
    """domain の `Recommendation` を応答 DTO へ変換する。

    `similarity` は `float` をそのまま載せる。**丸めない・0〜100 に変換しない**（R-7）。
    """
    return RecommendationResponse(
        items=[
            RecommendationItemResponse(
                character_id=item.character_id.value,
                display_name=item.display_name,
                rank=item.rank.value,
                similarity=item.similarity.value,
                character_kind=item.character_kind.value,
            )
            for item in recommendation.items
        ]
    )
