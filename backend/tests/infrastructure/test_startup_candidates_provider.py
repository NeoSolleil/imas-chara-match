"""起動時の候補組み立てを保持するプロバイダのテスト（T20・design.md §7.2・R-18／R-19／R-26）。

観測したいのは**回数**である。「組み立ては起動時の1回だけ」（R-18）は、
リクエストのたびにローダが呼ばれないこと＝**ローダの呼び出し回数が1**であることで確かめる。

もう一つの要点は「**失敗してもアプリは起動する**」である。組み立てに失敗しても構築は例外を
送出せず、保持した `DomainError` を `get()` のたびに送出する。R-27 のシナリオが期待するのは
「起動失敗」ではなく「推薦要求が失敗を返す」であり、この構造がその期待に対応する。
"""

import json
import logging
from pathlib import Path

import pytest

from app.domain.character import Character
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError, ErrorCode
from app.infrastructure.config import Settings
from app.infrastructure.startup_candidates_provider import StartupCandidatesProvider
from tests.support.candidates import (
    DEFAULT_CHARACTER_COUNT,
    DEFAULT_MODEL_ID,
    build_catalog_payload,
    build_characters,
    build_embedding_index,
    build_index_payload,
    default_specs,
)
from tests.support.exception_chain import traceback_locals_text
from tests.support.vectors import DEFAULT_DIMENSION, zero_norm_values


def _settings() -> Settings:
    """フィクスチャの候補集合と噛み合う期待値を持つ設定。"""
    return Settings(
        embedding_model_id=DEFAULT_MODEL_ID,
        embedding_dimension=DEFAULT_DIMENSION,
        expected_character_count=DEFAULT_CHARACTER_COUNT,
    )


class CountingCatalogLoader:
    """呼び出し回数を数える台帳ローダ。`error` を渡すと読み込み失敗を表す。"""

    def __init__(self, *, error: DomainError | None = None) -> None:
        self._error = error
        self.call_count = 0
        self.received_paths: list[Path] = []

    def __call__(self, path: Path) -> tuple[Character, ...]:
        self.call_count += 1
        self.received_paths.append(path)
        if self._error is not None:
            raise self._error
        return build_characters(default_specs())


class CountingIndexLoader:
    """呼び出し回数を数える埋め込みインデックスローダ。"""

    def __init__(self, *, error: DomainError | None = None, model_id: str = DEFAULT_MODEL_ID):
        self._error = error
        self._model_id = model_id
        self.call_count = 0
        self.received_paths: list[Path] = []

    def __call__(self, path: Path) -> EmbeddingIndex:
        self.call_count += 1
        self.received_paths.append(path)
        if self._error is not None:
            raise self._error
        return build_embedding_index(default_specs(), model_id=self._model_id)


def _traceback_depth(error: BaseException) -> int:
    depth = 0
    frame = error.__traceback__
    while frame is not None:
        depth += 1
        frame = frame.tb_next
    return depth


def _held_error_at_rest(provider: StartupCandidatesProvider) -> DomainError:
    """`get()` を一度も呼ばずに、保持されている失敗そのものを取り出す。

    公開 API（`get()`）は送出時に `__traceback__` を落とすため、それ越しでは
    「**アイドル状態で**何が到達可能か」を観測できない（測ろうとした瞬間に窓が閉じる）。
    ここで見たいのは保持されている状態そのものなので、保持先を直接読む。
    """
    error = vars(provider)["_error"]
    assert isinstance(error, DomainError)
    return error


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _provider(
    catalog: CountingCatalogLoader | None = None,
    index: CountingIndexLoader | None = None,
    *,
    settings: Settings | None = None,
) -> StartupCandidatesProvider:
    return StartupCandidatesProvider.assemble(
        settings or _settings(),
        load_characters=catalog or CountingCatalogLoader(),
        load_embedding_index=index or CountingIndexLoader(),
    )


