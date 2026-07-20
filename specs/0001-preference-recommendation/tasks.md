# 好み推薦（Preference Recommendation）（Tasks）

Status: Approved

入力: `specs/0001-preference-recommendation/design.md`（Status: Approved・§10 に G1〜G6 の決定を記録済み）
受け入れ基準: `specs/0001-preference-recommendation/acceptance.feature`（**38シナリオ・全て `@backend`**。`@e2e` は無い）
要件: `specs/0001-preference-recommendation/requirements.md`（R-1〜R-28 ＋ NFR-1・NFR-2）
スタック: `.claude/profiles/python-fastapi/profile.yml`

---

## 0. 進め方の前提

### 0.1 ビルド順

Clean Architecture の**内側から外側へ**積む。実パスは `profile.yml` の `layers` に従う。

```
enabling（設定・ゲート・データ隔離）
  → domain（backend/app/domain）
  → application（backend/app/application：ユースケース＋ポート抽象）
  → adapters（backend/app/adapters：schemas / api）
  → infrastructure（backend/app/infrastructure：設定・ローダ・埋め込み器）
  → composition root（backend/app/main.py）
  → 受け入れシナリオの束ね（pytest-bdd）
  → scripts・契約テスト・最終ゲート
```

> **adapters を infrastructure より先に置く理由**: design.md §4.2 の通り `adapters/api` は
> application の抽象と `schemas` だけに依存し、`infrastructure` を知らない。
> import 依存が無いため、adapters は infrastructure より先に完成させられる。
> import-linter の layers 契約上の「外→内」の並び（infrastructure が最外）とは別の話である。

### 0.2 TDD の型（すべての実装タスク共通）

1. **red** — 対象の振る舞いを表すテストを先に書き、失敗することを確認する。
2. **green** — 最小実装で通す。
3. **refactor** — 品質ゲートを緑に保ったまま整える。

