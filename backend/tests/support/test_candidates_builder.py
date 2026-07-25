"""T12: 候補集合ビルダーの自己テスト（C2・KT3）。

**実データ・実モデル無しでテストが完走する**ための道具。実キャラクター名を使わず、
架空の `char-a`／`char-b`／… で 14件の候補集合を構成する。不備版（件数13件・
識別子集合不一致・次元混在・ノルム0・空プロフィール文）も同じ道具で作れることを固定する。
"""

import re
from typing import Any, cast

import pytest

from app.domain.character import CharacterKind
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError, ErrorCode
from tests.support.candidates import (
    DEFAULT_CHARACTER_COUNT,
    DEFAULT_MODEL_ID,
    PROFILE_TEXT_MARKER,
    build_candidates,
    build_catalog_records,
    build_characters,
    build_embedding_index,
    build_index_payload,
    default_specs,
    descending_similarities,
    marked_profile_text,
    mixed_dimension_entries,
)
from tests.support.vectors import DEFAULT_DIMENSION, is_similarity_close, query_embedding

_IDENTIFIER_PATTERN = re.compile(r"^char-[a-z]$")


def test_既定は14件の候補集合になる() -> None:
    assert DEFAULT_CHARACTER_COUNT == 14
    candidates = build_candidates()
    assert len(candidates.characters) == 14
    assert len(candidates.embedding_index.entries) == 14


def test_識別子は架空のものであり実キャラクター名を使わない() -> None:
    specs = default_specs()
    identifiers = [spec.identifier for spec in specs]
    assert identifiers[:3] == ["char-a", "char-b", "char-c"]
    assert all(_IDENTIFIER_PATTERN.match(identifier) for identifier in identifiers)
    assert len(set(identifiers)) == len(identifiers)
    # 表示名も架空であることを、識別子から機械的に導かれる形であることで示す。
    assert all(spec.display_name == f"表示名-{spec.identifier}" for spec in specs)


def test_既定の候補集合にはアイドルとプロデューサーが含まれる() -> None:
    kinds = {spec.kind for spec in default_specs()}
    assert kinds == {CharacterKind.IDOL, CharacterKind.PRODUCER}


def test_指定した類似度どおりに推薦が返る() -> None:
    specs = default_specs(similarities={"char-a": 0.90, "char-b": 0.70, "char-c": 0.50})
    candidates = build_candidates(specs)

    recommendation = candidates.recommend(query_embedding())

    by_id = {item.character_id.value: item.similarity.value for item in recommendation.items}
    assert is_similarity_close(by_id["char-a"], 0.90)
    assert is_similarity_close(by_id["char-b"], 0.70)
    assert is_similarity_close(by_id["char-c"], 0.50)


def test_同値の類似度は厳密に一致する_同値タイの構成() -> None:
    specs = default_specs(similarities={"char-a": 0.75, "char-b": 0.75})
    recommendation = build_candidates(specs).recommend(query_embedding())

    by_id = {item.character_id.value: item.similarity.value for item in recommendation.items}
    assert by_id["char-a"] == by_id["char-b"]


def test_推薦は14件で識別子が重複しない() -> None:
    recommendation = build_candidates().recommend(query_embedding())
    identifiers = [item.character_id.value for item in recommendation.items]
    assert len(identifiers) == DEFAULT_CHARACTER_COUNT
    assert len(set(identifiers)) == DEFAULT_CHARACTER_COUNT


def test_不備版_件数が13件だと件数不一致になる() -> None:
    with pytest.raises(DomainError) as error:
        build_candidates(default_specs(13))
    assert error.value.code is ErrorCode.CHARACTER_COUNT_MISMATCH


def test_不備版_識別子集合が一致しないと失敗する() -> None:
    with pytest.raises(DomainError) as error:
        build_candidates(
            default_specs(), index_specs=default_specs(identifier_format="other-{letter}")
        )
    assert error.value.code is ErrorCode.CHARACTER_ID_SET_MISMATCH


def test_不備版_モデル識別子が設定と異なると失敗する() -> None:
    with pytest.raises(DomainError) as error:
        build_candidates(model_id="other-embedding-model")
    assert error.value.code is ErrorCode.EMBEDDING_MODEL_ID_MISMATCH


