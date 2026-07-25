"""候補集合のフィクスチャビルダー（T12・C2）。

**実データ・実モデルを使わない。** 識別子は架空の `char-a`／`char-b`／… で、
表示名・プロフィール文も識別子から機械的に導く。実在のキャラクター名は現れない
（非公開データをテストへ持ち込まないための構造的な担保）。

各キャラクターの埋め込みは `vectors.embedding_with_similarity` で作るため、
「char-a の類似度が 0.90」のような**シナリオの語彙をそのまま構成できる**。
同じ目標値を2つの識別子に与えれば、同値タイ（R-3）が厳密一致で作れる。

不備版の作り方:

- 件数13件 → `build_candidates(default_specs(13))` … `CHARACTER_COUNT_MISMATCH`
- 識別子集合不一致 → `build_candidates(default_specs(), index_specs=...)`
  … `CHARACTER_ID_SET_MISMATCH`
- モデル識別子不一致 → `build_candidates(model_id="other-...")`
  … `EMBEDDING_MODEL_ID_MISMATCH`
- 次元混在 → `EmbeddingIndex.from_entries(..., mixed_dimension_entries())`
  … `EMBEDDING_DIMENSION_MISMATCH`
- ノルム0 → `Embedding(vectors.zero_norm_values())` … `EMBEDDING_ZERO_NORM`
- 空プロフィール文 → `build_catalog_records(empty_profile_text_for=("char-b",))`
  … `CHARACTER_PROFILE_TEXT_EMPTY`（infrastructure のローダが検出する）
"""

import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.candidates import RecommendationCandidates
from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.embedding_index import EmbeddingIndex, IndexEntry
from app.infrastructure.config import DOCUMENT_PREFIX
from tests.support.vectors import (
    DEFAULT_DIMENSION,
    embedding_with_similarity,
    values_with_similarity,
    zero_norm_values,
)

DEFAULT_MODEL_ID: Final = "test-embedding-model"
DEFAULT_GENERATED_AT: Final = "2026-07-20T00:00:00Z"
DEFAULT_CHARACTER_COUNT: Final = 14
DEFAULT_IDENTIFIER_FORMAT: Final = "char-{letter}"

# 既定の類似度は 0.90 から 0.05 刻みで下げる（すべて相異なり、降順が一意に決まる）。
_TOP_SIMILARITY: Final = 0.90
_SIMILARITY_STEP: Final = 0.05

# 次元混在の不備版で1件だけに与える異なる次元。
_ODD_DIMENSION: Final = DEFAULT_DIMENSION // 2

# プロフィール文に埋める**一意の目印**（R-14・R-15）。
# 応答本文・失敗メッセージ・ログを走査して、この語句が現れないことを確かめるために使う。
# 実在しない語であることが要件である（偶然の一致で走査が空振りしないため）。
PROFILE_TEXT_MARKER: Final = "ムラサキイロノトビウオ"

# 「すべての類似度が 0.05 以下」（R-13）のような帯を作るときの既定の刻み幅。
# 14件が相異なる値に収まり、かつ上限の近傍に留まる大きさを選ぶ。
_BAND_STEP: Final = 0.005


@dataclass(frozen=True, slots=True)
class CharacterSpec:
    """1キャラクター分のフィクスチャ指定。"""

    identifier: str
    display_name: str
    kind: CharacterKind
    similarity: float
    profile_text: str


def default_specs(
    count: int = DEFAULT_CHARACTER_COUNT,
    *,
    similarities: Mapping[str, float] | None = None,
    identifier_format: str = DEFAULT_IDENTIFIER_FORMAT,
) -> tuple[CharacterSpec, ...]:
    """`count` 件の指定を作る。`similarities` で識別子ごとの類似度を上書きできる。"""
    if not 1 <= count <= len(string.ascii_lowercase):
        raise ValueError("count must fit the single-letter identifier scheme")
    overrides = similarities or {}
    return tuple(_spec_at(position, identifier_format, overrides) for position in range(count))


