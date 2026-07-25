"""設定と prefix 定数のテスト（T17・design.md §2）。

**このモジュールのテストは K1・K2 の事故を止めるための関門である。**

- **K1**: `cl-nagoya/ruri-v3-pt-30m` は**未ファインチューニングの事前学習版**で、
  文埋め込みの品質が異なる。ID が酷似しており取り違え事故が起きやすい。
- **K2**: Web で流通している `"クエリ: "` / `"文章: "` は **Ruri v1/v2 の規約であり v3 では誤り**。
  v3 は `"検索クエリ: "` / `"検索文書: "` で、**末尾の半角スペースまでが prefix の一部**である。

どちらも「テストが通るのに精度だけが静かに劣化する」種類の間違いなので、
値そのものを明示アサートして固定する。
"""

from pytest import MonkeyPatch

from app.infrastructure import config
from app.infrastructure.config import DOCUMENT_PREFIX, QUERY_PREFIX, Settings

# 取り違えやすい誤った値（design.md §2.1）。テストの意図を読み手に伝えるために名前を与える。
_PRETRAINED_MODEL_ID = "cl-nagoya/ruri-v3-pt-30m"
_RURI_V1_V2_QUERY_PREFIX = "クエリ: "
_RURI_V1_V2_DOCUMENT_PREFIX = "文章: "
_FULL_WIDTH_SPACE = "　"


class TestEmbeddingModelId:
    def test_既定のモデル識別子_ruri_v3_30m_と完全一致する(self) -> None:
        assert Settings().embedding_model_id == "cl-nagoya/ruri-v3-30m"

    def test_既定のモデル識別子_事前学習版のptを指していない(self) -> None:
        model_id = Settings().embedding_model_id

        assert model_id != _PRETRAINED_MODEL_ID
        assert "-pt-" not in model_id


class TestPrefixes:
    def test_好み入力側のprefix_v3の検索クエリである(self) -> None:
        assert QUERY_PREFIX == "検索クエリ: "

    def test_プロフィール文側のprefix_v3の検索文書である(self) -> None:
        assert DOCUMENT_PREFIX == "検索文書: "

    def test_prefix_v1v2の規約ではない(self) -> None:
        assert QUERY_PREFIX != _RURI_V1_V2_QUERY_PREFIX
        assert DOCUMENT_PREFIX != _RURI_V1_V2_DOCUMENT_PREFIX

    def test_prefix_末尾が半角スペースである(self) -> None:
        for prefix in (QUERY_PREFIX, DOCUMENT_PREFIX):
            assert prefix.endswith(" ")
            assert not prefix.endswith(_FULL_WIDTH_SPACE)
            assert prefix.strip() == prefix.rstrip()

    def test_prefix定数_設定モジュールの1箇所に置かれている(self) -> None:
        """ランタイムと生成スクリプトが同じ定数を参照する（C1・K2）。"""
        assert config.QUERY_PREFIX is QUERY_PREFIX
        assert config.DOCUMENT_PREFIX is DOCUMENT_PREFIX


class TestDefaults:
    def test_埋め込み次元_256(self) -> None:
        assert Settings().embedding_dimension == 256

    def test_期待するキャラクター件数_14(self) -> None:
        assert Settings().expected_character_count == 14

    def test_推論のタイムアウト秒_5(self) -> None:
        assert Settings().inference_timeout_seconds == 5.0

    def test_推論ワーカー数_1(self) -> None:
        """G4: `max_workers=1` の縮退を受け入れる。設定値のまま残す。"""
        assert Settings().inference_max_workers == 1


class TestDataPaths:
    def test_台帳と埋め込みインデックスのパス_backendのdata配下を指す(self) -> None:
        settings = Settings()

        assert settings.character_catalog_path.name == "characters.json"
        assert settings.embedding_index_path.name == "embedding_index.json"
        assert settings.character_catalog_path.parent == settings.embedding_index_path.parent
        assert settings.character_catalog_path.parent.name == "data"

    def test_環境変数で上書きできる(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("IMAS_CHARA_MATCH_INFERENCE_TIMEOUT_SECONDS", "0.25")

        assert Settings().inference_timeout_seconds == 0.25