class TestSuccessfulAssembly:
    def test_組み立て済みの候補集合を返す(self) -> None:
        candidates = _provider().get()

        assert len(candidates.characters) == DEFAULT_CHARACTER_COUNT

    def test_毎回同一インスタンスを返す_再組み立てしない(self) -> None:
        provider = _provider()

        assert provider.get() is provider.get()

    def test_組み立ては1回だけ_ローダの呼び出し回数で観測する(self) -> None:
        """R-18: リクエスト経路にキャラクター側の埋め込みの再計算が存在しない。"""
        catalog = CountingCatalogLoader()
        index = CountingIndexLoader()
        provider = _provider(catalog, index)

        for _ in range(5):
            provider.get()

        assert catalog.call_count == 1
        assert index.call_count == 1

    def test_設定のパスをローダへ渡す(self) -> None:
        catalog = CountingCatalogLoader()
        index = CountingIndexLoader()
        settings = _settings()

        _provider(catalog, index, settings=settings)

        assert catalog.received_paths == [settings.character_catalog_path]
        assert index.received_paths == [settings.embedding_index_path]


class TestHeldFailure:
    """組み立ての失敗は保持され、リクエストのたびに同じ形で返る（アプリは起動する）。"""

    def test_台帳が読めなくても構築は例外を送出しない(self) -> None:
        catalog = CountingCatalogLoader(error=DomainError(ErrorCode.CHARACTER_CATALOG_UNAVAILABLE))

        provider = _provider(catalog)

        assert isinstance(provider, StartupCandidatesProvider)

    def test_台帳が読めないとgetが失敗を送出する(self) -> None:
        catalog = CountingCatalogLoader(error=DomainError(ErrorCode.CHARACTER_CATALOG_UNAVAILABLE))
        provider = _provider(catalog)

        with pytest.raises(DomainError) as raised:
            provider.get()

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_埋め込みインデックスが読めないとgetが失敗を送出する(self) -> None:
        index = CountingIndexLoader(error=DomainError(ErrorCode.EMBEDDING_INDEX_UNAVAILABLE))
        provider = _provider(index=index)

        with pytest.raises(DomainError) as raised:
            provider.get()

        assert raised.value.code is ErrorCode.EMBEDDING_INDEX_UNAVAILABLE

    def test_プロフィール文が空だとgetが失敗を送出する(self) -> None:
        """R-20 の失敗も、他の組み立て失敗と同じ経路で運ばれる。"""
        catalog = CountingCatalogLoader(
            error=DomainError(ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY, identifiers=("char-b",))
        )
        provider = _provider(catalog)

        with pytest.raises(DomainError) as raised:
            provider.get()

        assert raised.value.code is ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY
        assert "char-b" in raised.value.message

    def test_鮮度検証の失敗を保持する(self) -> None:
        """R-16: 保存済み埋め込みのモデル識別子が設定と異なる。"""
        provider = _provider(index=CountingIndexLoader(model_id="cl-nagoya/ruri-v3-pt-30m"))

        with pytest.raises(DomainError) as raised:
            provider.get()

        assert raised.value.code is ErrorCode.EMBEDDING_MODEL_ID_MISMATCH

    def test_毎回同一の失敗を送出する(self) -> None:
        provider = _provider(index=CountingIndexLoader(model_id="other-model"))

        errors: list[DomainError] = []
        for _ in range(3):
            with pytest.raises(DomainError) as raised:
                provider.get()
            errors.append(raised.value)

        assert errors[0] is errors[1] is errors[2]

    def test_繰り返し送出してもトレースバックが伸びない(self) -> None:
        """縮退運転（503）は**定常状態**であり、送出のたびにフレームが積まれてはならない。

        保持した例外インスタンスを再送出すると、Python は伝播のたびに
        `__traceback__` へフレームを継ぎ足す。各フレームはそのリクエストのローカル変数を
        参照し続けるため、単調増加はそのままメモリリークになる。
        """
        catalog = CountingCatalogLoader(
            error=DomainError(ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY, identifiers=("char-b",))
        )
        provider = _provider(catalog)

        depths: list[int] = []
        messages: list[str] = []
        codes: list[ErrorCode] = []
        for _ in range(20):
            with pytest.raises(DomainError) as raised:
                provider.get()
            depths.append(_traceback_depth(raised.value))
            messages.append(raised.value.message)
            codes.append(raised.value.code)

        assert len(set(depths)) == 1, f"traceback depth grew: {depths}"
        # 繰り返しても失敗の中身（識別子付きメッセージ・コード）は変わらない。
        assert set(messages) == {"profile_text is empty for character(s): char-b"}
        assert set(codes) == {ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY}

    def test_失敗しても再試行しない_ローダの呼び出し回数は1(self) -> None:
        catalog = CountingCatalogLoader(error=DomainError(ErrorCode.CHARACTER_CATALOG_UNAVAILABLE))
        provider = _provider(catalog)

        for _ in range(3):
            with pytest.raises(DomainError):
                provider.get()

        assert catalog.call_count == 1

    def test_失敗をエラーコードだけで記録する(self, caplog: pytest.LogCaptureFixture) -> None:
        """R-15: ログに残すのは識別子・件数・次元・`ErrorCode` に限る。"""
        with caplog.at_level(logging.DEBUG):
            _provider(index=CountingIndexLoader(model_id="other-model"))

        codes = [getattr(record, "error_code", None) for record in caplog.records]
        assert ErrorCode.EMBEDDING_MODEL_ID_MISMATCH.value in codes


