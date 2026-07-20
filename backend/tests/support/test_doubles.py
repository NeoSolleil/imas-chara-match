"""T12: テストダブル（`FakeEmbedder` / `FakeCandidatesProvider`）の自己テスト。

R-9・R-18 は「推論が何回行われたか」で検証する要件なので、**回数を数えられること**が
ダブルの中心的な機能になる。R-27（モデル障害）・R-28（タイムアウト）のために
例外と遅延も注入できる。
"""

import time

import pytest

from app.application.candidates_provider import CandidatesProvider
from app.application.embedder import Embedder
from app.domain.errors import DomainError, ErrorCode
from tests.support.candidates import DEFAULT_CHARACTER_COUNT, build_candidates
from tests.support.doubles import FakeCandidatesProvider, FakeEmbedder
from tests.support.vectors import embedding_with_similarity, query_embedding


def test_fake_embedder_はポートに準拠する() -> None:
    embedder: Embedder = FakeEmbedder()
    assert isinstance(embedder, Embedder)


def test_fake_embedder_既定で好み入力側の単位ベクトルを返す() -> None:
    assert FakeEmbedder().embed_preference("好み").values == query_embedding().values


def test_fake_embedder_任意の埋め込みを返せる() -> None:
    embedding = embedding_with_similarity(0.5)
    assert FakeEmbedder(embedding).embed_preference("好み") is embedding


def test_fake_embedder_推論回数を数える() -> None:
    embedder = FakeEmbedder()
    assert embedder.call_count == 0
    embedder.embed_preference("好み")
    embedder.embed_preference("好み")
    assert embedder.call_count == 2


def test_fake_embedder_渡された文字列を記録する() -> None:
    embedder = FakeEmbedder()
    embedder.embed_preference("元気な子")
    assert embedder.received_texts == ["元気な子"]


def test_fake_embedder_例外を注入できる() -> None:
    error = DomainError(ErrorCode.EMBEDDING_MODEL_UNAVAILABLE)
    embedder = FakeEmbedder(error=error)
    with pytest.raises(DomainError) as raised:
        embedder.embed_preference("好み")
    assert raised.value.code is ErrorCode.EMBEDDING_MODEL_UNAVAILABLE
    # 例外を投げた呼び出しも「推論を試みた1回」として数える。
    assert embedder.call_count == 1


def test_fake_embedder_遅延を注入できる() -> None:
    # 実時間を待つテストは短く保つ（KT6）。ここは遅延が効くことの確認だけを行う。
    embedder = FakeEmbedder(delay_seconds=0.05)
    started = time.monotonic()
    embedder.embed_preference("好み")
    assert time.monotonic() - started >= 0.05


def test_fake_candidates_provider_はポートに準拠する() -> None:
    provider: CandidatesProvider = FakeCandidatesProvider()
    assert isinstance(provider, CandidatesProvider)


def test_fake_candidates_provider_既定で14件の候補集合を返す() -> None:
    candidates = FakeCandidatesProvider().get()
    assert len(candidates.characters) == DEFAULT_CHARACTER_COUNT


def test_fake_candidates_provider_指定した候補集合を返す() -> None:
    candidates = build_candidates()
    assert FakeCandidatesProvider(candidates).get() is candidates


def test_fake_candidates_provider_保持中のエラーを毎回送出する() -> None:
    provider = FakeCandidatesProvider(error=DomainError(ErrorCode.EMBEDDING_INDEX_EMPTY))
    for _ in range(2):
        with pytest.raises(DomainError) as raised:
            provider.get()
        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_EMPTY
    assert provider.call_count == 2


def test_fake_candidates_provider_取得回数を数える() -> None:
    provider = FakeCandidatesProvider()
    assert provider.call_count == 0
    provider.get()
    assert provider.call_count == 1
