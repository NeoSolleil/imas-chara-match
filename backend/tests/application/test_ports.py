"""T11: application のポート（`Embedder` / `CandidatesProvider`）。

ポートは application が定義し、具象は infrastructure が実装する（依存性逆転）。
ここで固定したいのは**形と語彙**である。

- `Embedder.embed_preference` — **メソッド名が役割（クエリ側）を表す**。
  どの prefix を付けるかは「クエリ側か文書側か」で決まり、その情報はメソッド名が運ぶ。
  したがって **`prefix` という語も文字列も application より内側には現れない**（C1・D6）。
- `CandidatesProvider.get` — 保持している `DomainError` があればここで送出する契約。
"""

import inspect
from pathlib import Path
from typing import Protocol, get_type_hints

from app.application.candidates_provider import CandidatesProvider
from app.application.embedder import Embedder
from app.domain.candidates import RecommendationCandidates
from app.domain.embedding import Embedding

_APP_ROOT = Path(inspect.getfile(Embedder)).resolve().parents[1]


class _ConformingEmbedder:
    def embed_preference(self, text: str) -> Embedding:
        raise NotImplementedError


class _ConformingCandidatesProvider:
    def get(self) -> RecommendationCandidates:
        raise NotImplementedError


class _UnrelatedObject:
    def encode(self, text: str) -> Embedding:
        raise NotImplementedError


def test_embedder_はプロトコルである() -> None:
    assert issubclass(Embedder, Protocol)


def test_candidates_provider_はプロトコルである() -> None:
    assert issubclass(CandidatesProvider, Protocol)


def test_embedder_役割を表すメソッド名を持つ() -> None:
    # `embed`／`encode` ではなく `embed_preference`（クエリ側）であること（C1）。
    assert isinstance(_ConformingEmbedder(), Embedder)


def test_embedder_メソッドを持たないオブジェクトは準拠しない() -> None:
    assert not isinstance(_UnrelatedObject(), Embedder)


def test_embedder_シグネチャ_テキストを受け埋め込みを返す() -> None:
    hints = get_type_hints(Embedder.embed_preference)
    assert hints == {"text": str, "return": Embedding}


def test_candidates_provider_引数なしで候補集合を返す() -> None:
    assert isinstance(_ConformingCandidatesProvider(), CandidatesProvider)
    hints = get_type_hints(CandidatesProvider.get)
    assert hints == {"return": RecommendationCandidates}
    signature = inspect.signature(CandidatesProvider.get)
    assert list(signature.parameters) == ["self"]


def test_candidates_provider_getを持たないオブジェクトは準拠しない() -> None:
    assert not isinstance(_UnrelatedObject(), CandidatesProvider)


def test_prefix_という語がdomainとapplicationのどこにも現れない() -> None:
    # C1・D6: prefix の知識は infrastructure（config.py・ruri_embedder.py）だけが持つ。
    offenders = [
        str(source.relative_to(_APP_ROOT))
        for layer in ("domain", "application")
        for source in sorted((_APP_ROOT / layer).rglob("*.py"))
        if "prefix" in source.read_text(encoding="utf-8").lower()
    ]
    assert offenders == []
