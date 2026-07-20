"""好み入力を埋め込みへ変換する能力の抽象（design.md §7.1・C1）。

application が**ポート**を定義し、infrastructure が具象（`RuriEmbedder`）を実装する
（依存性逆転）。テストはこのポートをフェイクへ差し替える（C2）。

**メソッド名が役割を運ぶ。** `embed_preference` は「クエリ側の埋め込み」を意味する。
埋め込みモデルがクエリ側と文書側で異なる前置き文字列を要求するとしても、その知識は
infrastructure（`config.py` の定数と `ruri_embedder.py`）だけが持つ。
どちらの側かという情報をメソッド名が運ぶので、**その語も文字列も
application より内側には現れない**（D6）。
"""

from typing import Protocol, runtime_checkable

from app.domain.embedding import Embedding


@runtime_checkable
class Embedder(Protocol):
    """好み入力の文字列を埋め込みベクトルへ変換する。"""

    def embed_preference(self, text: str) -> Embedding:
        """正規化済みの好み入力を、クエリ側の埋め込みとして返す。"""
        ...
