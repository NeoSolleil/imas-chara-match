"""受け入れシナリオ（`@backend`）のテストシーム（T22 が作り、Phase 6 の先行拡張で完成）。

**T23〜T31 はこのモジュールを import して、`RecommendationContext` のフィールドを
Given で立てるだけでよい。** 構築手順（ファイル書き出し・`create_app`・lifespan・
偽モデルの差し込み）は全てここに閉じており、ステップ定義側へは散らさない。
共通ステップは `conftest.py`、Rule 固有のステップは各タスクのモジュールにある。

**構築は遅延させる**（後続タスクのための最重要の設計判断）。
シナリオの多くは共通 Given の直後に「…の類似度が 0.90 になる埋め込みが置かれている」等の
Rule 固有 Given を重ねる。Given の時点でアプリを起動してしまうと、後続の And で候補を
差し替えられない。そこで **Given は `RecommendationContext` に指定を記録するだけ**にし、
最初の When（推薦の要求）で初めて `start_client` が走る。

**実データ・実モデルを使わない**（C2）。候補は `tests/support/candidates` の架空の14件を
`tmp_path` の JSON に書き、埋め込みモデルは `tests/support/fake_sentence_transformers` の
偽モジュールを `sys.modules` へ差し込んで置き換える。偽モデルが返すのは
`vectors.query_values()`（好み入力側の単位ベクトル）なので、候補側の類似度は
`CharacterSpec.similarity` に指定した目標値どおりになる。

**実時間を待たない**（KT6）。タイムアウトは短い値を注入する。

**期待値は緩めない**。`Settings` に渡すモデル識別子・次元・件数は**常に既定のまま**であり、
不備版は「ファイル側を既定からずらす」ことだけで表現する。期待値を一緒に動かすと
検証そのものが空回りする。
"""

import json
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.adapters.api.recommendations import RECOMMENDATIONS_PATH
from app.infrastructure.config import Settings
from app.main import create_app
from tests.support.candidates import (
    DEFAULT_CHARACTER_COUNT,
    DEFAULT_MODEL_ID,
    PROFILE_TEXT_MARKER,
    CharacterSpec,
    build_catalog_payload,
    build_index_payload,
    default_specs,
    marked_profile_text,
)
from tests.support.fake_sentence_transformers import (
    SentenceTransformerRecorder,
    install_fake_sentence_transformers,
)
from tests.support.vectors import DEFAULT_DIMENSION, query_values

__all__ = [
    "BASELINE_REQUEST_PATTERN",
    "CATALOG_FILE_NAME",
    "DEFAULT_TIMEOUT_SECONDS",
    "INDEX_FILE_NAME",
    "PREFERENCE_REPEATED_REQUEST_PATTERN",
    "PREFERENCE_REQUEST_PATTERN",
    "PROFILE_TEXT_MARKER",
    "RecommendationContext",
    "character_id_for_label",
    "identifiers_of",
    "items_of",
    "new_context",
    "request_recommendation",
    "restart_client",
    "start_client",
]

# 注入するタイムアウト。既定の 5.0 秒（設定値）をテストで待つことはしない（KT6）。
DEFAULT_TIMEOUT_SECONDS: Final = 0.5

CATALOG_FILE_NAME: Final = "characters.json"
INDEX_FILE_NAME: Final = "embedding_index.json"

# 「キャラクターA」→ `char-a`。シナリオは架空の候補を全角の見出し語で指す一方、
# 識別子の昇順（R-3）に触れるシナリオだけが `char-a` を直接書く。両者を1箇所で橋渡しする。
_LABEL_PREFIX: Final = "キャラクター"
_LABEL_TO_LETTER: Final[Mapping[str, str]] = {"A": "a", "B": "b", "C": "c"}

