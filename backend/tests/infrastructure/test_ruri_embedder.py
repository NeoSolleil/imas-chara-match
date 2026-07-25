"""`Embedder` 具象のテスト（T21・design.md §2・§7.1・§9.1・R-19／R-27）。

**実モデルを使わない**（C2）。`sentence_transformers` / `torch` は `sys.modules` へ
偽のモジュールを差し込んで表現する。これにより `embedding` extra が未導入の環境でも、
遅延 import・prefix・`normalize_embeddings`・構築回数のすべてを検証できる。

このモジュールが守る2つの事故:

- **K2（prefix 規約の誤り）**: モデルへ渡る文字列が `"検索クエリ: "` で始まること。
  v1/v2 の `"クエリ: "` を使うと、テストは通るのに精度だけが静かに落ちる。
- **R-27（内部情報の流出）**: ロード失敗の元例外は**サーバ側ログにのみ**現れ、
  `DomainError` のメッセージにはモデル名・パス・スタックが載らないこと。

**R-19 の観測点は `SentenceTransformer` の構築回数**である（論点 O4 の決定）。
"""

import logging
import sys

import pytest

from app.domain.errors import DomainError, ErrorCode
from app.infrastructure.config import QUERY_PREFIX
from app.infrastructure.ruri_embedder import RuriEmbedder
from tests.support.fake_sentence_transformers import (
    FakeTorchModule,
    SentenceTransformerRecorder,
    install_fake_sentence_transformers,
    uninstall_sentence_transformers,
)

_MODEL_ID = "cl-nagoya/ruri-v3-30m"

# ロード失敗の元例外に載せる、ログにだけ現れるべき内部情報。
_INTERNAL_DETAIL = "/home/someone/.cache/huggingface/hub/models--cl-nagoya--ruri-v3-30m"


def _install(
    monkeypatch: pytest.MonkeyPatch,
    recorder: SentenceTransformerRecorder | None = None,
) -> tuple[SentenceTransformerRecorder, FakeTorchModule]:
    return install_fake_sentence_transformers(monkeypatch, recorder)


def _uninstall(monkeypatch: pytest.MonkeyPatch) -> None:
    uninstall_sentence_transformers(monkeypatch)


class TestLazyImport:
    """extra 未導入でも**モジュールの import は成功する**（design.md §9.1）。"""

    def test_インポート時にsentence_transformersを読み込まない(self) -> None:
        assert "app.infrastructure.ruri_embedder" in sys.modules
        assert "sentence_transformers" not in sys.modules

    def test_構築時にもsentence_transformersを読み込まない(self) -> None:
        RuriEmbedder(_MODEL_ID)

        assert "sentence_transformers" not in sys.modules


