"""`sentence_transformers` / `torch` の偽モジュール（T21・論点 O4）。

**実モデルを使わずに埋め込みモデルの扱いを検証するための道具である**（C2）。
`RuriEmbedder` は `load()` の中でこれらを遅延 import するので、`sys.modules` へ
偽物を差し込めば、`embedding` extra が未導入の環境でも次を観測できる:

- **`SentenceTransformer` の構築回数**（`construction_count`）
  — **R-19「ロードは起動時の1回のみ」の観測点**（論点 O4 の決定 (a)）。
  ポートに `load()` を足してフェイクで数える案 (b) を採らないのは、
  ロードという infrastructure の関心事をポートへ漏らすためである。
- **モデルへ渡る文字列**（`encoded_texts`）— prefix 規約の回帰（K2）。
- **`normalize_embeddings` の値**（`normalize_flags`）— design.md §2.1-3。
- **ロード失敗**（`error=`）— R-27。
"""

import sys
import time
from collections.abc import Iterable, Sequence
from types import ModuleType

import pytest


class FakeSentenceTransformer:
    """`SentenceTransformer` のふるまいの最小の写し。渡された引数を記録する。"""

    def __init__(self, recorder: "SentenceTransformerRecorder", vector: Sequence[float]) -> None:
        self._recorder = recorder
        self._vector = tuple(vector)

    def encode(self, sentences: str, *, normalize_embeddings: bool = False) -> Iterable[float]:
        # 遅延より先に記録する。「推論を試みたか」が R-9 の観測点だからである。
        self._recorder.encoded_texts.append(sentences)
        self._recorder.normalize_flags.append(normalize_embeddings)
        if self._recorder.delay_seconds > 0.0:
            time.sleep(self._recorder.delay_seconds)
        return self._vector


class SentenceTransformerRecorder:
    """`SentenceTransformer(...)` の**構築回数**を数えるファクトリ（O4 の観測点）。

    `error` と `delay_seconds` は**構築後にも差し替えられる**公開属性である。
    受け入れシナリオの土台は文脈（`RecommendationContext`）の指定を Given で受け取り、
    最初の When で初めてアプリを起動するため、レコーダの生成時点では
    まだロード失敗（R-27）も推論遅延（R-28）も決まっていない。
    """

    def __init__(
        self, *, vector: Sequence[float] = (0.6, 0.8), error: Exception | None = None
    ) -> None:
        self._vector = vector
        self.error: Exception | None = error
        # 推論1回あたりの遅延（R-28）。実時間は短く保つ（KT6）。
        self.delay_seconds: float = 0.0
        self.constructed_model_ids: list[str] = []
        self.encoded_texts: list[str] = []
        self.normalize_flags: list[bool] = []

    @property
    def construction_count(self) -> int:
        return len(self.constructed_model_ids)

    @property
    def vector(self) -> tuple[float, ...]:
        """モデルが返す好み入力側の埋め込み。

        漏洩走査（R-15）が**アプリへ実際に渡ったベクトル**から走査語を採るために公開する。
        仕様側の定数を写経して探すのではないため、差し替えられても走査が空回りしない。
        """
        return tuple(self._vector)

    def __call__(self, model_id: str) -> FakeSentenceTransformer:
        self.constructed_model_ids.append(model_id)
        if self.error is not None:
            raise self.error
        return FakeSentenceTransformer(self, self._vector)


class FakeSentenceTransformersModule(ModuleType):
    def __init__(self, factory: SentenceTransformerRecorder) -> None:
        super().__init__("sentence_transformers")
        self.SentenceTransformer = factory


class FakeTorchModule(ModuleType):
    def __init__(self) -> None:
        super().__init__("torch")
        self.thread_counts: list[int] = []

    def set_num_threads(self, count: int) -> None:
        self.thread_counts.append(count)


def install_fake_sentence_transformers(
    monkeypatch: pytest.MonkeyPatch,
    recorder: SentenceTransformerRecorder | None = None,
) -> tuple[SentenceTransformerRecorder, FakeTorchModule]:
    """偽の `sentence_transformers` / `torch` を `sys.modules` へ差し込む。"""
    factory = recorder or SentenceTransformerRecorder()
    torch = FakeTorchModule()
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", FakeSentenceTransformersModule(factory)
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    return factory, torch


def uninstall_sentence_transformers(monkeypatch: pytest.MonkeyPatch) -> None:
    """`embedding` extra が未導入の環境を表現する（R-27 と同じ経路）。"""
    monkeypatch.delitem(sys.modules, "sentence_transformers", raising=False)
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    monkeypatch.setattr(sys, "path", [])