# 共通ステップの文言。**`parsers.parse` ではなく正規表現を使う**。
# `parse` の `{}` は1文字以上を要求するため、`@R-8`「空文字の好み入力は拒否される」の
# 「好み入力「」で推薦を要求する」にマッチしない。
PREFERENCE_REQUEST_PATTERN: Final = r"好み入力「(?P<preference>.*)」で推薦を要求する"
PREFERENCE_REPEATED_REQUEST_PATTERN: Final = (
    r"好み入力「(?P<preference>.*)」で推薦を(?P<times>\d+)回連続で要求する"
)
BASELINE_REQUEST_PATTERN: Final = r"好み入力「(?P<preference>.*)」の推薦一覧を取得済みである"


def character_id_for_label(label: str) -> str:
    """「キャラクターA」を識別子 `char-a` へ写す（`char-a` はそのまま通す）。"""
    if not label.startswith(_LABEL_PREFIX):
        return label
    letter = _LABEL_TO_LETTER[label.removeprefix(_LABEL_PREFIX)]
    return f"char-{letter}"


@dataclass
class RecommendationContext:
    """1シナリオ分の可変の文脈。

    **フィールドは「Given が書き換える指定」と「When 以降が読む観測結果」だけを持つ**。
    後続タスクが新しい不備版を必要とする場合は、ここへフィールドを1つ足し、
    `_build_settings` の該当行だけを変える（ステップ定義側に構築手順を散らさない）。
    """

    tmp_path: Path
    monkeypatch: pytest.MonkeyPatch
    caplog: pytest.LogCaptureFixture
    # `logging` を経由しない出力（`print`・`sys.stdout`／`sys.stderr` への直接書き込み）の捕捉。
    # `caplog` はハンドラ経由のログしか捕まえないため、それだけでは R-15 の走査に穴が残る。
    capfd: pytest.CaptureFixture[str]
    exit_stack: ExitStack

    # 偽の `SentenceTransformer`。構築回数・渡された文字列・`normalize_embeddings` を観測できる。
    recorder: SentenceTransformerRecorder

    # --- 候補データの指定（Given が書き換える。既定は有効な14件） -------------------------
    #
    # 台帳とインデックスは同じ `CharacterSpec` の列から作り、下の各フィールドで
    # **片側だけをずらす**ことで不備版を表現する。

    # 台帳・インデックス双方の件数（13件にすると `CHARACTER_COUNT_MISMATCH`・R-23）。
    character_count: int = DEFAULT_CHARACTER_COUNT

    # 識別子 → 目標コサイン類似度。同じ値を2つの識別子に与えると**厳密な同値タイ**になる（R-3）。
    similarity_overrides: Mapping[str, float] = field(default_factory=dict[str, float])

    # 台帳からだけ落とす識別子（インデックスには残る → `CHARACTER_ID_SET_MISMATCH`・R-22）。
    catalog_missing_ids: tuple[str, ...] = ()

    # 埋め込みを1件も含まない（`EMBEDDING_INDEX_EMPTY`・R-21）。
    index_empty: bool = False

    # インデックスに記録されたモデル識別子（設定とずらすと `EMBEDDING_MODEL_ID_MISMATCH`・R-16）。
    index_model_id: str = DEFAULT_MODEL_ID

    # インデックスが宣言する次元と、1件だけ与える別次元。
    # 混在すると `EMBEDDING_DIMENSION_MISMATCH`（R-17）。
    index_dimension: int = DEFAULT_DIMENSION
    odd_dimension: int | None = None

    # ノルム0の埋め込みを与える識別子（`EMBEDDING_ZERO_NORM`・R-24）。
    zero_norm_ids: tuple[str, ...] = ()

    # プロフィール文が空の識別子（`CHARACTER_PROFILE_TEXT_EMPTY`・R-20）。
    empty_profile_text_ids: tuple[str, ...] = ()

    # プロフィール文に `PROFILE_TEXT_MARKER` を埋める識別子（R-14・R-15 の走査対象）。
    marked_profile_ids: tuple[str, ...] = ()

    # --- 埋め込みモデル（偽 `SentenceTransformer`）の指定 --------------------------------

    # ロード時に送出させる例外（`EMBEDDING_MODEL_UNAVAILABLE`・R-27）。
    model_load_error: Exception | None = None

    # 推論1回あたりの遅延（R-28）。`timeout_seconds` より長くするとタイムアウトする。
    inference_delay_seconds: float = 0.0

    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    # --- 観測 ---------------------------------------------------------------------------

    # 起動済みクライアント（同一プロセス内の連続要求は同じインスタンスを使う）。
    client: TestClient | None = None

    # 送った要求ごとの応答。連続要求のシナリオがあるため単数ではなく列で持つ。
    responses: list[Response] = field(default_factory=list[Response])

    # 各要求を終えた時点の**累計推論回数**。差分を取れば「その要求で何回推論したか」が出る（R-18）。
    inference_counts: list[int] = field(default_factory=list[int])

    # 「取得済みの推薦一覧」（R-11・R-26 が後続の応答と比較する基準）。
    baseline: Response | None = None

    # 読み出し済みの stdout/stderr。`readouterr()` は読むたびに空になるため、
    # 複数の Then が同じ出力を走査できるよう蓄積する。
    _drained_stdio: str = ""

    @property
    def response(self) -> Response:
        """直近の応答。"""
        return self.responses[-1]

    @property
    def items(self) -> list[dict[str, Any]]:
        """直近の応答の推薦項目（200 応答のときだけ意味を持つ）。"""
        return items_of(self.response)

    @property
    def baseline_items(self) -> list[dict[str, Any]] | None:
        """取得済みの推薦一覧の項目。まだ取得していなければ `None`。"""
        return None if self.baseline is None else items_of(self.baseline)

    @property
    def specs(self) -> tuple[CharacterSpec, ...]:
        """指定を反映した候補の仕様（台帳・インデックスに共通の素）。"""
        return default_specs(self.character_count, similarities=self.similarity_overrides)

    @property
    def catalog_specs(self) -> tuple[CharacterSpec, ...]:
        missing = frozenset(self.catalog_missing_ids)
        return tuple(spec for spec in self.specs if spec.identifier not in missing)

    @property
    def index_specs(self) -> tuple[CharacterSpec, ...]:
        return () if self.index_empty else self.specs

    @property
    def captured_log_text(self) -> str:
        """捕捉した全ログを1つの文字列にまとめる（R-15 の走査対象）。

        メッセージ本文だけでなく `extra=` で渡した構造化フィールドまで含める。
        構造化ログは値をレコード属性に載せるため、本文だけを見る走査は空振りする。
        """
        return "\n".join(
            f"{record.getMessage()} {record.__dict__!r}" for record in self.caplog.records
        )

    @property
    def captured_output_text(self) -> str:
        """捕捉した**すべての出力**（ログ ＋ stdout ＋ stderr）。R-15 の走査対象。

        `caplog` はハンドラ経由の `logging` しか捕捉しない。`print` や
        `sys.stdout`／`sys.stderr` への直接書き込みは素通りするため、
        ファイルディスクリプタ水準で捕捉する `capfd` を併用する。
        """
        captured = self.capfd.readouterr()
        self._drained_stdio += captured.out + captured.err
        return f"{self.captured_log_text}\n{self._drained_stdio}"

    def capture_baseline(self, response: Response) -> None:
        """「取得済みの推薦一覧」として記録する。"""
        self.baseline = response


