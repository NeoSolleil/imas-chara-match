"""候補集合の集約ルート（design.md §3.4・R-16〜R-24）。

**なぜ1つの集約にするか**: R-16〜R-24 は「キャラクター台帳」と「埋め込みインデックス」の
2つのデータにまたがる整合性である。両者を1つの一貫性境界に閉じ込め、
**組み立て時に全検証を通す**ことで、不正な候補集合というオブジェクトが存在しない状態を作る。

検証は `assemble` で design.md §3.4 の表の順に行う（**先に失敗するものほど上**）。
順序は仕様の一部であり、変えてはならない。検証4（ノルム0）は `Embedding` の不変条件が
構築時に担うため、ここでは再検証しない。

各検証は private メソッドへ分けてある。1メソッドに束ねると分岐が増え、
複雑度ゲート（xenon `--max-absolute B`）を超えるため。
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.character import Character
from app.domain.embedding import Embedding, Similarity, cosine_similarity
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError, ErrorCode
from app.domain.recommendation import Recommendation


@dataclass(frozen=True, slots=True)
class RecommendationCandidates:
    """推薦の対象となるキャラクター台帳と埋め込みインデックスの、整合の取れた1単位。"""

    characters: tuple[Character, ...]
    embedding_index: EmbeddingIndex

    @classmethod
    def assemble(
        cls,
        characters: Iterable[Character],
        embedding_index: EmbeddingIndex,
        expected_model_id: str,
        expected_dimension: int,
        expected_character_count: int,
    ) -> "RecommendationCandidates":
        catalog = tuple(characters)
        _verify_index_not_empty(embedding_index)
        _verify_model_id(embedding_index, expected_model_id)
        _verify_dimension(embedding_index, expected_dimension)
        _verify_character_id_sets(catalog, embedding_index)
        _verify_character_count(catalog, expected_character_count)
        return cls(characters=catalog, embedding_index=embedding_index)

    def recommend(self, preference_embedding: Embedding) -> Recommendation:
        """好み入力の埋め込みに対する推薦を返す。

        走査は `CharacterId` 昇順（`EmbeddingIndex` の不変条件）に固定されており、
        加算順序と整列キーが決定的であるため結果は再現する（R-25・R-26）。
        """
        _verify_query_dimension(preference_embedding, self.embedding_index.dimension)
        by_id = {item.id: item for item in self.characters}
        scored: list[tuple[Character, Similarity]] = [
            (by_id[identifier], cosine_similarity(preference_embedding, embedding))
            for identifier, embedding in self.embedding_index.entries
        ]
        return Recommendation.from_scored(scored)


def _verify_index_not_empty(embedding_index: EmbeddingIndex) -> None:
    """検証1（R-21）。"""
    # 到達不能: 空の索引は `EmbeddingIndex` の不変条件が構築時に排除している（同じ
    # `EMBEDDING_INDEX_EMPTY`）。design.md §3.4 の検証順序表との対応を保ち、
    # `EmbeddingIndex` 側の不変条件が変わっても検証が消えないための冗長である。
    if not embedding_index.entries:
        raise DomainError(ErrorCode.EMBEDDING_INDEX_EMPTY)


def _verify_model_id(embedding_index: EmbeddingIndex, expected_model_id: str) -> None:
    """検証2（R-16）。取り違え（K1: `ruri-v3-pt-30m`）もここで捕捉される。"""
    if embedding_index.model_id != expected_model_id:
        raise DomainError(
            ErrorCode.EMBEDDING_MODEL_ID_MISMATCH,
            identifiers=(expected_model_id, embedding_index.model_id),
        )


def _verify_dimension(embedding_index: EmbeddingIndex, expected_dimension: int) -> None:
    """検証3（R-17）。次元の一様性は `EmbeddingIndex` が保証済みなので宣言値を照合する。"""
    if embedding_index.dimension != expected_dimension:
        raise DomainError(
            ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
            expected_dimension=expected_dimension,
            actual_dimension=embedding_index.dimension,
        )


def _verify_character_id_sets(
    catalog: tuple[Character, ...], embedding_index: EmbeddingIndex
) -> None:
    """検証5（R-22）。差分の識別子だけをメッセージへ載せる（原文は載せない）。"""
    catalog_ids = frozenset(item.id for item in catalog)
    difference = catalog_ids.symmetric_difference(embedding_index.character_ids)
    if difference:
        raise DomainError(
            ErrorCode.CHARACTER_ID_SET_MISMATCH,
            identifiers=tuple(sorted(identifier.value for identifier in difference)),
        )


def _verify_character_count(catalog: tuple[Character, ...], expected_count: int) -> None:
    """検証6（R-23）。"""
    if len(catalog) != expected_count:
        raise DomainError(
            ErrorCode.CHARACTER_COUNT_MISMATCH,
            expected_count=expected_count,
            actual_count=len(catalog),
        )


def _verify_query_dimension(preference_embedding: Embedding, expected_dimension: int) -> None:
    """`recommend` の入口での次元照合（R-17）。"""
    if preference_embedding.dimension != expected_dimension:
        raise DomainError(
            ErrorCode.EMBEDDING_DIMENSION_MISMATCH,
            expected_dimension=expected_dimension,
            actual_dimension=preference_embedding.dimension,
        )