**受け入れシナリオ（`@backend`）の扱い**: Gherkin 原本は
`specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する（コピーしない）。
束ねは pytest-bdd の **`@scenario(FEATURE, "シナリオ名")` 明示バインド**で行い、
そのタスクで green にするシナリオだけを収集する（`scenarios()` の一括バインドは使わない）。

**シナリオの参照はシナリオ名＋`@R-x` で行う**（`.feature` の行番号は編集でズレるため使わない）。

### 0.3 シナリオを束ねる位置（重要な作業方針）

38シナリオはすべて **API シーム（`TestClient` ＋ `dependency_overrides` ＋ フェイク `Embedder`）**
で束ねる。理由:

- Gherkin の「推薦を要求する」「推薦一覧が返る」「拒否が返る」は API 境界の語彙であり、
  R-14（レスポンス全体）・R-15（ログ）・R-19（起動）・R-27/R-28（503/504）は
  API 境界でしか観測できない。
- pytest-bdd のステップ実装は**1つの文に1つの意味**に保ちたい。層ごとに別のステップ実装を
  持つと、同じ日本語文が複数の意味を持ち、保守不能になる。

したがって **domain / application / infrastructure の各タスクは素の単体テストで red→green** し、
**シナリオは Phase 6 の束ねタスクで green にする**（Phase 5 のウォーキングスケルトンのみ例外で
`@R-1` を1本通す）。各シナリオの所有タスクは §3 の網羅表で一意に定める。

### 0.4 品質ゲート（完了条件で参照する定型）

各タスクの完了条件に出てくる「**ゲート緑**」は、以下がすべて成功することを指す
（`profile.yml` の `quality_gates` ＋ `test_cmd`）。

| # | コマンド |
| --- | --- |
| G-lint | `cd backend && uv run ruff check .` |
| G-fmt | `cd backend && uv run ruff format --check .` |
| G-type | `cd backend && uv run pyright`（strict） |
| G-arch | `cd backend && uv run lint-imports`（import-linter） |
| G-cx | `cd backend && uv run xenon --max-absolute B --max-modules B --max-average A app` |
| G-test | `cd backend && uv run pytest` |

> **粒度の目安**: 1モジュール 200行以内・G-cx（`--max-absolute B`）に収まること。
> 超えそうなタスクは分割する（本書では `RecommendationCandidates.assemble` の検証6件を
> private メソッドへ分けることで B 以内に収める前提を置いている）。

---

## 1. タスク一覧

凡例: **対象シナリオ**は「そのタスクで green にする `acceptance.feature` のシナリオ」。
`—` はイネーブリング／単体テストのみのタスク（design.md の方針どおりシナリオを持たない）。

### Phase 0 — イネーブリング（シナリオ無し）

#### T01 テスト土台の設定（pytest マーカー・BDD 参照パス・requires_model 除外）

- **依存**: なし
- **対象シナリオ**: —
- **内容**:
  - `backend/pyproject.toml` の `[tool.pytest.ini_options]` に **`markers`** を登録する:
    `R-1`〜`R-28`（28個）・`backend`・`requires_model`。
    Gherkin タグは pytest マーカーへ変換されるため、未登録のままだと警告が出る。
  - `addopts = "-m 'not requires_model'"` を設定し、**実モデル契約テストを CI から既定除外**する（design.md §9.2）。
  - `backend/tests/conftest.py` に Gherkin 原本への**相対参照**定数を置く
    （リポジトリルート基準で `specs/0001-preference-recommendation/acceptance.feature` を解決する。**コピーしない**）。
  - `backend/tests/step_defs/` を pytest-bdd のステップ置き場として使う（`profile.yml` の `step_defs_location`）。
- **完了条件**: G-test が exit 0（収集0でも可）／マーカー未登録警告が出ない／G-lint・G-fmt 緑。

#### T02 `backend/data/` の非公開化（`.gitignore` 追加）

- **依存**: なし
- **対象シナリオ**: —
- **内容**: design.md §10「スコープ外だが記録に残す事項」の実施。
  リポジトリルートの `.gitignore` に `backend/data/` を追加する。
  `characters.json` と `embedding_index.json` は**いずれも非公開データ**なので、
  `.gitkeep` 等の例外も置かない（ディレクトリごと追跡対象外）。
- **完了条件**: `git check-ignore -v backend/data/characters.json` と
  `git check-ignore -v backend/data/embedding_index.json` がどちらも一致を返す／
  `git status` に `backend/data/` 配下が現れない。

#### T03 埋め込み用オプショナル依存グループの追加

- **依存**: なし
- **対象シナリオ**: —
- **内容**: `backend/pyproject.toml` に design.md §9.1 の extra を追加する。
  - `[project.optional-dependencies]` の `embedding` = `sentence-transformers>=3.0` ＋
    `transformers>=4.48.0` ＋ `torch>=2.4`。
  - **`torch` は CPU ビルドを明示指定**する（`[[tool.uv.index]]` に PyTorch CPU wheel index を
    `explicit = true` で登録し、`[tool.uv.sources]` で `torch` をそのインデックスに固定）。
  - **`flash-attn` は入れない**（design.md §2.1-4。CPU 運用でビルド失敗の原因になる）。
  - **既定依存・`dev` グループには入れない**。CI と pre-commit の通常 `uv sync` で torch を落とさない。
  - `uv.lock` の更新をコミットする（再現性の担保）。
- **完了条件**: extra 無しの `uv sync` 後に `torch` が導入されていない（`uv pip list` で確認）／
  G-test・G-lint・G-fmt 緑（extra 未導入の状態で）。
  `uv sync --extra embedding` の成功確認は**手動**（CI では実行しない）。
- **注意**: ホスト環境を汚さない。依存追加は `backend/` の root で `uv add` のみ（グローバル導入禁止）。

---

### Phase 1 — domain（`backend/app/domain/`・標準ライブラリのみ）

> 本 Phase 全体の共通完了条件: `backend/app/domain/` 配下に
> `fastapi` / `starlette` / `sqlalchemy` / `pydantic` / `pydantic_settings` / `uvicorn` /
> **`numpy`** の import が無いこと（design.md D1・C3）。G-arch で機械検証する。

#### T04 `domain/errors.py` — `ErrorCode` と `DomainError`

- **依存**: T01
- **対象シナリオ**: —
- **内容**:
  - `ErrorCode`（`StrEnum`）に design.md §5.5 の**14コード**を定義する:
    `PREFERENCE_EMPTY` / `PREFERENCE_TOO_LONG` / `EMBEDDING_MODEL_ID_MISMATCH` /
    `EMBEDDING_DIMENSION_MISMATCH` / `EMBEDDING_ZERO_NORM` / `EMBEDDING_INDEX_EMPTY` /
    `EMBEDDING_INDEX_UNAVAILABLE` / **`CHARACTER_CATALOG_UNAVAILABLE`** /
    `CHARACTER_ID_SET_MISMATCH` / `CHARACTER_COUNT_MISMATCH` /
    `CHARACTER_PROFILE_TEXT_EMPTY` / `EMBEDDING_MODEL_UNAVAILABLE` / `EMBEDDER_TIMEOUT` /
    `SIMILARITY_OUT_OF_RANGE`。
    （`CHARACTER_CATALOG_UNAVAILABLE` は論点 **O1** の決定で追加。**design.md §5.5 の表を正**とする）
  - `DomainError` は **`ErrorCode` ごとの固定テンプレート**に、**識別子・件数・次元だけ**を
    差し込んで message を組み立てる（design.md §5.4・R-15・R-27）。
    **任意文字列・例外文字列・ファイルパスを連結する API を持たせない。**
- **単体テスト（red 先行）**: 全 `ErrorCode` にテンプレートが存在する（網羅テスト）／
  差し込みに使える値の型が識別子・件数・次元に限られている／
  message が入力データ（プロフィール文・ベクトル・パス）を受け取れない。
- **完了条件**: ゲート緑。

#### T05 `domain/character.py` — `CharacterId` / `CharacterKind` / `Character`

- **依存**: T04
- **対象シナリオ**: —
- **内容**: design.md §3.2 の値オブジェクト・エンティティ。すべて `@dataclass(frozen=True)`。
  `CharacterKind` は `StrEnum`（`IDOL` / `PRODUCER`）。
  **`Character` に `profile_text` フィールドを作らない**（D2・R-14 の構造保証）。
- **単体テスト**: `CharacterId` の空文字拒否／`display_name` の空拒否／
  **`dataclasses.fields(Character)` に `profile_text` も `embedding` も存在しない**（構造の検証）／
  `CharacterId` の昇順比較が R-3 のタイブレーク鍵として機能する。
- **完了条件**: ゲート緑。

#### T06 `domain/embedding.py` — `Embedding` / `Similarity` / `cosine_similarity`

- **依存**: T04
- **対象シナリオ**: —
- **内容**: design.md §3.2・§3.6・§4.1。
  - `Embedding(values: tuple[float, ...])`: 次元 ≥ 1、**ノルム > 0**（違反は `EMBEDDING_ZERO_NORM`）。
    `@dataclass(frozen=True, repr=False)` とし `__repr__` を `Embedding(dimension=256)` に固定する（R-15）。
  - `Similarity(value: float)`: 値域 -1〜1。`|value| <= 1 + 1e-9` は `-1.0`/`1.0` へ**クランプ**、
    それを超えたら `SIMILARITY_OUT_OF_RANGE`。**丸め・0〜100 変換は一切しない**（R-7）。
  - `cosine_similarity(a, b) -> Similarity`: **標準ライブラリのみ**（`math`）。
    総和は `math.fsum` ではなく**単純な逐次加算**（順序固定＝R-25/R-26）。
    次元不一致は `EMBEDDING_DIMENSION_MISMATCH`。ノルム0の再チェックは防御的に置き、
    到達不能である旨をコメントで示す（R-24）。
- **単体テスト**: ノルム0の構築拒否／`repr()` に数値列が現れない／
  次元不一致で `EMBEDDING_DIMENSION_MISMATCH`／同一入力で**ビット単位に同一**の結果／
  単位ベクトル同士で `1.0` を僅かに超える値がクランプされる／`1.1` は例外。
- **完了条件**: ゲート緑。加えて `backend/app/domain/` に `numpy` の import が無いこと。

#### T07 `domain/preference.py` — `Preference.from_raw`

- **依存**: T04
- **対象シナリオ**: —（R-8〜R-12 の核。シナリオは T25 で green）
- **内容**: design.md §3.3 の**固定順序**を実装する。
  1. NFKC 正規化 → 2. Unicode カテゴリ `Cc`（制御）・`Cf`（書式・ZWSP/ZWNJ/ZWJ/BOM）の除去
  → 3. 空白除去（`str.strip()`。**全角スペース U+3000 を含む空白類を明示指定**）
  → 4. 判定（0文字 → `PREFERENCE_EMPTY`／201文字以上 → `PREFERENCE_TOO_LONG`／1〜200 → 受理）。
  **文字数は正規化後の Python 文字数（コードポイント数）**。トークン数ではない。
  生成口は `from_raw` のみ。
- **単体テスト**: 半角スペース／全角スペース／改行／タブ／全角スペースと改行の各のみ入力 → 空拒否／
  ゼロ幅文字のみ → 空拒否／**200文字ちょうど受理・201文字拒否**の境界／1文字受理／
  前後空白・改行の有無で `Preference` が等価／ゼロ幅＋制御文字混在で等価／
  記号のみ・絵文字・英語を拒否しない（R-12）。
- **K4 の固定**: 絵文字の異体字セレクタ **U+FE0F** と NFKC の副作用（全角→半角変換）の挙動を、
  期待値として**テストで固定**する（design.md K4）。
- **完了条件**: ゲート緑。

#### T08 `domain/recommendation.py` — `Rank` / `RecommendationItem` / `Recommendation`

- **依存**: T05・T06
- **対象シナリオ**: —（R-2/R-3/R-5/R-6 の核。シナリオは T23・T24 で green）
- **内容**: design.md §3.5。
  - `RecommendationItem` は **`character_id`・`display_name`・`rank`・`similarity`・`character_kind` の5項目のみ**（R-5）。
  - 生成口は **`Recommendation.from_scored(scored)` のみ**（`__init__` は直接呼ばない扱い）。
    整列キーは **`(-similarity, character_id)`** の全順序。先頭から `Rank(1), Rank(2), ...` を振る。
  - `__post_init__` が事後条件を再検証する（単調非増加／同値時の識別子昇順／`rank` の1始まり連番／
    `character_id` の一意性）。
- **単体テスト**: 降順整列／同値タイの識別子昇順／**入力順を変えても結果が同一**（安定ソートに頼らない設計の検証）／
  `rank` 連番／識別子重複の拒否／項目が5属性のみ（`dataclasses.fields` で構造検証）。
- **完了条件**: ゲート緑。

#### T09 `domain/embedding_index.py` — `EmbeddingIndex`

- **依存**: T06
- **対象シナリオ**: —（R-17/R-21 の核。シナリオは T29 で green）
- **内容**: design.md §3.2。`model_id`・`dimension`・
  `entries: tuple[tuple[CharacterId, Embedding], ...]`。不変条件:
  1件以上（`EMBEDDING_INDEX_EMPTY`）／全 `Embedding` が同一次元（`EMBEDDING_DIMENSION_MISMATCH`）／
  `CharacterId` が重複しない／**`CharacterId` の昇順で保持**（生成口で整列。R-26 の決定性）。
- **単体テスト**: 0件拒否／次元混在拒否／識別子重複拒否／**ファイル中の並びに関わらず昇順で保持**される。
- **完了条件**: ゲート緑。

#### T10 `domain/candidates.py` — 集約ルート `RecommendationCandidates`

- **依存**: T05・T08・T09
- **対象シナリオ**: —（R-16〜R-24 の判定の核。シナリオは T28・T29 で green）
- **内容**: design.md §3.4。
  - `assemble(characters, embedding_index, expected_model_id, expected_dimension, expected_character_count)`。
    検証順序は design.md §3.4 の表どおり（1: 0件 → 2: モデル識別子 → 3: 次元 →
    〔4: ノルム0は `Embedding` の不変条件で構築時に済〕→ 5: 識別子集合 → 6: 件数）。
    **検証6件は private メソッドへ分解**して G-cx（`--max-absolute B`）に収める。
  - `recommend(preference_embedding) -> Recommendation`: 次元照合 →
    **`CharacterId` 昇順**で走査して `cosine_similarity` を計算 → `Recommendation.from_scored` へ委譲。
- **単体テスト**: 各失敗ケースが**期待の `ErrorCode`** で送出される（6件）／
  検証順序（0件とモデル不一致を同時に持つ入力で 0件が先に出る 等）／
  `recommend` の次元不一致／正常系で14件の `Recommendation` が返る。
- **完了条件**: ゲート緑。とくに G-cx が B 以内。

---

### Phase 2 — application（`backend/app/application/`）

#### T11 ポート定義 — `Embedder` / `CandidatesProvider`

- **依存**: T06・T10
- **対象シナリオ**: —
- **内容**: design.md §7.1・§7.2。`typing.Protocol` で定義する。
  - `Embedder.embed_preference(text: str) -> Embedding`
    — **メソッド名が役割（クエリ側）を表す**。`prefix` という語も文字列も
    **application より内側には現れない**（C1・D6）。
  - `CandidatesProvider.get() -> RecommendationCandidates`
    — 保持している `DomainError` があればここで送出する契約。
- **完了条件**: ゲート緑。とくに **G-arch**（`application` に `pydantic` / `fastapi` 等が無いこと）。

#### T12 テストダブルとフィクスチャビルダー（C2 の土台）

- **依存**: T11
- **対象シナリオ**: —
- **内容**: **実データ・実モデル無しでテストが完走する**ための道具を `backend/tests/` 配下に用意する。
  - `FakeEmbedder`: 任意の `Embedding` を返す。**推論回数を数える**（R-9・R-18 の検証に使う）。
    遅延（`time.sleep`）と例外を注入できる（R-28・R-27）。
  - `FakeCandidatesProvider`: 集約または保持中の `DomainError` を返す。
  - **類似度ビルダー**: 「キャラクターA の類似度が 0.90 になる埋め込み」を作るヘルパ。
    好み入力側の単位ベクトル `q` を固定し、`q` と直交する単位ベクトル `p` を使って
    `v = t*q + sqrt(1 - t^2)*p` を構成することで、目標コサイン値 `t` の候補ベクトルを作る。
    **浮動小数点誤差が残るため、シナリオでの類似度比較は相対許容誤差で行う**（論点 O3）。
  - 14件の候補集合ビルダー（**実キャラクター名を使わない**。架空の `char-a`/`char-b`/`char-c` 等）。
    件数13件・識別子集合不一致・次元混在・ノルム0・空プロフィール文 の**不備版**も作れること。
- **完了条件**: G-test 緑（extra 未導入＝torch 無しの環境で）／ゲート緑。
  ビルダー自身の自己テスト（生成した埋め込みの `cosine_similarity` が目標値に一致する）を持つ。

#### T13 `application/recommend_characters.py` — `RecommendCharactersUseCase`

- **依存**: T11・T12
- **対象シナリオ**: —（R-9/R-18 の順序保証の核。シナリオは T25・T28 で green）
- **内容**: design.md §7.4。`execute(RecommendCharactersInput(raw_preference: str)) -> Recommendation`。
  処理順序を**この順で固定**する（順序自体が R-9 と R-17 の保証）:
  1. `Preference.from_raw` → 失敗なら即 `DomainError`（**推論前**）
  2. `candidates_provider.get()` → 保持中の組み立てエラーはここで送出（**推論前**）
  3. `embedder.embed_preference(preference.value)` → 推論は**ここ1回だけ**
  4. `candidates.recommend(embedding)`
  入出力は素の `dataclass`（Pydantic を使わない）。
- **単体テスト**: 201文字入力で **`FakeEmbedder` の呼び出し回数が0**／
  候補データ不備時も**呼び出し回数が0**／正常系で**ちょうど1回**／
  `embedder` に渡るのが `Preference.value`（正規化後）のみであること。
- **完了条件**: ゲート緑。

---

### Phase 3 — adapters（`backend/app/adapters/`）

#### T14 `adapters/schemas/recommendation.py` — Pydantic v2 DTO と変換

- **依存**: T08
- **対象シナリオ**: —（R-5/R-14 の構造保証。シナリオは T24・T27 で green）
- **内容**: design.md §5.2・§5.3・§5.4。
  - `RecommendRequest`: `preference: str`、`model_config = ConfigDict(extra="forbid")`、
    **`max_length=10_000` のみ**（G6 の決定：DoS 対策の粗い上限）。
    **`max_length=200` は付けない** — R-9 の200文字判定は正規化後に domain が行う。
    **目的の異なる二重の上限である旨をコメントに残す**（G6 の実装への含意）。
  - `RecommendationItemResponse`: **ちょうど5項目**
    （`character_id` / `display_name` / `rank` / `similarity: float` / `character_kind: Literal["idol","producer"]`）。
  - `RecommendationResponse`: `items: list[RecommendationItemResponse]`。
  - `ErrorResponse`: `{ "code": ..., "message": ... }`（トップレベル・フラット）。
  - domain の `Recommendation` → `RecommendationResponse` への変換関数をここに置く。
- **単体テスト**: `extra="forbid"` が余分キーを弾く／10,001文字が弾かれる／
  **レスポンススキーマに `list[float]` 型のフィールドが1つも存在しない**（構造の検証）／
  `similarity` が丸められずに往復する。
- **完了条件**: ゲート緑。

#### T15 `adapters/api/error_handling.py` — 例外ハンドラと HTTP 写像表

- **依存**: T04・T14
- **対象シナリオ**: —（HTTP 写像。シナリオは T27〜T31 で green）
- **内容**: design.md §5.4・§5.5。
  - `ErrorCode` → HTTP ステータスの**写像表**（G2 の決定：データ不備・モデル障害は **503**、
    タイムアウトは **504**、入力拒否は **422**、`SIMILARITY_OUT_OF_RANGE` は 500）。
    **表に無い `ErrorCode` は 500**。
  - `DomainError` 専用ハンドラが `JSONResponse` を**直接**返す
    （`HTTPException` は `detail` でラップするため使わない）。
  - `RequestValidationError` も**同一のエラー形式**へ写像する（G6）。
  - エラー本文の生成箇所を**この1ファイルに絞る**（R-15/R-27 の実効的な担保）。
- **単体テスト**: **写像表の網羅性**（`ErrorCode` の全メンバが表に存在する）／
  design.md §5.5 の表と**ステータスが一致**する（13件をパラメトライズ）／
  未登録コードが 500 になる／`RequestValidationError` が同一形式になる。
- **完了条件**: ゲート緑。

#### T16 `adapters/api/recommendations.py` — ルーターとタイムアウト付き推論退避

- **依存**: T13・T14・T15
- **対象シナリオ**: —（シナリオは T22 以降で green）
- **内容**: design.md §5.1・§7.3。
  - `POST /api/recommendations`（**`GET` ＋クエリ文字列にしない**）。`async def`。
  - 推論を**専用 `ThreadPoolExecutor`（既定 `max_workers=1`）**へ `run_in_executor` で退避し、
    `asyncio.wait_for(..., timeout=settings.inference_timeout_seconds)` を掛ける。
    `TimeoutError` を `DomainError(EMBEDDER_TIMEOUT)` に変換する（R-28・G4）。
  - `response_model=RecommendationResponse` を明示し、出力を5項目に限定する（R-14）。
  - 具象の供給点 `get_recommend_usecase()` / エグゼキュータの供給点をここに置く（結線は `main.py`）。
  - **`infrastructure` を import しない**。
  - **エグゼキュータの生成・破棄は composition root が持つ**。ルーターは供給点経由で受け取るだけ（論点 O2 の整理）。
- **単体テスト**: `TestClient` ＋ `dependency_overrides` で
  正常系 200／遅い `FakeEmbedder` で 504／`DomainError` が写像表どおりのステータスになる。
- **完了条件**: ゲート緑。とくに **G-arch**（`adapters` → `infrastructure` の import が無い）。

---

### Phase 4 — infrastructure（`backend/app/infrastructure/`）

#### T17 `infrastructure/config.py` — 設定（pydantic-settings）

- **依存**: T03（無くても着手可）
- **対象シナリオ**: —
- **内容**: design.md §2・§7.1・§7.3。
  - `embedding_model_id` 既定 **`"cl-nagoya/ruri-v3-30m"`**、`embedding_dimension` = **256**、
    `expected_character_count` = **14**、`inference_timeout_seconds` = **5.0**、
    `inference_max_workers` = **1**（G4：設定値のまま残す）、データファイルのパス。
  - **prefix 定数をこの1箇所に置く**（C1・K2）:
    `QUERY_PREFIX = "検索クエリ: "` / `DOCUMENT_PREFIX = "検索文書: "`。
    **末尾の半角スペースまでが prefix の一部**。ランタイムと生成スクリプトの**両方がここを参照**する。
- **単体テスト**: 既定のモデル識別子が **`"cl-nagoya/ruri-v3-30m"` と完全一致**し、
  **`"cl-nagoya/ruri-v3-pt-30m"` ではない**ことを明示アサートする（K1 の取り違え防止）／
  prefix が **v3 の規約**であり v1/v2 の `"クエリ: "` / `"文章: "` ではないこと／
  prefix の末尾に半角スペースがあること。
- **完了条件**: ゲート緑。

#### T18 `infrastructure/character_catalog_file.py` — キャラクター台帳ローダ

- **依存**: T05・T17
- **対象シナリオ**: —（R-20 の核。シナリオは T29 で green）
- **内容**: design.md §6.1・§6.3。
  - `characters.json` を読み、`Character`（`profile_text` を持たない）へ変換する。
  - **空の `profile_text` を検出**し、該当する `character_id` を集めて
    `DomainError(CHARACTER_PROFILE_TEXT_EMPTY)` を**識別子付き**で送出する（R-20）。
    メッセージ例: `profile_text is empty for character(s): char-b`。
  - **`profile_text` の寿命をこのモジュール内に閉じる**。検証後に破棄し、
    domain・application・adapters へ到達させない（R-14/R-15）。
  - ファイル不在・JSON パース失敗・キー欠落・型不正を `DomainError` へ変換する。
    **ファイルパスを message に含めない**（R-27 と同じ理由）。
    → **使用する `ErrorCode` は論点 O1 の決定に従う**。
- **単体テスト**: 壊れた JSON フィクスチャ（不在・構文エラー・キー欠落・型不正）／
  空 `profile_text` 1件・複数件／**送出された例外の文字列にプロフィール文の断片が現れない**。
- **完了条件**: ゲート緑。

#### T19 `infrastructure/embedding_index_file.py` — 埋め込みインデックスローダ

- **依存**: T06・T09・T17
- **対象シナリオ**: —（R-21/R-24 の核。シナリオは T29 で green）
- **内容**: design.md §6.2・§6.3。
  - `embedding_index.json`（**単一 JSON ファイル**・D3）を読み `EmbeddingIndex` を組み立てる。
    ノルム0は `Embedding` の構築時点で `EMBEDDING_ZERO_NORM` として判明する（R-24）。
  - ファイル不在・パース不能は `DomainError(EMBEDDING_INDEX_UNAVAILABLE)`。**パスを message に含めない**。
  - **来歴（provenance）情報** `normalized` / `document_prefix` / `generated_at` は
    **起動時に構造化ログへ1回出すだけ**で、**失敗判定に使わない**（**G3 の決定**）。
    とくに **`document_prefix` の不一致は失敗にしない**。
- **単体テスト**: 壊れた JSON／ノルム0を含む JSON → `EMBEDDING_ZERO_NORM`／0件 →
  `EmbeddingIndex` の不変条件で `EMBEDDING_INDEX_EMPTY`／
  **`document_prefix` が異なっても読み込みは成功し、ログにだけ現れる**（G3 の回帰テスト）／
  JSON の float が**往復で完全一致**する（R-26）。
- **完了条件**: ゲート緑。

#### T20 `infrastructure/startup_candidates_provider.py` — 起動時の組み立て結果を保持

- **依存**: T10・T11・T18・T19
- **対象シナリオ**: —（R-18/R-19/R-26 の核。シナリオは T28・T30 で green）
- **内容**: design.md §7.2。台帳と `embedding_index` を読み
  `RecommendationCandidates.assemble()` を**起動時に1回**実行する。
  成功なら集約を、失敗なら `DomainError` を保持し、**アプリは起動する**。
  `get()` は保持中の `DomainError` があればそれを送出する。
- **単体テスト**: 組み立て成功時に `get()` が同一インスタンスを返す（再組み立てしない）／
  失敗時に `get()` が毎回同じ `DomainError` を送出する／
  組み立て回数が**1回**であること（ローダの呼び出し回数を数える）。
- **完了条件**: ゲート緑。

#### T21 `infrastructure/ruri_embedder.py` — `Embedder` の具象

- **依存**: T11・T17
- **対象シナリオ**: —（R-19/R-27 の核。シナリオは T28・T31 で green）
- **内容**: design.md §2・§7.1・§9.1。
  - `load()` の**中で `sentence_transformers` を遅延 import** する。
    extra 未導入でも**モジュールの import は成功**し、`load()` 時に
    `DomainError(EMBEDDING_MODEL_UNAVAILABLE)` として扱われる（R-27 と同じ経路）。
  - `embed_preference(text)` は `QUERY_PREFIX + text`（= `"検索クエリ: " + text`）を組み立て、
    `encode(..., normalize_embeddings=True)` を**明示**して呼ぶ（design.md §2.1-3）。
  - `torch.set_num_threads()` を明示設定してスレッド爆発を防ぐ。
  - ロード失敗時の**元例外の型・メッセージ・スタックはサーバ側ログにのみ**記録し、
    レスポンスには載せない（R-27）。
- **単体テスト**（実モデル不要）: `sentence_transformers` 未導入をシミュレートしても
  **モジュール import が成功**する／`load()` 失敗が `EMBEDDING_MODEL_UNAVAILABLE` になる／
  モックした `SentenceTransformer` に渡る文字列が **`"検索クエリ: "` で始まる**（K2 の回帰）／
  `normalize_embeddings=True` が渡っている／**構築回数が1回**であること。
- **完了条件**: ゲート緑（extra 未導入の環境で G-test が緑であること）。

---

### Phase 5 — composition root ＋ ウォーキングスケルトン

#### T22 `app/main.py` — lifespan・結線・最初のシナリオ green

- **依存**: T16・T20・T21
- **対象シナリオ**（**1件**）:
  - `@R-1` **自然文の好み入力に推薦一覧が返る**
- **内容**: design.md §7.2・§4.2。
  - lifespan で **`RuriEmbedder.load()` を1回**・**候補の組み立てを1回**行い、`app.state` に置く。
    **どちらが失敗してもアプリは起動する**（保持した `DomainError` をリクエストごとに送出）。
  - 推論用 `ThreadPoolExecutor(max_workers=settings.inference_max_workers)` を
    **lifespan で生成し shutdown で破棄**する。
  - ルーター登録・例外ハンドラ登録・`dependency_overrides` による結線。
  - **ここで初めて pytest-bdd のステップ定義一式を作る**（`backend/tests/step_defs/`）。
    共通ステップ: 「14人のキャラクターについて有効な埋め込みインデックスが読み込まれている」
    「好み入力「…」で推薦を要求する」「推薦一覧が返る」。
    Gherkin 原本は**相対参照**（コピー禁止）、束ねは `@scenario(FEATURE, "…")` の明示バインド。
- **完了条件**: 上記1シナリオが green／ゲート緑（とくに G-arch と G-cx）／
  `/health` の既存エンドポイントが壊れていない。

---

### Phase 6 — 受け入れシナリオの束ね（残り37シナリオ）

> **本 Phase のタスクの型**: 対象シナリオを `@scenario` で束ねて **red** を確認 →
> 足りない振る舞いを**該当する層**に足して **green** → refactor。
> Phase 1〜5 で実装済みの部分は最初から緑になりうるが、**red の確認を省かない**
> （束ねた瞬間に緑なら「何を検証しているか」をレビューで確認する）。
> **新しい Gherkin シナリオ・要件を作らない。** 既存シナリオの参照とグルーピングのみ。

#### T23 束ね: 並び順の一意性と全件性（Rule R-2・R-3・R-4）

- **依存**: T22
- **対象シナリオ**（**6件**）:
  - `@R-2` 推薦一覧は類似度の降順に並ぶ
  - `@R-2` 小数2桁の表示では同点に見える僅差でも順位は一意に定まる
  - `@R-3` 類似度が同値のときは識別子の昇順に並ぶ
  - `@R-3` 類似度が同値のキャラクターの並びは実行のたびに入れ替わらない
  - `@R-4` 推薦一覧は14件で同一キャラクターが重複しない
  - `@R-4` 登録済みの全キャラクターが推薦一覧に1回ずつ現れる
- **内容**: T12 の類似度ビルダーで「A/B/C の類似度が 0.90/0.70/0.50」「0.83419 と 0.83421」
  「char-a と char-b がいずれも 0.75」を構成するステップを追加する。
  同値タイは**厳密に同一の `Similarity` 値**になるよう、同一ベクトルを2つの識別子に割り当てる。
- **完了条件**: 6シナリオ green／ゲート緑。

#### T24 束ね: 推薦項目の構成（Rule R-5・R-6・R-7）

- **依存**: T22
- **対象シナリオ**（**4件**）:
  - `@R-5` 推薦項目は識別子・表示名・順位・類似度・種別を持つ
  - `@R-5` プロデューサーが上位に来てもキャラクター種別で判別できる
  - `@R-6` 順位は1から連番で振られる
  - `@R-7` 類似度はコサイン類似度の生値で返る
- **内容**: レスポンス JSON のキー集合が**ちょうど5個**であることを検証するステップ／
  `character_kind` が `"producer"` / `"idol"` で判別できること／
  `rank` が 1〜14 の連番／`similarity` が **0.4213 相当（相対許容誤差内）**で、
  0〜100 への正規化も丸めも行われていないこと。
- **完了条件**: 4シナリオ green／ゲート緑。

#### T25 束ね: 好み入力の拒否と正規化（Rule R-8・R-9・R-10・R-11・R-12）

- **依存**: T22
- **対象シナリオ**（**9件**。うち Scenario Outline 2件）:
  - `@R-8` 空文字の好み入力は拒否される
  - `@R-8` **Scenario Outline** 空白文字だけの好み入力は拒否される（Examples 5行）
  - `@R-8 @R-11` ゼロ幅文字のみの好み入力は正規化後に空となり拒否される
  - `@R-9` 201文字の好み入力は推論の前に拒否される
  - `@R-10` 200文字ちょうどの好み入力は受理される
  - `@R-10` 1文字の好み入力は受理される
  - `@R-11` 前後の空白と改行の有無は推薦結果に影響しない
  - `@R-11` ゼロ幅文字と制御文字は正規化で除去される
  - `@R-12` **Scenario Outline** 文字種を理由に好み入力を拒否しない（Examples 3行）
- **内容**: 拒否は **422** ＋ `PREFERENCE_EMPTY` / `PREFERENCE_TOO_LONG`。
  「埋め込み器による推論は1回も行われていない」は **`FakeEmbedder` の呼び出し回数0**で検証する。
  R-11 の2件は「取得済みの推薦一覧」と**識別子の並びも類似度の値も同一**であることを比較する。
- **完了条件**: 9シナリオ（Examples 展開で計15ケース）green／ゲート緑。

#### T26 束ね: 意味的に無関係な入力の受理（Rule R-13）

- **依存**: T22
- **対象シナリオ**（**2件**）:
  - `@R-13` 意味的に無関係な好み入力でも順位付きの一覧が返る
  - `@R-13` 最上位の類似度が負値でも負値のまま降順で返る
- **内容**: 「すべての類似度が 0.05 以下」「すべて -0.10 以下」を構成するステップ。
  **閾値による除外・フィルタが存在しない**ことを14件返却で確認する。
- **完了条件**: 2シナリオ green／ゲート緑。

#### T27 束ね: 非公開データの非流出（Rule R-14・R-15）

- **依存**: T22
- **対象シナリオ**（**3件**）:
  - `@R-14` 推薦レスポンスにプロフィール文と埋め込みベクトルが現れない
  - `@R-15` データ不備の失敗メッセージにプロフィール文の断片が含まれない
  - `@R-15` デバッグログレベルでも埋め込みベクトルがログに出力されない
- **内容**: 「一意の目印となる語句」をフィクスチャのプロフィール文に埋め、
  **レスポンス本文の文字列全体**・**失敗メッセージ**・**`caplog` で捕捉した全ログ**を走査する。
  埋め込みベクトルの数値列の非出現も同様に走査する。ログレベルは `DEBUG` に設定して実行する。
- **完了条件**: 3シナリオ green／ゲート緑。

#### T28 束ね: 事前計算した埋め込みの鮮度検証（Rule R-16〜R-19）

- **依存**: T22
- **対象シナリオ**（**4件**）:
  - `@R-16` 保存済み埋め込みのモデル識別子が設定と異なると失敗する
  - `@R-17` 埋め込みの次元が混在すると類似度計算の前に失敗する
  - `@R-18` 2回目のリクエストでキャラクター側の埋め込みを再計算しない
  - `@R-19` 埋め込みモデルのロードは起動時の1回のみ行われる
- **内容**: R-16/R-17 は **503**。R-17 の「類似度の計算は1件も行われていない」は
  `cosine_similarity` の呼び出し回数0（またはモンキーパッチした計数）で検証する。
  R-18 は `FakeEmbedder` の推論回数が2回目の要求で**ちょうど1回**であること。
  R-19 は **`SentenceTransformer` の構築回数**を数える（論点 O4 の決定に従う）。
- **完了条件**: 4シナリオ green／ゲート緑。

#### T29 束ね: 候補データ不備の検出（Rule R-20〜R-24）

- **依存**: T22
- **対象シナリオ**（**5件**）:
  - `@R-20` プロフィール文が空のキャラクターがあると失敗する
  - `@R-21` 埋め込みインデックスが0件だと空の一覧ではなく失敗を返す
  - `@R-22` 埋め込みとキャラクター台帳の識別子が一致しないと失敗する
  - `@R-23` キャラクターの件数が14件でないと失敗する
  - `@R-24` ノルムが0の埋め込みが混ざると0除算にならず失敗する
- **内容**: すべて **503**（G2 の決定）。R-20 は失敗メッセージから**識別子を特定できる**こと。
  R-21 は「件数0件の推薦一覧」が返らない（200 で空配列にならない）こと。
  R-24 は `ZeroDivisionError` が発生しないことを明示的に確認する。
  不備版フィクスチャは T12 のビルダーで作る（**実データを使わない**）。
- **完了条件**: 5シナリオ green／ゲート緑。

#### T30 束ね: 推薦の再現性（Rule R-25・R-26）

- **依存**: T22
- **対象シナリオ**（**2件**）:
  - `@R-25` 同一の好み入力を10回連続で送ると10回とも同一結果になる
  - `@R-26` プロセス再起動をまたいでも同一結果になる
- **内容**: R-25 は10回の応答が**識別子の並びも類似度の値もビット単位で同一**であること。
  R-26 は**同一のフィクスチャファイルから `TestClient` を作り直す**ことで
  「再起動」を表現し、再起動前の結果と比較する（`app` の再生成＝lifespan の再実行）。
- **完了条件**: 2シナリオ green／ゲート緑。

#### T31 束ね: モデル障害時の扱い（Rule R-27・R-28）

- **依存**: T22
- **対象シナリオ**（**2件**）:
  - `@R-27` 埋め込みモデルの初期化に失敗すると内部情報を出さずに失敗する
  - `@R-28` 推論がタイムアウト時間を超えるとタイムアウトとして失敗する
- **内容**: R-27 は **503** ＋ 失敗メッセージに**モデル名・ファイルパス・スタックトレースが現れない**
  ことを走査で確認する。R-28 は **504**。
  タイムアウト値は**テスト用に短い値を注入**する（`inference_timeout_seconds` を 0.1 等に上書き）。
  **実時間5秒を待つテストを書かない**。
- **完了条件**: 2シナリオ green／ゲート緑／テスト実行時間が実用的な範囲に収まる。

---

### Phase 7 — スクリプト・契約テスト・仕上げ

#### T32 `backend/scripts/build_embedding_index.py` — 埋め込みインデックス生成スクリプト

- **依存**: T17・T19
- **対象シナリオ**: —
- **内容**: design.md §6.4。**このスクリプト自体は公開してよい**（生成物は非公開）。
  - `characters.json` を読む → 各 `profile_text` に **`config.DOCUMENT_PREFIX`（= `"検索文書: "`）**を前置
    → `SentenceTransformer("cl-nagoya/ruri-v3-30m").encode(..., normalize_embeddings=True)`
    → **`character_id` 昇順**で `embedding_index.json` へ書き出す（ファイル自体を決定的にする・R-26 の補強）。
  - メタデータ（`schema_version` / `embedding_model_id` / `dimension` / `normalized` /
    `document_prefix` / `generated_at`）を必ず記録する。
  - **`app/` から import されない**（アプリ本体の外に置く）。
  - `embedding` extra が入っている環境でのみ実行する。
- **単体テスト**（実モデル不要）: エンコーダをモックし、
  **prefix が `"検索文書: "` である**こと（K2 の回帰）／`normalize_embeddings=True` が渡ること／
  出力が `character_id` 昇順であること／メタデータが揃っていることを検証する。
  **実行そのものは手動**（実データが必要なため CI では回さない）。
- **完了条件**: モックによる単体テストが緑／ゲート緑／
  `app/` からこのスクリプトへの import が無いこと。

#### T33 実モデルとの契約テスト（`@pytest.mark.requires_model`・CI 除外・手動実行）

- **依存**: T21・T32・T03
- **対象シナリオ**: —
- **内容**: design.md §9.2 の検証項目を `@pytest.mark.requires_model` 付きで書く。
  T01 の `addopts = "-m 'not requires_model'"` により **CI からは既定で除外**される。
  - **モデル識別子が `cl-nagoya/ruri-v3-30m` であり `-pt-` 版でない**（K1 の最終確認）
  - ロードできる
  - **埋め込み次元が 256**
  - 同一入力で同一ベクトルが返る（R-25 の実モデル側の裏付け）
  - prefix 付きの推論が所定時間内に返る
- **完了条件**: 既定の `uv run pytest` で**収集されない**（除外が効いている）／
  `uv run pytest -m requires_model`（extra 導入環境）を**手動で1回**通し、結果を PR 本文に記録する。

#### T34 仕上げ — 全ゲート・整合確認・実行手順

- **依存**: T22〜T33
- **対象シナリオ**: —（既存38シナリオの通しでの green を確認）
- **内容**:
  - **38シナリオすべてが green** であることを通しで確認する（§3 の網羅表と照合）。
  - `adapters/api` の HTTP 写像表と **design.md §5.5 の表が一致**していることを目視で確認する。
  - `backend/data/` が `git status` に現れないことを最終確認する（T02 の回帰）。
  - `backend/scripts/build_embedding_index.py` の**実行手順**を短く記す
    （extra の導入方法・入力ファイル・出力先。**実データの中身は書かない**）。
  - 全ゲート（G-lint / G-fmt / G-type / G-arch / G-cx / G-test）を通す。
- **完了条件**: 全ゲート緑／38シナリオ green／レビュー役（spec-compliance・test-coverage・code-reviewer）の指摘が解消済み。

---

## 2. 推奨順序と依存の骨子

```
T01 ─┬─────────────────────────────────────────────────────────┐
T02  │（独立・いつでも可）                                      │
T03 ─┘                                                          │
     │                                                          │
     ▼  domain（内側から）                                      │
    T04 errors ──┬── T05 character ──┐                          │
                 ├── T06 embedding ──┼── T08 recommendation ──┐ │
                 ├── T07 preference  └── T09 index ───────────┤ │
                 │                                            ▼ │
                 └────────────────────────────────► T10 candidates
                                                          │
     ▼  application                                       │
    T11 ports ◄───────────────────────────────────────────┘
     └── T12 テストダブル ── T13 usecase
                                │
     ▼  adapters                │
    T14 schemas ── T15 error_handling ── T16 router ◄───┘
                                             │
     ▼  infrastructure                       │
    T17 config ──┬── T18 catalog ──┐         │
                 ├── T19 index ────┼── T20 provider
                 └── T21 embedder  │         │
                                   ▼         ▼
     ▼  composition root      T22 main.py + @R-1（ウォーキングスケルトン）
                                   │
     ▼  受け入れ束ね（T22 完了後は相互独立・並行可）
        T23  T24  T25  T26  T27  T28  T29  T30  T31
                                   │
     ▼  仕上げ                T32 script ── T33 contract test ── T34 finish