def new_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
    exit_stack: ExitStack,
) -> RecommendationContext:
    """既定（有効な14件・障害無し）の文脈を作る。フィクスチャ本体は `conftest.py`。"""
    return RecommendationContext(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        caplog=caplog,
        capfd=capfd,
        exit_stack=exit_stack,
        # 偽モデルは好み入力側の単位ベクトルを返す。候補側の類似度が指定どおりになる。
        recorder=SentenceTransformerRecorder(vector=query_values()),
    )


def start_client(context: RecommendationContext) -> TestClient:
    """文脈の指定からアプリを起動する（**lifespan を実際に走らせる**）。

    2回目以降の呼び出しは同じクライアントを返す。プロセス再起動を表現したいシナリオ
    （R-26）は `restart_client` を使う。
    """
    if context.client is None:
        context.client = _enter_client(context)
    return context.client


def restart_client(context: RecommendationContext) -> TestClient:
    """同じフィクスチャから起動し直す（lifespan の再実行＝プロセス再起動の表現）。

    起動済みのクライアントは `ExitStack` が握ったまま残す。ここで閉じないのは、
    「再起動前の応答」を後で比較するシナリオ（R-26）が走っている最中に、
    まだ読んでいない応答の裏側を畳んでしまわないためである。どちらも
    フィクスチャの終了時にまとめて閉じられる。
    """
    context.client = _enter_client(context)
    return context.client


