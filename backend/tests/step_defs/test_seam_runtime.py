"""受け入れシナリオの土台（実行時側）の単体テスト。

候補データ以外の継ぎ目 — 埋め込みモデルの障害注入・タイムアウトの短縮注入・
ログ捕捉・推論回数の記録・再起動・共通ステップの文言 — をここで固定する。

とくに `restart_client()` は T22 で用意されたまま**一度も実行されていなかった**。
R-26（プロセス再起動をまたいだ再現性）を T30 が束ねる前に、ここで動作を確かめる。
"""

import logging
import re

from app.domain.errors import ErrorCode
from tests.step_defs.conftest import assert_error_body
from tests.step_defs.seam import (
    PREFERENCE_REPEATED_REQUEST_PATTERN,
    PREFERENCE_REQUEST_PATTERN,
    RecommendationContext,
    identifiers_of,
    items_of,
    request_recommendation,
    restart_client,
    start_client,
)

_PREFERENCE = "努力家で不器用だけど芯が強い子"


class Test埋め込みモデルの障害注入:
    def test_ロード失敗_503で返る(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.model_load_error = RuntimeError("model files are missing")

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.EMBEDDING_MODEL_UNAVAILABLE)

    def test_ロード失敗_内部情報が漏れない(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.model_load_error = RuntimeError("/opt/models/secret-path")

        request_recommendation(recommendation_context, _PREFERENCE)

        assert "/opt/models/secret-path" not in recommendation_context.response.text


class Testタイムアウトの短縮注入:
    def test_推論遅延がタイムアウトを超えると504(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.timeout_seconds = 0.05
        recommendation_context.inference_delay_seconds = 0.3

        request_recommendation(recommendation_context, _PREFERENCE)

        assert_error_body(recommendation_context, ErrorCode.EMBEDDER_TIMEOUT, status=504)

    def test_遅延がタイムアウト未満なら200(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.timeout_seconds = 5.0
        recommendation_context.inference_delay_seconds = 0.01

        request_recommendation(recommendation_context, _PREFERENCE)

        assert recommendation_context.response.status_code == 200


class Testログの捕捉:
    def test_デバッグレベルでログ本文を読める(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.caplog.set_level(logging.DEBUG)

        request_recommendation(recommendation_context, _PREFERENCE)

        # 起動時の来歴ログ（`embedding index loaded`）は必ず出る。捕捉できている証拠。
        assert "embedding index loaded" in recommendation_context.captured_log_text

    def test_捕捉した本文に構造化フィールドの値が含まれる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        recommendation_context.caplog.set_level(logging.DEBUG)

        request_recommendation(recommendation_context, _PREFERENCE)

        # `extra=` で渡した値まで走査対象に入っていること（R-15 の走査が空振りしない）。
        assert "test-embedding-model" in recommendation_context.captured_log_text


class Test推論回数の記録:
    def test_要求ごとに累計推論回数が記録される(
        self, recommendation_context: RecommendationContext
    ) -> None:
        request_recommendation(recommendation_context, _PREFERENCE)
        request_recommendation(recommendation_context, "元気で明るい子")

        assert recommendation_context.inference_counts == [1, 2]

    def test_拒否された要求では推論が行われない(
        self, recommendation_context: RecommendationContext
    ) -> None:
        request_recommendation(recommendation_context, "")

        assert recommendation_context.inference_counts == [0]

    def test_モデルの構築回数は起動1回につき1回(
        self, recommendation_context: RecommendationContext
    ) -> None:
        request_recommendation(recommendation_context, _PREFERENCE)
        request_recommendation(recommendation_context, _PREFERENCE)
        request_recommendation(recommendation_context, _PREFERENCE)

        assert recommendation_context.recorder.construction_count == 1


class Test再起動:
    def test_restart_clientで別のクライアントになる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        before = start_client(recommendation_context)

        after = restart_client(recommendation_context)

        assert after is not before

    def test_restart_clientでlifespanが再実行される(
        self, recommendation_context: RecommendationContext
    ) -> None:
        request_recommendation(recommendation_context, _PREFERENCE)

        restart_client(recommendation_context)

        # lifespan が再び走れば `RuriEmbedder.load()` が再度モデルを構築する。
        assert recommendation_context.recorder.construction_count == 2

    def test_再起動をまたいで同一結果になる(
        self, recommendation_context: RecommendationContext
    ) -> None:
        before = request_recommendation(recommendation_context, _PREFERENCE)

        restart_client(recommendation_context)
        after = request_recommendation(recommendation_context, _PREFERENCE)

        assert identifiers_of(after) == identifiers_of(before)
        assert [item["similarity"] for item in items_of(after)] == [
            item["similarity"] for item in items_of(before)
        ]


class Test取得済みの推薦一覧:
    def test_baselineが記録される(self, recommendation_context: RecommendationContext) -> None:
        recommendation_context.capture_baseline(
            request_recommendation(recommendation_context, _PREFERENCE)
        )

        assert recommendation_context.baseline_items is not None
        assert len(recommendation_context.baseline_items) == 14


class Test共通ステップの文言:
    def test_好み入力パターン_空文字にマッチする(self) -> None:
        matched = re.fullmatch(PREFERENCE_REQUEST_PATTERN, "好み入力「」で推薦を要求する")

        assert matched is not None
        assert matched.group("preference") == ""

    def test_好み入力パターン_通常の文にマッチする(self) -> None:
        matched = re.fullmatch(
            PREFERENCE_REQUEST_PATTERN, f"好み入力「{_PREFERENCE}」で推薦を要求する"
        )

        assert matched is not None
        assert matched.group("preference") == _PREFERENCE

    def test_好み入力パターン_連続要求の文にはマッチしない(self) -> None:
        assert (
            re.fullmatch(PREFERENCE_REQUEST_PATTERN, "好み入力「優」で推薦を5回連続で要求する")
            is None
        )

    def test_連続要求パターン_回数を取り出せる(self) -> None:
        matched = re.fullmatch(
            PREFERENCE_REPEATED_REQUEST_PATTERN, "好み入力「優」で推薦を10回連続で要求する"
        )

        assert matched is not None
        assert matched.group("preference") == "優"
        assert matched.group("times") == "10"