class TestLoad:
    def test_モデルを1回だけ構築する(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """R-19: ロードは起動時の1回のみ。"""
        recorder, _ = _install(monkeypatch)
        embedder = RuriEmbedder(_MODEL_ID)

        embedder.load()

        assert recorder.construction_count == 1
        assert recorder.constructed_model_ids == [_MODEL_ID]

    def test_推論を繰り返してもモデルを再構築しない(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """R-19: リクエスト経路にロード処理が存在しない。"""
        recorder, _ = _install(monkeypatch)
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        for _ in range(3):
            embedder.embed_preference("元気な女の子")

        assert recorder.construction_count == 1

    def test_スレッド数を明示設定する(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """スレッド爆発を防ぐ（design.md §7.3）。"""
        _, torch = _install(monkeypatch)

        RuriEmbedder(_MODEL_ID, num_threads=2).load()

        assert torch.thread_counts == [2]


class TestLoadFailure:
    """R-27: 初期化に失敗しても内部情報を出さない。"""

    def test_extra未導入ならモデルが使用不能になる(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _uninstall(monkeypatch)

        with pytest.raises(DomainError) as raised:
            RuriEmbedder(_MODEL_ID).load()

        assert raised.value.code is ErrorCode.EMBEDDING_MODEL_UNAVAILABLE

    def test_構築時の例外がモデル使用不能になる(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(error=RuntimeError(_INTERNAL_DETAIL)))

        with pytest.raises(DomainError) as raised:
            RuriEmbedder(_MODEL_ID).load()

        assert raised.value.code is ErrorCode.EMBEDDING_MODEL_UNAVAILABLE

    def test_失敗メッセージにモデル名もパスも例外型も現れない(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(error=RuntimeError(_INTERNAL_DETAIL)))

        with pytest.raises(DomainError) as raised:
            RuriEmbedder(_MODEL_ID).load()

        message = raised.value.message
        assert _MODEL_ID not in message
        assert _INTERNAL_DETAIL not in message
        assert "RuntimeError" not in message
        assert "Traceback" not in message

    def test_元例外はサーバ側ログにのみ記録される(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(error=RuntimeError(_INTERNAL_DETAIL)))

        with caplog.at_level(logging.ERROR), pytest.raises(DomainError):
            RuriEmbedder(_MODEL_ID).load()

        assert "RuntimeError" in caplog.text
        assert _INTERNAL_DETAIL in caplog.text

    def test_ロード前の推論はモデル使用不能になる(self) -> None:
        with pytest.raises(DomainError) as raised:
            RuriEmbedder(_MODEL_ID).embed_preference("元気な女の子")

        assert raised.value.code is ErrorCode.EMBEDDING_MODEL_UNAVAILABLE

    def test_ロード失敗後の推論も同じ失敗になる(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(error=RuntimeError(_INTERNAL_DETAIL)))
        embedder = RuriEmbedder(_MODEL_ID)
        with pytest.raises(DomainError):
            embedder.load()

        with pytest.raises(DomainError) as raised:
            embedder.embed_preference("元気な女の子")

        assert raised.value.code is ErrorCode.EMBEDDING_MODEL_UNAVAILABLE


class TestEmbedPreference:
    def test_好み入力にv3のクエリprefixを前置する(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """K2 の回帰。v1/v2 の `"クエリ: "` ではない。"""
        recorder, _ = _install(monkeypatch)
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        embedder.embed_preference("元気な女の子")

        assert recorder.encoded_texts == ["検索クエリ: 元気な女の子"]
        assert recorder.encoded_texts[0].startswith(QUERY_PREFIX)
        assert not recorder.encoded_texts[0].startswith("クエリ: ")

    def test_正規化を明示して呼ぶ(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`encode()` は自動では正規化しない（design.md §2.1-3）。"""
        recorder, _ = _install(monkeypatch)
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        embedder.embed_preference("元気な女の子")

        assert recorder.normalize_flags == [True]

    def test_埋め込みを返す(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(vector=(0.6, 0.8)))
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        embedding = embedder.embed_preference("元気な女の子")

        assert embedding.values == (0.6, 0.8)

    def test_ノルム0のベクトルは埋め込みとして拒否される(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """R-24: domain の不変条件が構築時に捉える。"""
        _install(monkeypatch, SentenceTransformerRecorder(vector=(0.0, 0.0)))
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        with pytest.raises(DomainError) as raised:
            embedder.embed_preference("元気な女の子")

        assert raised.value.code is ErrorCode.EMBEDDING_ZERO_NORM

    def test_nanを含むベクトルは埋め込みとして拒否される(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """`normalize_embeddings=True` はノルムで割るため、モデルがゼロベクトルを
        返した瞬間に全要素が NaN になる。これを domain の不変条件が構築時に捉え、
        503 経路（`EMBEDDING_ZERO_NORM`）へ載せる。計算バグとしての 500 にしない。
        """
        nan = float("nan")
        _install(monkeypatch, SentenceTransformerRecorder(vector=(nan, nan)))
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        with pytest.raises(DomainError) as raised:
            embedder.embed_preference("元気な女の子")

        assert raised.value.code is ErrorCode.EMBEDDING_ZERO_NORM

    def test_無限大を含むベクトルは埋め込みとして拒否される(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _install(monkeypatch, SentenceTransformerRecorder(vector=(0.6, float("inf"))))
        embedder = RuriEmbedder(_MODEL_ID)
        embedder.load()

        with pytest.raises(DomainError) as raised:
            embedder.embed_preference("元気な女の子")

        assert raised.value.code is ErrorCode.EMBEDDING_ZERO_NORM