def request_recommendation(context: RecommendationContext, preference: str) -> Response:
    """推薦を1回要求し、応答と累計推論回数を文脈に記録する。"""
    response = start_client(context).post(RECOMMENDATIONS_PATH, json={"preference": preference})
    context.responses.append(response)
    context.inference_counts.append(len(context.recorder.encoded_texts))
    return response


def items_of(response: Response) -> list[dict[str, Any]]:
    """応答本文の推薦項目（200 応答のときだけ意味を持つ）。

    直近の応答なら `RecommendationContext.items` を使う。この関数は、連続要求や再起動を
    またいで**個々の応答**を比較するとき（R-25・R-26）のためにある。
    """
    body: dict[str, Any] = response.json()
    items: list[dict[str, Any]] = body["items"]
    return items


def identifiers_of(response: Response) -> list[str]:
    """応答から推薦項目の識別子を並び順のまま取り出す。

    **並びの比較はこの1本に寄せる**（R-2・R-3・R-25・R-26 が同じ取り出しを必要とする）。
    """
    return [item["character_id"] for item in items_of(response)]


def _enter_client(context: RecommendationContext) -> TestClient:
    settings = _build_settings(context)
    # ロード失敗（R-27）と推論遅延（R-28）は Given で決まる。起動の直前に反映する。
    context.recorder.error = context.model_load_error
    context.recorder.delay_seconds = context.inference_delay_seconds
    install_fake_sentence_transformers(context.monkeypatch, context.recorder)
    return context.exit_stack.enter_context(TestClient(create_app(settings)))


def _build_settings(context: RecommendationContext) -> Settings:
    """候補データを `tmp_path` へ書き出し、そこを指す設定を作る。

    期待値（モデル識別子・次元・件数）は**常に既定のまま**である。不備版は「ファイル側を
    既定からずらす」ことで表現し、期待値を緩めない（そうしないと検証自体が空回りする）。
    """
    catalog_path = context.tmp_path / CATALOG_FILE_NAME
    index_path = context.tmp_path / INDEX_FILE_NAME
    _write_json(catalog_path, _catalog_payload(context))
    _write_json(index_path, _index_payload(context))

    return Settings(
        embedding_model_id=DEFAULT_MODEL_ID,
        embedding_dimension=DEFAULT_DIMENSION,
        expected_character_count=DEFAULT_CHARACTER_COUNT,
        inference_timeout_seconds=context.timeout_seconds,
        inference_max_workers=1,
        character_catalog_path=catalog_path,
        embedding_index_path=index_path,
    )


def _catalog_payload(context: RecommendationContext) -> dict[str, object]:
    return build_catalog_payload(
        context.catalog_specs,
        empty_profile_text_for=context.empty_profile_text_ids,
        profile_text_overrides={
            identifier: marked_profile_text(identifier) for identifier in context.marked_profile_ids
        },
    )


def _index_payload(context: RecommendationContext) -> dict[str, object]:
    return build_index_payload(
        context.index_specs,
        model_id=context.index_model_id,
        dimension=context.index_dimension,
        zero_norm_for=context.zero_norm_ids,
        dimension_overrides=_dimension_overrides(context),
    )


def _dimension_overrides(context: RecommendationContext) -> dict[str, int]:
    """1件だけ別次元にする（R-17 の混在）。対象は先頭の1件で十分である。"""
    if context.odd_dimension is None or not context.index_specs:
        return {}
    return {context.index_specs[0].identifier: context.odd_dimension}


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