class TestHeldFailureAtRest:
    """保持した失敗は、**保持する時点で**原文への到達経路を失っていなければならない。

    `get()` 側の `with_traceback(None)` は送出時にしか効かない。つまり
    「起動 → `get()` に到達する最初のリクエスト」までは、保持された `DomainError` の
    `__traceback__` がローダのフレームを掴んだままになる。そのフレームのローカル変数には
    台帳の全 `profile_text`・全ベクトルが載っている。`/health` は `get()` を呼ばないため、
    liveness probe だけが届くアイドル状態ではこの窓が事実上閉じない。

    ここでは**実のローダ**を使う。掴んでいるのはローダのフレームであり、
    フェイクに差し替えるとその経路自体が再現できないからである
    （R-15・design.md §3.7「原文の寿命を切る」）。
    """

    def test_台帳の失敗を保持した時点でプロフィール文へ到達できない(self, tmp_path: Path) -> None:
        marker = "この目印はプロフィール文にしか現れない"
        payload = build_catalog_payload(empty_profile_text_for=("char-b",))
        records = payload["characters"]
        assert isinstance(records, list)
        records[0]["profile_text"] = marker
        settings = _settings().model_copy(
            update={"character_catalog_path": _write_json(tmp_path / "characters.json", payload)}
        )

        provider = StartupCandidatesProvider.assemble(
            settings, load_embedding_index=CountingIndexLoader()
        )

        error = _held_error_at_rest(provider)
        assert error.code is ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY
        assert marker not in traceback_locals_text(error)

    def test_インデックスの失敗を保持した時点で埋め込みベクトルへ到達できない(
        self, tmp_path: Path
    ) -> None:
        marker = "-0.987654321012345"
        payload = build_index_payload()
        embeddings = payload["embeddings"]
        assert isinstance(embeddings, list)
        # 先頭をノルム0にして `EMBEDDING_ZERO_NORM` で止める（R-24）。目印は後続の要素に置く。
        embeddings[0]["vector"] = list(zero_norm_values())
        embeddings[1]["vector"][0] = float(marker)
        settings = _settings().model_copy(
            update={"embedding_index_path": _write_json(tmp_path / "index.json", payload)}
        )

        provider = StartupCandidatesProvider.assemble(
            settings, load_characters=CountingCatalogLoader()
        )

        error = _held_error_at_rest(provider)
        assert error.code is ErrorCode.EMBEDDING_ZERO_NORM
        assert marker not in traceback_locals_text(error)