```

- **T02・T03 は他と独立**。T03 は `uv.lock` を触るため、他のタスクとの同時進行を避けると衝突が減る。
- **T23〜T31 は T22 完了後は相互に独立**。並行して進められる（ただしステップ定義ファイルの
  競合を避けるため、Rule ごとにモジュールを分ける）。
- **T33 は CI に載らない**ため、実行タイミングは自由。ただし **T03 が前提**。

---

## 3. 網羅確認 — 38シナリオ × 割り当てタスク

`acceptance.feature` の **Scenario / Scenario Outline ブロックは全38件**。
すべてがいずれかのタスクに割り当たっていることを以下に示す。
（Scenario Outline は1ブロック＝1シナリオとして数える。Examples 展開では
T25 の2件が 5＋3 ケースに増え、実行ケース数は計 44 になる。）

| # | Rule | シナリオ名 | タグ | 担当タスク |
| --- | --- | --- | --- | --- |
| 1 | 好み入力1件に対する推薦 | 自然文の好み入力に推薦一覧が返る | `@R-1` | **T22** |
| 2 | 並び順の一意性 | 推薦一覧は類似度の降順に並ぶ | `@R-2` | **T23** |
| 3 | 並び順の一意性 | 小数2桁の表示では同点に見える僅差でも順位は一意に定まる | `@R-2` | **T23** |
| 4 | 並び順の一意性 | 類似度が同値のときは識別子の昇順に並ぶ | `@R-3` | **T23** |
| 5 | 並び順の一意性 | 類似度が同値のキャラクターの並びは実行のたびに入れ替わらない | `@R-3` | **T23** |
| 6 | 全件が漏れなく返ること | 推薦一覧は14件で同一キャラクターが重複しない | `@R-4` | **T23** |
| 7 | 全件が漏れなく返ること | 登録済みの全キャラクターが推薦一覧に1回ずつ現れる | `@R-4` | **T23** |
| 8 | 推薦項目の構成 | 推薦項目は識別子・表示名・順位・類似度・種別を持つ | `@R-5` | **T24** |
| 9 | 推薦項目の構成 | プロデューサーが上位に来てもキャラクター種別で判別できる | `@R-5` | **T24** |
| 10 | 推薦項目の構成 | 順位は1から連番で振られる | `@R-6` | **T24** |
| 11 | 推薦項目の構成 | 類似度はコサイン類似度の生値で返る | `@R-7` | **T24** |
| 12 | 好み入力の拒否 | 空文字の好み入力は拒否される | `@R-8` | **T25** |
| 13 | 好み入力の拒否 | 空白文字だけの好み入力は拒否される（**Outline**・5例） | `@R-8` | **T25** |
| 14 | 好み入力の拒否 | ゼロ幅文字のみの好み入力は正規化後に空となり拒否される | `@R-8 @R-11` | **T25** |
| 15 | 好み入力の拒否 | 201文字の好み入力は推論の前に拒否される | `@R-9` | **T25** |
| 16 | 好み入力の拒否 | 200文字ちょうどの好み入力は受理される | `@R-10` | **T25** |
| 17 | 好み入力の拒否 | 1文字の好み入力は受理される | `@R-10` | **T25** |
| 18 | 表記ゆれの正規化 | 前後の空白と改行の有無は推薦結果に影響しない | `@R-11` | **T25** |
| 19 | 表記ゆれの正規化 | ゼロ幅文字と制御文字は正規化で除去される | `@R-11` | **T25** |
| 20 | 無関係な入力の受理 | 文字種を理由に好み入力を拒否しない（**Outline**・3例） | `@R-12` | **T25** |
| 21 | 無関係な入力の受理 | 意味的に無関係な好み入力でも順位付きの一覧が返る | `@R-13` | **T26** |
| 22 | 無関係な入力の受理 | 最上位の類似度が負値でも負値のまま降順で返る | `@R-13` | **T26** |
| 23 | 非公開データの非流出 | 推薦レスポンスにプロフィール文と埋め込みベクトルが現れない | `@R-14` | **T27** |
| 24 | 非公開データの非流出 | データ不備の失敗メッセージにプロフィール文の断片が含まれない | `@R-15` | **T27** |
| 25 | 非公開データの非流出 | デバッグログレベルでも埋め込みベクトルがログに出力されない | `@R-15` | **T27** |
| 26 | 埋め込みの鮮度検証 | 保存済み埋め込みのモデル識別子が設定と異なると失敗する | `@R-16` | **T28** |
| 27 | 埋め込みの鮮度検証 | 埋め込みの次元が混在すると類似度計算の前に失敗する | `@R-17` | **T28** |
| 28 | 埋め込みの鮮度検証 | 2回目のリクエストでキャラクター側の埋め込みを再計算しない | `@R-18` | **T28** |
| 29 | 埋め込みの鮮度検証 | 埋め込みモデルのロードは起動時の1回のみ行われる | `@R-19` | **T28** |
| 30 | 候補データ不備の検出 | プロフィール文が空のキャラクターがあると失敗する | `@R-20` | **T29** |
| 31 | 候補データ不備の検出 | 埋め込みインデックスが0件だと空の一覧ではなく失敗を返す | `@R-21` | **T29** |
| 32 | 候補データ不備の検出 | 埋め込みとキャラクター台帳の識別子が一致しないと失敗する | `@R-22` | **T29** |
| 33 | 候補データ不備の検出 | キャラクターの件数が14件でないと失敗する | `@R-23` | **T29** |
| 34 | 候補データ不備の検出 | ノルムが0の埋め込みが混ざると0除算にならず失敗する | `@R-24` | **T29** |
| 35 | 推薦の再現性 | 同一の好み入力を10回連続で送ると10回とも同一結果になる | `@R-25` | **T30** |
| 36 | 推薦の再現性 | プロセス再起動をまたいでも同一結果になる | `@R-26` | **T30** |
| 37 | モデル障害時の扱い | 埋め込みモデルの初期化に失敗すると内部情報を出さずに失敗する | `@R-27` | **T31** |
| 38 | モデル障害時の扱い | 推論がタイムアウト時間を超えるとタイムアウトとして失敗する | `@R-28` | **T31** |

**タスク別の内訳**: T22=1・T23=6・T24=4・T25=9・T26=2・T27=3・T28=4・T29=5・T30=2・T31=2
→ 合計 **1+6+4+9+2+3+4+5+2+2 = 38**。

**確認: 38シナリオすべてが担当タスクを持ち、重複割り当ては無い。**
（逆方向 — 全タスクがシナリオを持つこと — は要求されない。T01〜T21・T32〜T34 は
イネーブリング／単体テストのみのタスクであり、design.md の方針どおりシナリオを持たない。）

---

## 4. トレーサビリティ — 要件 → タスク

R-1〜R-28（28件）＋ NFR-1・NFR-2（2件）＝ **30件**。

| 要件 | 実装タスク | シナリオを green にするタスク |
| --- | --- | --- |
| R-1 | T10・T13・T16・T22 | T22 |
| R-2 | T06・T08・T10 | T23 |
| R-3 | T05・T08・T09 | T23 |
| R-4 | T09・T10 | T23 |
| R-5 | T08・T14 | T24 |
| R-6 | T08 | T24 |
| R-7 | T06・T14 | T24 |
| R-8 | T07・T15 | T25 |
| R-9 | T07・T13・T15 | T25 |
| R-10 | T07 | T25 |
| R-11 | T07 | T25 |
| R-12 | T07 | T25 |
| R-13 | T06・T10 | T26 |
| R-14 | T05・T08・T14・T18 | T27 |
| R-15 | T04・T06・T15・T18・T19 | T27 |
| R-16 | T10・T17 | T28 |
| R-17 | T09・T10 | T28 |
| R-18 | T13・T20 | T28 |
| R-19 | T21・T22 | T28 |
| R-20 | T18 | T29 |
| R-21 | T09・T10・T19 | T29 |
| R-22 | T10 | T29 |
| R-23 | T10・T17 | T29 |
| R-24 | T06・T19 | T29 |
| R-25 | T06・T07・T08 | T30 |
| R-26 | T09・T19・T20・T22・T32 | T30 |
| R-27 | T15・T21・T22 | T31 |
| R-28 | T16・T17 | T31 |
| **NFR-1** | T06（純 Python 類似度が支配項でない）・T22（起動時ロード） | **なし（意図的）**。必要時に負荷テストで測定（design.md §8） |
| **NFR-2** | T16・T22（専用 `ThreadPoolExecutor(max_workers=1)`） | **なし（意図的）**。code-reviewer が担保（design.md §8） |
| C1（prefix 規約） | T11・T17・T21・T32 | — |
| C2（実データ／実モデル無しでテスト完走） | T03・T12・T21・T33 | — |
| C3（domain 非依存） | T04〜T10（G-arch で機械検証） | — |
| G1（用語追加） | T10（`RecommendationCandidates` を集約ルートとして実装） | — |
| G2（503/504） | T15 | T27〜T31 |
| G3（`document_prefix` は来歴ログのみ） | T19 | — |
| G4（`max_workers=1` の縮退受容） | T16・T17・T22 | T31 |
| G5（`sqlalchemy`・`db.py` を残す） | 変更しない（**タスク無し**が正しい状態） | — |
| G6（10,000文字の粗い上限） | T14・T15 | — |

**確認: R-1〜R-28 ＋ NFR-1・NFR-2 の30件すべてにタスクが割り当たっている。欠番・重複なし。**

---

## 5. 人間ゲート向けの論点・リスク

> **決定はこの節に追記して記録する。**

### 5.1 実装前に決めてほしい論点

| # | 論点 | 背景 | 選択肢 | 起草時の推奨 |
| --- | --- | --- | --- | --- |
| **O1** | **キャラクター台帳ファイルの不在・パース不能に対応する `ErrorCode` が design.md §5.5 に無い** | §5.5 の表は `EMBEDDING_INDEX_UNAVAILABLE`（=「ファイル不在・パース不能」）を持つが、名前が**埋め込みインデックス側**を指している。台帳 JSON が壊れているケースのコードが未定義 | (a) `EMBEDDING_INDEX_UNAVAILABLE` を流用（表の意味を「候補データファイル全般」に読み替え） (b) `CHARACTER_CATALOG_UNAVAILABLE` を新設し §5.5 の表に1行追加 | **(b)**。名前が実態を表し、運用時の切り分けが早い。**design.md への1行追記で済む軽微な補完**であり、要件（R-x）の追加ではない。仕様変更ではないので specify への差し戻しは不要 |
| **O2** | **推論用 `ThreadPoolExecutor` の所有者をどこにするか** | design.md §7.3 のコード片は `adapters/api/recommendations.py` の中に `inference_pool` が現れるが、生成・破棄のライフサイクルは lifespan（composition root）が持つのが自然 | (a) composition root が生成し、供給点経由で adapters が受け取る (b) adapters のモジュールレベルで生成する | **(a)**。(b) は import 時に副作用が走り、テストごとのプール差し替えが困難になる。**design.md §7.3 の記述の明確化**であって方式変更ではない |
| **O3** | **シナリオ中の類似度の値（0.90／0.4213／0.83421 等）を、テストでどの許容誤差で比較するか** | コサイン類似度を目標値ちょうどにする埋め込みは平方根が絡むため、`float` で厳密一致させられない。一方 R-7 は「丸めを行わない」を要求する | (a) 相対許容誤差 `1e-9` で比較（`math.isclose(rel_tol=1e-9)`） (b) `1e-6` 等の緩い許容 (c) 値を厳密一致させられるようベクトルを整数比で構成する | **(a)**。`1e-9` は「丸め・0〜100 変換をしていない」ことを十分に保証しつつ、構成上の誤差を吸収する。**同値タイ（R-3）だけは厳密一致が必要**なので、同一ベクトルを2識別子に割り当てて構成する（T23） |
| **O4** | **R-19「ロード回数は1回」の観測点** | フェイク `Embedder` を注入するとそもそもモデルのロードが起きず、シナリオが空回りする | (a) `sentence_transformers.SentenceTransformer` をモンキーパッチし、**構築回数**を数える（`RuriEmbedder` は本物を使う） (b) `Embedder` ポートに `load()` を持たせ、フェイクで回数を数える | **(a)**。(b) はロードという infrastructure の関心事をポートに漏らす（C1/C3 の趣旨に反する）。(a) なら実モデル無しで R-19 を検証できる（C2 を満たす） |
| **O5** | **T03（torch extra 追加）の CI への影響を確認したいか** | extra を既定から外しても、`uv.lock` にはエントリが載る。CI の `uv sync` が想定どおり torch を落とさないことは実際に回すまで断言できない | (a) T03 完了時に CI を1回空回しして確認する (b) T34 の仕上げでまとめて確認する | **(a)**。ここで壊れると以降の全タスクの G-test が重くなる（数GBのダウンロード）。**最初に潰す** |

### 5.2 順序・依存に関するリスク

| # | リスク | 影響 | 緩和 |
| --- | --- | --- | --- |
| **KT1** | **シナリオが Phase 6 に集中する**（38件中37件） | Phase 5 まで「受け入れ基準が1件も緑でない」状態が続き、進捗が見えにくい。手戻りが Phase 6 で一気に露見する恐れ | T22 のウォーキングスケルトンを**早期に**通し、縦の経路を先に開通させる。Phase 1〜4 の各タスクは**単体テストで振る舞いを固定**しており、Phase 6 で新たに実装が必要になる量は小さい見込み。T23〜T31 は独立なので並行に進められる |
| **KT2** | **ステップ定義ファイルの競合** | T23〜T31 を並行に進めると、同じ日本語ステップを複数モジュールが定義して衝突する | 共通ステップ（「14人の…読み込まれている」「好み入力「…」で推薦を要求する」「推薦一覧が返る」）は **T22 で `conftest.py` に置く**。Rule 固有のステップだけを各タスクのモジュールに置く |
| **KT3** | **T12（テストダブル・ビルダー）が全 Phase の隠れたボトルネック** | ここの設計が悪いと T23〜T31 の全タスクが引きずられる | T12 に**ビルダー自身の自己テスト**を課す（生成した埋め込みの `cosine_similarity` が目標値に一致すること）。O3 の許容誤差方針を T12 の時点で確定させる |
| **KT4** | **T10（`assemble`）が G-cx（xenon B）を超える** | 検証6件を1メソッドに書くと分岐が増える | design.md §4 のとおり**検証を private メソッドへ分解**することを T10 の完了条件に含めている。超えたら分解を優先し、検証の順序（§3.4 の表）は変えない |
| **KT5** | **T33（実モデル契約テスト）が最後まで回らない** | K1（`ruri-v3-pt-30m` 取り違え）・K2（prefix 規約）の**最終確認が遅れる** | T17・T21・T32 の単体テストで**モデル識別子と prefix 文字列を先に固定**しており、実モデル無しでも取り違えは検出できる。T33 は「実際に 256 次元が返る」ことの確認に絞る |
| **KT6** | **`asyncio.wait_for` は下層スレッドを止められない**（design.md K6・G4 で受容済み） | T31 のタイムアウトテストで、裏の推論が走り続けてテスト間に干渉しうる | テストの `FakeEmbedder` の遅延を**短く**（0.2〜0.5秒程度）し、タイムアウト設定値も短く注入する。テストごとにエグゼキュータを作り直す |

### 5.3 ゲートでの決定（記録）

人間ゲートにて **O1〜O5 のすべてを起草時の推奨どおりに決定**した。

| # | 決定 | 実装への含意 |
| --- | --- | --- |
| **O1** | (b) `CHARACTER_CATALOG_UNAVAILABLE` を新設する | design.md §5.5 の写像表に **503** で追加**済み**（§6.3 の台帳ローダ行も分割済み）。**新 EARS 要件ではなく、R-20〜R-23 を実装するための補助コード**。T04 で定義する `ErrorCode` は **14個**（下記の訂正を参照） |
| **O2** | (a) composition root が `ThreadPoolExecutor` を所有する | design.md §7.3 に注記**済み**。`app/main.py` が lifespan で生成・破棄し、adapters は供給点（DI）で受け取るだけ。モジュールレベルで生成しない（T16・T22） |
| **O3** | (a) 相対許容誤差 `1e-9`（`math.isclose(rel_tol=1e-9)`） | T12 のビルダー設計時点でこの方針を確定させる（KT3）。**同値タイ（R-3）だけは同一ベクトルを2識別子に割り当てて厳密一致**させる（T23） |
| **O4** | (a) `SentenceTransformer` の構築回数を数える | `Embedder` ポートに `load()` を足さない（ロードは infrastructure の関心事であり、ポートに漏らすと C1/C3 の趣旨に反する）。実モデル無しで R-19 を検証できる（C2） |
| **O5** | (a) T03 完了時に CI を1回空回しする | torch の extra が既定の `uv sync` で落ちてこないことを**最初に確認**する。ここで壊れると以降の全タスクのテストが数GBのダウンロードを伴い重くなる |

#### O1 に伴う訂正

- **T04 の記述**: 「design.md §5.5 の**13コード**」→ **14コード**。`CHARACTER_CATALOG_UNAVAILABLE` が加わったため。
  実装時は **design.md §5.5 の表を正**とし、コード数を数え直してから定義すること。

### 5.3.1 design.md との齟齬・plan への差し戻し

**plan（design.md）への差し戻しは不要。** 起草時に挙げた O1・O2 の追記は
**design.md 側で反映済み**（人間が `Draft` に戻して追記し、再承認した）。

**specify（requirements.md / acceptance.feature）への差し戻しも不要。**
38シナリオはすべて既存のまま実装タスクへ写像でき、新規シナリオ・新規要件を必要とする穴は無い。
O1 で追加した `ErrorCode` は既存要件の実装上の補助であり、要件を増やしていない。

### 5.4 スコープ外として記録に残す事項

- **CLAUDE.md の人数記述が古い**: 冒頭に「765プロ14人＋プロデューサーの計15人」とあるが、
  `ubiquitous-language`・requirements.md・design.md は **アイドル13人＋プロデューサー1人＝14人**で確定している
  （`specs/design-summary.md` は訂正済み）。**本 feature のタスクには含めない**が、
  CLAUDE.md の更新を別途行うのが望ましい。
- **G5 の決定どおり `sqlalchemy` 依存と `infrastructure/db.py` は残す**。本 feature では
  `check_no_raw_sql.sh`・import-linter 契約・pre-commit に手を入れない（**タスクを作らないことが正しい状態**）。
- **K3（台帳編集後の埋め込み再生成漏れ）**は R-16 では検出できない。
  台帳のハッシュ照合は新要件になるため本 feature のスコープ外（specify 案件）。
  T32 が `generated_at` を記録し T19 が起動時ログに出すところまでが本 feature の担保。