def descending_similarities(
    ceiling: float,
    *,
    count: int = DEFAULT_CHARACTER_COUNT,
    step: float = _BAND_STEP,
    identifier_format: str = DEFAULT_IDENTIFIER_FORMAT,
) -> dict[str, float]:
    """全キャラクターの類似度を `ceiling` 以下の相異なる値で埋める上書き表（R-13）。

    「すべての類似度が 0.05 以下」「すべて -0.10 以下」を、順位が一意に定まる形
    （＝相異なる値）で構成する。閾値による除外が無いことを14件返却で確かめるための土台。
    """
    return {
        identifier_format.format(letter=string.ascii_lowercase[position]): ceiling - step * position
        for position in range(count)
    }


def marked_profile_text(identifier: str) -> str:
    """`PROFILE_TEXT_MARKER` を含むプロフィール文（R-14・R-15 の走査対象）。"""
    return f"性格と印象的なエピソード-{identifier}-{PROFILE_TEXT_MARKER}"


def build_characters(specs: Sequence[CharacterSpec]) -> tuple[Character, ...]:
    """指定から domain の `Character` を作る（プロフィール文は持たない・D2）。"""
    return tuple(
        Character(
            id=CharacterId(spec.identifier),
            display_name=spec.display_name,
            kind=spec.kind,
        )
        for spec in specs
    )


def build_entries(
    specs: Sequence[CharacterSpec], *, dimension: int = DEFAULT_DIMENSION
) -> tuple[IndexEntry, ...]:
    """指定から埋め込みインデックスの要素を作る。"""
    return tuple(
        (
            CharacterId(spec.identifier),
            embedding_with_similarity(spec.similarity, dimension=dimension),
        )
        for spec in specs
    )


def build_embedding_index(
    specs: Sequence[CharacterSpec],
    *,
    model_id: str = DEFAULT_MODEL_ID,
    dimension: int = DEFAULT_DIMENSION,
) -> EmbeddingIndex:
    """指定から `EmbeddingIndex` を作る（識別子昇順は生成口が保証する）。"""
    return EmbeddingIndex.from_entries(
        model_id, dimension, build_entries(specs, dimension=dimension)
    )


def build_candidates(
    specs: Sequence[CharacterSpec] | None = None,
    *,
    index_specs: Sequence[CharacterSpec] | None = None,
    model_id: str = DEFAULT_MODEL_ID,
    dimension: int = DEFAULT_DIMENSION,
    expected_character_count: int = DEFAULT_CHARACTER_COUNT,
) -> RecommendationCandidates:
    """組み立て済みの候補集合を作る。

    `index_specs`・`model_id`・`dimension` を既定からずらすと、
    `assemble` の各検証が期待どおり失敗することを試せる（不備版）。
    照合される期待値は常に `DEFAULT_MODEL_ID` / `DEFAULT_DIMENSION` である。
    """
    catalog_specs = default_specs() if specs is None else specs
    embedding_specs = catalog_specs if index_specs is None else index_specs
    return RecommendationCandidates.assemble(
        characters=build_characters(catalog_specs),
        embedding_index=build_embedding_index(
            embedding_specs, model_id=model_id, dimension=dimension
        ),
        expected_model_id=DEFAULT_MODEL_ID,
        expected_dimension=DEFAULT_DIMENSION,
        expected_character_count=expected_character_count,
    )


def mixed_dimension_entries(
    specs: Sequence[CharacterSpec] | None = None, *, odd_position: int = 0
) -> tuple[IndexEntry, ...]:
    """1件だけ次元の異なる要素を含む列（R-17 の不備版）。"""
    entries = list(build_entries(default_specs() if specs is None else specs))
    identifier, _ = entries[odd_position]
    entries[odd_position] = (
        identifier,
        embedding_with_similarity(0.5, dimension=_ODD_DIMENSION),
    )
    return tuple(entries)


