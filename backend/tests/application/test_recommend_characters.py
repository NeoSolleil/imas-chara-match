"""T13: `RecommendCharactersUseCase`（design.md §7.4）。

このユースケースの本質は**処理順序**である。順序そのものが要件の保証になっている:

1. `Preference.from_raw` — 失敗なら**推論前**に拒否する（R-9）
2. `candidates_provider.get()` — 候補データ不備も**推論前**に判明する（R-17）
3. `embedder.embed_preference` — 推論は**ここ1回だけ**（R-18）
4. `candidates.recommend` — 整列済みの推薦（R-1〜R-7）

したがってテストは「何が返るか」だけでなく **`FakeEmbedder` の呼び出し回数**で
順序を観測する。
"""

import pytest

from app.application.recommend_characters import (
    RecommendCharactersInput,
    RecommendCharactersUseCase,
)
from app.domain.errors import DomainError, ErrorCode
from tests.support.candidates import DEFAULT_CHARACTER_COUNT, build_candidates, default_specs
from tests.support.doubles import FakeCandidatesProvider, FakeEmbedder
from tests.support.vectors import is_similarity_close, query_embedding


def build_usecase(
    embedder: FakeEmbedder | None = None,
    provider: FakeCandidatesProvider | None = None,
) -> tuple[RecommendCharactersUseCase, FakeEmbedder, FakeCandidatesProvider]:
    used_embedder = FakeEmbedder(query_embedding()) if embedder is None else embedder
    used_provider = FakeCandidatesProvider() if provider is None else provider
    usecase = RecommendCharactersUseCase(embedder=used_embedder, candidates_provider=used_provider)
    return usecase, used_embedder, used_provider


def test_正常系_14件の推薦が返る() -> None:
    usecase, _, _ = build_usecase()

    recommendation = usecase.execute(RecommendCharactersInput(raw_preference="元気な子が好き"))

    assert len(recommendation.items) == DEFAULT_CHARACTER_COUNT
    assert [item.rank.value for item in recommendation.items] == list(
        range(1, DEFAULT_CHARACTER_COUNT + 1)
    )


def test_正常系_推論はちょうど1回だけ行われる() -> None:
    usecase, embedder, _ = build_usecase()

    usecase.execute(RecommendCharactersInput(raw_preference="元気な子が好き"))

    assert embedder.call_count == 1


def test_正常系_指定した類似度がそのまま返る() -> None:
    provider = FakeCandidatesProvider(
        build_candidates(default_specs(similarities={"char-a": 0.4213}))
    )
    usecase, _, _ = build_usecase(provider=provider)

    recommendation = usecase.execute(RecommendCharactersInput(raw_preference="好み"))

    by_id = {item.character_id.value: item.similarity.value for item in recommendation.items}
    assert is_similarity_close(by_id["char-a"], 0.4213)


def test_201文字の好み入力は推論の前に拒否される() -> None:
    usecase, embedder, _ = build_usecase()

    with pytest.raises(DomainError) as error:
        usecase.execute(RecommendCharactersInput(raw_preference="あ" * 201))

    assert error.value.code is ErrorCode.PREFERENCE_TOO_LONG
    assert embedder.call_count == 0


def test_空の好み入力は推論の前に拒否される() -> None:
    usecase, embedder, provider = build_usecase()

    with pytest.raises(DomainError) as error:
        usecase.execute(RecommendCharactersInput(raw_preference="　\n\t "))

    assert error.value.code is ErrorCode.PREFERENCE_EMPTY
    assert embedder.call_count == 0
    # 好み入力の検証は候補集合の取得よりも先に行う。
    assert provider.call_count == 0


def test_候補データ不備は推論の前に判明する() -> None:
    provider = FakeCandidatesProvider(error=DomainError(ErrorCode.EMBEDDING_INDEX_EMPTY))
    usecase, embedder, _ = build_usecase(provider=provider)

    with pytest.raises(DomainError) as error:
        usecase.execute(RecommendCharactersInput(raw_preference="元気な子が好き"))

    assert error.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY
    assert embedder.call_count == 0


def test_埋め込み器に渡るのは正規化後の好み入力だけである() -> None:
    usecase, embedder, _ = build_usecase()

    # 前後の空白・改行、ゼロ幅文字、制御文字を含む生の入力。
    usecase.execute(RecommendCharactersInput(raw_preference="  ​元気な子\n "))

    assert embedder.received_texts == ["元気な子"]


def test_候補集合の取得は1回だけ行われる() -> None:
    usecase, _, provider = build_usecase()

    usecase.execute(RecommendCharactersInput(raw_preference="元気な子が好き"))

    assert provider.call_count == 1


def test_入力はpydanticではなく素のdataclassである() -> None:
    import dataclasses

    assert dataclasses.is_dataclass(RecommendCharactersInput)
    assert [field.name for field in dataclasses.fields(RecommendCharactersInput)] == [
        "raw_preference"
    ]
