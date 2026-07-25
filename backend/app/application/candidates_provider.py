"""組み立て済みの候補集合を供給する能力の抽象（design.md §7.2）。

候補集合の組み立て（台帳と埋め込みインデックスの読み込み＋全整合性検証）は
**起動時に1回**行われ、結果が保持される（R-18・R-19・R-26）。application はその
「いつ・どこから読むか」を知らず、**組み立て済みの集約を受け取る**ことだけを知る。

組み立てに失敗していた場合、具象は保持している `DomainError` を `get()` で送出する。
アプリ自体は起動しており、失敗はリクエストのたびに同じ形で返る（R-27 と同じ経路）。
ユースケースは `get()` を**推論より前**に呼ぶため、候補データ不備は推論前に判明する
（R-17 の「類似度の計算は1件も行われていない」が自明になる）。
"""

from typing import Protocol, runtime_checkable

from app.domain.candidates import RecommendationCandidates


@runtime_checkable
class CandidatesProvider(Protocol):
    """推薦の候補集合を返す。組み立てに失敗していれば `DomainError` を送出する。"""

    def get(self) -> RecommendationCandidates:
        """組み立て済みの候補集合を返す。

        Raises:
            DomainError: 起動時の組み立てが失敗していた場合（保持していたものを送出する）。
        """
        ...