def test_不備版_次元が混在するとインデックス構築時に失敗する() -> None:
    entries = mixed_dimension_entries()
    with pytest.raises(DomainError) as error:
        EmbeddingIndex.from_entries(DEFAULT_MODEL_ID, DEFAULT_DIMENSION, entries)
    assert error.value.code is ErrorCode.EMBEDDING_DIMENSION_MISMATCH


def test_不備版_空のプロフィール文を持つ台帳レコードを作れる() -> None:
    records = build_catalog_records(empty_profile_text_for=("char-b",))
    by_id = {record["character_id"]: record for record in records}
    assert by_id["char-b"]["profile_text"] == ""
    assert by_id["char-a"]["profile_text"] != ""
    assert set(by_id["char-a"]) == {
        "character_id",
        "display_name",
        "character_kind",
        "profile_text",
    }


def test_台帳レコードの種別はAPIと同じ表記である() -> None:
    kinds = {record["character_kind"] for record in build_catalog_records()}
    assert kinds == {"idol", "producer"}


def test_部品ごとにも組み立てられる() -> None:
    specs = default_specs()
    characters = build_characters(specs)
    index = build_embedding_index(specs)
    assert len(characters) == DEFAULT_CHARACTER_COUNT
    assert index.model_id == DEFAULT_MODEL_ID
    assert index.dimension == DEFAULT_DIMENSION
    assert index.character_ids == frozenset(item.id for item in characters)


def test_埋め込みインデックスは識別子の昇順で保持される() -> None:
    index = build_embedding_index(tuple(reversed(default_specs())))
    identifiers = [identifier.value for identifier, _ in index.entries]
    assert identifiers == sorted(identifiers)


def test_目印つきプロフィール文は目印を含む() -> None:
    records = build_catalog_records(
        profile_text_overrides={"char-a": marked_profile_text("char-a")}
    )
    by_id = {record["character_id"]: record for record in records}
    assert PROFILE_TEXT_MARKER in by_id["char-a"]["profile_text"]
    assert PROFILE_TEXT_MARKER not in by_id["char-b"]["profile_text"]


def test_空化は目印の差し替えより後に効く() -> None:
    records = build_catalog_records(
        empty_profile_text_for=("char-a",),
        profile_text_overrides={"char-a": marked_profile_text("char-a")},
    )
    by_id = {record["character_id"]: record for record in records}
    assert by_id["char-a"]["profile_text"] == ""


def test_不備版_ノルム0のベクトルを含むインデックスを書ける() -> None:
    payload = build_index_payload(zero_norm_for=("char-b",))
    by_id = {record["character_id"]: record for record in _embeddings_of(payload)}
    assert not any(by_id["char-b"]["vector"])
    assert any(by_id["char-a"]["vector"])


def test_不備版_1件だけ次元の異なるインデックスを書ける() -> None:
    payload = build_index_payload(dimension=768, dimension_overrides={"char-a": 1024})
    by_id = {record["character_id"]: record for record in _embeddings_of(payload)}
    assert len(by_id["char-a"]["vector"]) == 1024
    assert len(by_id["char-b"]["vector"]) == 768


def test_不備版_埋め込みが1件も無いインデックスを書ける() -> None:
    assert _embeddings_of(build_index_payload(())) == []


def test_帯の類似度_すべて上限以下で相異なる() -> None:
    similarities = descending_similarities(0.05)
    assert len(similarities) == DEFAULT_CHARACTER_COUNT
    assert all(value <= 0.05 for value in similarities.values())
    assert len(set(similarities.values())) == DEFAULT_CHARACTER_COUNT


def test_帯の類似度_負の上限でもすべて負値になる() -> None:
    similarities = descending_similarities(-0.10)
    assert all(value <= -0.10 for value in similarities.values())


def test_帯の類似度_上書き表として候補の類似度に反映される() -> None:
    specs = default_specs(similarities=descending_similarities(0.05))
    assert all(spec.similarity <= 0.05 for spec in specs)


def _embeddings_of(payload: dict[str, object]) -> list[dict[str, Any]]:
    embeddings: list[dict[str, Any]] = cast(list[dict[str, Any]], payload["embeddings"])
    return embeddings