def build_catalog_records(
    specs: Sequence[CharacterSpec] | None = None,
    *,
    empty_profile_text_for: Sequence[str] = (),
    profile_text_overrides: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """キャラクター台帳ファイルのレコード列（design.md §6.1 の形）。

    `empty_profile_text_for` に識別子を渡すと、その行だけ `profile_text` が空になる
    （R-20 の不備版）。`profile_text_overrides` は任意の本文への差し替えで、
    一意の目印を埋める用途に使う（R-14・R-15）。**空化が後に効く**。
    """
    blanked = set(empty_profile_text_for)
    overrides = profile_text_overrides or {}
    return [
        {
            "character_id": spec.identifier,
            "display_name": spec.display_name,
            "character_kind": spec.kind.value,
            "profile_text": ""
            if spec.identifier in blanked
            else overrides.get(spec.identifier, spec.profile_text),
        }
        for spec in (default_specs() if specs is None else specs)
    ]


def build_catalog_payload(
    specs: Sequence[CharacterSpec] | None = None,
    *,
    empty_profile_text_for: Sequence[str] = (),
    profile_text_overrides: Mapping[str, str] | None = None,
    schema_version: int = 1,
) -> dict[str, object]:
    """キャラクター台帳ファイル1本分のペイロード（design.md §6.1）。"""
    return {
        "schema_version": schema_version,
        "characters": build_catalog_records(
            specs,
            empty_profile_text_for=empty_profile_text_for,
            profile_text_overrides=profile_text_overrides,
        ),
    }


def build_index_payload(
    specs: Sequence[CharacterSpec] | None = None,
    *,
    model_id: str = DEFAULT_MODEL_ID,
    dimension: int = DEFAULT_DIMENSION,
    normalized: bool = True,
    document_prefix: str = DOCUMENT_PREFIX,
    generated_at: str = DEFAULT_GENERATED_AT,
    schema_version: int = 1,
    zero_norm_for: Sequence[str] = (),
    dimension_overrides: Mapping[str, int] | None = None,
) -> dict[str, object]:
    """埋め込みインデックスファイル1本分のペイロード（design.md §6.2）。

    `normalized` / `document_prefix` / `generated_at` は**来歴情報**であり、
    実行時の失敗判定には使わない（G3）。既定値からずらしても読み込みは成功する。

    不備版の作り分け:

    - `zero_norm_for` … その識別子だけノルム0のベクトルにする（R-24）。
    - `dimension_overrides` … その識別子だけ別の次元にする（R-17 の混在）。
    - `specs=()` … 埋め込みが1件も無い（R-21）。
    """
    return {
        "schema_version": schema_version,
        "embedding_model_id": model_id,
        "dimension": dimension,
        "normalized": normalized,
        "document_prefix": document_prefix,
        "generated_at": generated_at,
        "embeddings": [
            {
                "character_id": spec.identifier,
                "vector": _index_vector(
                    spec,
                    dimension=dimension,
                    zero_norm_for=frozenset(zero_norm_for),
                    dimension_overrides=dimension_overrides or {},
                ),
            }
            for spec in (default_specs() if specs is None else specs)
        ],
    }


def _index_vector(
    spec: CharacterSpec,
    *,
    dimension: int,
    zero_norm_for: frozenset[str],
    dimension_overrides: Mapping[str, int],
) -> list[float]:
    if spec.identifier in zero_norm_for:
        return list(zero_norm_values(dimension))
    resolved = dimension_overrides.get(spec.identifier, dimension)
    return list(values_with_similarity(spec.similarity, dimension=resolved))


def _spec_at(
    position: int, identifier_format: str, overrides: Mapping[str, float]
) -> CharacterSpec:
    identifier = identifier_format.format(letter=string.ascii_lowercase[position])
    return CharacterSpec(
        identifier=identifier,
        display_name=f"表示名-{identifier}",
        kind=_kind_at(position),
        similarity=overrides.get(identifier, _TOP_SIMILARITY - _SIMILARITY_STEP * position),
        profile_text=f"性格と印象的なエピソード-{identifier}",
    )


def _kind_at(position: int) -> CharacterKind:
    """最後の1件だけをプロデューサーにする（アイドル13人＋プロデューサー1人）。"""
    return CharacterKind.PRODUCER if position == DEFAULT_CHARACTER_COUNT - 1 else CharacterKind.IDOL
