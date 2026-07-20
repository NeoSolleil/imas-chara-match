# 好み推薦（Preference Recommendation）（Design）

Status: Approved

入力: `specs/0001-preference-recommendation/requirements.md`（Status: Approved）
受け入れ基準: `specs/0001-preference-recommendation/acceptance.feature`（38シナリオ・全て `@backend`）
背景: `specs/0001-preference-recommendation/discovery.md`（Status: Approved）
スタック: `.claude/profiles/python-fastapi/profile.yml`（active プロファイル）

---

## 1. 概要

好み入力（`preference`）1件を受け取り、事前計算済みの埋め込みインデックス（`embedding_index`）との
コサイン類似度（`similarity`）で全14件の `character` を降順に並べた推薦（`recommendation`）を返す
API を設計する。

本 feature は **backend の API まで**（UI・`@e2e` は無い）。DB は使わず、
キャラクター台帳と `embedding_index` を**ファイル**で読み取り専用に保持する。

### 対象 EARS 要件

- 機能要件: **R-1 〜 R-28**（全28件）
- 非機能要件: **NFR-1**（p95 1000ms）・**NFR-2**（並行実行時の同一結果）
- 設計制約: **C1**（prefix 規約）・**C2**（実データ／実モデル無しでテスト完走）・**C3**（domain 非依存）

全30件の設計要素への対応は §8 のトレーサビリティ表で示す。

### 設計の中心的な判断（要約）

| # | 判断 | 理由 |
| --- | --- | --- |
| D1 | **コサイン類似度の計算は domain に置き、標準ライブラリのみで実装する** | §4.1 |
| D2 | **domain の `Character` は `profile_text` を持たない**（フィールドが存在しない） | R-14/R-15 を型の構造で保証（§3.2） |
| D3 | **`embedding_index` は単一 JSON ファイル**（npy を使わず numpy 依存を持たない） | §6.2 |
| D4 | データ不備の判定（R-16〜R-24）は **domain の集約ファクトリ1箇所**に集約する | §3.4 |
| D5 | 推論は**専用スレッドプール（1ワーカー）**へ退避し、`asyncio.wait_for` でタイムアウトする | NFR-2・R-28（§7） |
| D6 | prefix は **infrastructure のみ**が知る。ポートのメソッド名が役割（クエリ／文書）を表す | C1（§7.1） |

---

## 2. 埋め込みモデルの確定事項

> **本節は配布元（Hugging Face モデルカード・`modules.json`）で確認済みの一次情報である。
> 二次情報には誤りが流通しているため、実装時は必ず本節を正とすること。**

| 項目 | 値 |
| --- | --- |
| モデル識別子 | **`cl-nagoya/ruri-v3-30m`** |
| 埋め込み次元 | **256** |
| 最大トークン長 | 8192 |
| 重み | `model.safetensors` 147MB |
| ライセンス | Apache-2.0 |
| 依存 | `sentence-transformers` ＋ `transformers>=4.48.0` |

### 2.1 取り違え注意（実装前に必ず読む）

1. **`cl-nagoya/ruri-v3-pt-30m` を使ってはならない。**
   これは**未ファインチューニングの事前学習（pt = pre-trained）版**で、文埋め込みの品質が異なる。
   ID が `ruri-v3-30m` と酷似しており取り違え事故が起きやすい。
   設定値のデフォルトとテストで**モデル識別子の完全一致**を確認すること（R-16 の検証がこの事故も捕捉する）。

2. **prefix は Ruri v3 の「1+3 prefix scheme」に従う。**
   Web で流通している `"クエリ: "` / `"文章: "` は **v1/v2 の規約であり v3 では誤り**。
   本 feature では以下を用いる（人間の決定）。**末尾の半角スペースまでが prefix の一部**である。

   | 対象 | prefix |
   | --- | --- |
   | 好み入力（`preference`） | `"検索クエリ: "` |
   | プロフィール文（`profile_text`） | `"検索文書: "` |

3. **出力ベクトルは自動では正規化されない。**
   `modules.json` は Transformer → Pooling のみで `Normalize` モジュールを含まない。
   モデルカードの "Cosine Similarity" 表記は `model.similarity()` の話であり、
   `encode()` の生出力は単位長ではない。
   → **本設計では `normalize_embeddings=True` を明示**して埋め込みを生成・保存する。
   理由: (a) 保存済みベクトルが単位長であることを前提にできるとデータ検証が単純になる、
   (b) 実行時の数値誤差が減り R-25/R-26（再現性）に有利、
   (c) それでも **domain 側はノルムで割る完全なコサイン式を実装する**（正規化を前提にしない）ため、
   万一非正規化のベクトルが混入しても結果は正しく、ノルム0は R-24 として検出される。

4. **`flash-attn` は入れない。** GPU 用の optional 依存であり、CPU 運用ではビルド失敗の原因になる。
   `torch` は **CPU ビルドを明示指定**してダウンロード量を抑える（§9.1）。

---

## 3. ドメインモデル（DDD）

### 3.1 境界づけられたコンテキスト

単一コンテキスト **「好み推薦」**。外部システム連携は無い。
埋め込みモデルはこのコンテキストの**外**にあり、`embedder` ポートで隔離する（C2・C3）。

### 3.2 値オブジェクトとエンティティ

すべて `@dataclass(frozen=True)`。**標準ライブラリのみ**（`dataclasses` / `enum` / `math`）。

| 概念 | 種別 | 構成 | 不変条件（守る場所） |
| --- | --- | --- | --- |
| `CharacterId` | 値オブジェクト | `value: str` | 空文字でない。比較・整列に用いる（R-3 のタイブレーク鍵） |
| `CharacterKind` | 値オブジェクト（`StrEnum`） | `IDOL` / `PRODUCER` | 2値のみ |
| `Character` | エンティティ | `id`・`display_name`・`kind` | `display_name` が空でない。**`profile_text` フィールドを持たない**（D2） |
| `Preference` | 値オブジェクト | `value: str`（正規化後） | 1文字以上200文字以下。生成は `Preference.from_raw()` のみ（§3.3） |
| `Embedding` | 値オブジェクト | `values: tuple[float, ...]` | 次元 ≥ 1、**ノルムが有限かつ > 0**（R-24・§3.6）。`__repr__` は値を出さない（§3.5） |
| `Similarity` | 値オブジェクト | `value: float` | **-1 ≤ value ≤ 1**（R-7）。範囲外は §3.6 の規則で処理 |
| `Rank` | 値オブジェクト | `value: int` | 1 以上 |
| `EmbeddingIndex` | 値オブジェクト（集合） | `model_id: str`・`dimension: int`・`entries: tuple[tuple[CharacterId, Embedding], ...]` | 1件以上（R-21）／全 `Embedding` が同一次元（R-17）／`CharacterId` が重複しない／**`CharacterId` の昇順で保持**（R-26 の決定性） |
| `RecommendationItem` | 値オブジェクト | `character_id`・`display_name`・`rank`・`similarity`・`character_kind` の**5項目のみ**（R-5） | すべて必須 |
| `Recommendation` | 値オブジェクト（順序付き集合） | `items: tuple[RecommendationItem, ...]` | **`similarity` 降順・同値は `character_id` 昇順で整列済み**（R-2/R-3）／`rank` が 1 から連番（R-6）／`character_id` が重複しない（R-4） |
| `RecommendationCandidates` | **集約ルート** | `characters`・`embedding_index` | §3.4 |

### 3.3 `Preference` の正規化と検証（R-8〜R-11）

`Preference.from_raw(raw: str) -> Preference` が唯一の生成口。手順は以下の固定順序。

1. **Unicode 正規化**: NFKC。
2. **ゼロ幅・制御文字の除去**: Unicode カテゴリ `Cc`（制御）・`Cf`（書式・ZWSP/ZWNJ/ZWJ/BOM を含む）を除去。
   ただし改行・タブは次段の空白除去に委ねるため、ここでは空白へ畳んでよい。
3. **前後の空白除去**: `str.strip()` を**引数なし**で呼ぶ（既定＝`str.isspace()` が真の全文字が対象）。
   全角スペース U+3000・NBSP U+00A0 に加え、**U+2028（行区切り）・U+2029（段落区切り）・U+1680（オガム空白）**も除去される。
   **除去対象を明示列挙してはならない**: 列挙は既定の**真部分集合**にしかならず、
   漏れた空白類だけで構成された好み入力が R-8 をすり抜けるためである。
4. **判定**:
   - 0文字 → `DomainError(PREFERENCE_EMPTY)`（R-8）
   - 201文字以上 → `DomainError(PREFERENCE_TOO_LONG)`（R-9）
   - 1〜200文字 → 受理（R-10）

**文字数は正規化後の Python 文字数（コードポイント数）で数える。** トークン数ではない
（domain にトークナイザ依存を入れない／境界値テストを書きやすくする、という discovery の決定に従う）。

R-11 の「同一の正規化結果 → 同一の推薦」は、**`Preference` が等価なら以降の処理が完全に同一**
であることから従う（`embedder` に渡すのは `Preference.value` のみ）。

> **R-9 の「推論の前に」は実行順序で保証する。**
> ユースケースは `Preference.from_raw()` を**最初**に呼び、成功して初めて `embedder` を呼ぶ（§5.3）。

### 3.4 集約ルート `RecommendationCandidates`（一貫性境界）

**なぜ1つの集約にするか**: R-16〜R-24 は「キャラクター台帳」と「`embedding_index`」の
**2つのデータにまたがる整合性**である。片方だけ正しくても推薦は成立しない。
両者を1つの一貫性境界に閉じ込め、**組み立て時に全検証を通す**ことで、
「不正な候補集合というオブジェクトがそもそも存在しない」状態を作る。

```
RecommendationCandidates.assemble(
    characters, embedding_index,
    expected_model_id, expected_dimension, expected_character_count,
) -> RecommendationCandidates          # 失敗時は DomainError を送出
```

検証順序（**先に失敗するものほど上**。R-17 の「類似度の計算は1件も行われていない」は、
このファクトリが `recommend()` より前に必ず走ることで保証される）:

| 順 | 検証 | 失敗時の `ErrorCode` | 要件 |
| --- | --- | --- | --- |
| 1 | `embedding_index` が0件でない | `EMBEDDING_INDEX_EMPTY` | R-21 |
| 2 | `embedding_index.model_id` が設定値と一致 | `EMBEDDING_MODEL_ID_MISMATCH` | R-16 |
| 3 | 全 `Embedding` の次元が `expected_dimension` に一致し混在しない | `EMBEDDING_DIMENSION_MISMATCH` | R-17 |
| 4 | `Embedding` のノルムが有限かつ0でない（`Embedding` の不変条件・§3.2） | `EMBEDDING_ZERO_NORM` | R-24 |
| 5 | 台帳の `CharacterId` 集合と `embedding_index` の識別子集合が一致 | `CHARACTER_ID_SET_MISMATCH` | R-22 |
| 6 | 件数が `expected_character_count`（=14）に一致 | `CHARACTER_COUNT_MISMATCH` | R-23 |

> 4 は `Embedding` の `__post_init__` が担うため、正確にはインデックスのパース時点で送出される。
> ファクトリはそれを再検証しない（不変条件は型が守る）。

推薦の実行:

```
RecommendationCandidates.recommend(preference_embedding: Embedding) -> Recommendation
```

1. `preference_embedding` の次元が `expected_dimension` と一致することを確認
   （不一致は `EMBEDDING_DIMENSION_MISMATCH`）。
2. `embedding_index` を **`CharacterId` 昇順**で走査し、各 `Embedding` とのコサイン類似度を計算。
3. `Recommendation.from_scored()` に渡す（整列とランク付けはそこが責任を持つ）。

### 3.5 `Recommendation` の「整列済み」不変条件をどこで守るか（R-2・R-3・R-6）

**「整列してから渡す」のではなく、「整列は生成側の責務」にする。**

- `Recommendation.__init__` は直接呼ばない（プライベート扱い）。生成口は
  `Recommendation.from_scored(scored: Iterable[tuple[Character, Similarity]]) -> Recommendation` のみ。
- `from_scored` が **`key=(-similarity, character_id)` で整列**し、
  先頭から `Rank(1), Rank(2), ...` を振って `RecommendationItem` を組み立てる。
- `__post_init__` が事後条件として再検証する（単調非増加・同値時の識別子昇順・rank 連番・識別子の一意性）。
  **生成経路が1つ・整列がその中・事後条件で二重確認**、の三重で不変条件を守る。

整列の決定性（R-25/R-26）:
- `-similarity` と `character_id` の**2キー全順序**なので、同値タイでも一意に決まる。
  Python の `sorted` は安定ソートだが、**入力順に依存しない**キー設計にしてある点が要。
- 入力順自体も `EmbeddingIndex` が `CharacterId` 昇順で保持するため固定される
  （ファイル中の並びやプロセス再起動に左右されない → R-26）。

### 3.6 `Similarity` の値域（R-7・R-13）

- 値域は **-1 〜 1**（`__post_init__` で検証）。
- **丸め・正規化（0〜100 変換等）を一切行わない**。API まで `float` の生値で運ぶ（R-7）。
- 負値もそのまま保持し、除外も閾値判定もしない（R-13）。
- **浮動小数点の丸め誤差への対処**: 単位長ベクトル同士でも `1.0000000000000002` が出うる。
  `|value| <= 1 + 1e-9` の範囲は **`-1.0` / `1.0` にクランプ**し、それを超えたら
  `DomainError(SIMILARITY_OUT_OF_RANGE)` を送出する（計算式のバグの検出口を残す）。
  クランプは数値ノイズの補正であって仕様の変更ではない（R-7 の「丸めを行わない」は
  有効値の精度を落とさないことを指し、値域外への逸脱の補正とは別）。

> **非有限値の埋め込みは、この節に到達させない。**
> `NaN` はノルム0のガード（`norm <= 0.0`）を素通りするため（`nan <= 0.0` は偽）、
> そのまま計算すると値域外として `SIMILARITY_OUT_OF_RANGE`（**500**）になる。
> それは**候補データの不備（503・ゲート決定 G2）を計算バグとして報告する**ことに等しい。
> `SIMILARITY_OUT_OF_RANGE` を「計算式のバグ／到達しないはず」という位置づけのまま保つため、
> 非有限値は**入口（§6.3 のローダ）と型（`Embedding` の不変条件・§3.2）の二重**で排除する。

### 3.7 非公開データを型で締め出す（R-14・R-15）

| 手段 | 内容 |
| --- | --- |
| **フィールドが無い** | domain の `Character` に `profile_text` フィールドが存在しない。`RecommendationItem` も5項目のみ。**存在しないものは漏れない**（D2） |
| **`__repr__` の封印** | `Embedding` は `@dataclass(frozen=True, repr=False)` とし、`__repr__` を `Embedding(dimension=256)` に固定する。ログ・例外の文字列化・pytest の assert 出力に**数値列が出る経路を塞ぐ** |
| **メッセージのテンプレート化** | `DomainError` のメッセージは `ErrorCode` ごとのテンプレートに**識別子・件数・次元だけ**を差し込む。任意のデータを文字列連結しない（§5.4） |
| **原文の寿命を切る** | `profile_text` は infrastructure のローダ内でのみ生存し、検証（R-20）後に破棄される。domain・application・adapters には到達しない。**加えて、失敗を送出する時点で例外連鎖（`__cause__`/`__context__`）と `__traceback__` を断つ**（ローダは `DomainError` を `except` ブロックの**外**で送出し、保持側は `with_traceback(None)` を掛ける）。理由: `json.JSONDecodeError` は `.doc` に**パース対象の文字列全体**（＝台帳の全 `profile_text`）を保持しており、連鎖・トレースバックを1つでも残すと、起動時に保持される `DomainError`（§7.2）を通じて原文が**プロセス寿命ぶん到達可能**になる。`raise ... from None` では足りない（`__cause__` は消えるが `__context__` は残る） |

### 3.8 ドメインイベント

**本 feature では定義しない。** 読み取り専用・副作用なしのクエリ処理であり、
状態遷移も他コンテキストへの通知も無い。イベントを置くと不要な間接層になる。

---

## 4. レイヤ配置

実パスは `profile.yml` の `layers` に従う。

```
backend/app/
├── domain/                  # 最内・依存ゼロ（標準ライブラリのみ）
│   ├── errors.py            # ErrorCode（StrEnum）・DomainError
│   ├── character.py         # CharacterId・CharacterKind・Character
│   ├── preference.py        # Preference（正規化＋検証）
│   ├── embedding.py         # Embedding・Similarity・cosine_similarity()
│   ├── embedding_index.py   # EmbeddingIndex
│   ├── recommendation.py    # Rank・RecommendationItem・Recommendation
│   └── candidates.py        # RecommendationCandidates（集約ルート）
├── application/             # domain のみに依存。FW・Pydantic 不可
│   ├── embedder.py                # Embedder（Protocol）
│   ├── candidates_provider.py     # CandidatesProvider（Protocol）
│   └── recommend_characters.py    # RecommendCharactersUseCase
├── adapters/
│   ├── schemas/recommendation.py  # Pydantic v2 DTO（Request/Response/Error）
│   └── api/
│       ├── recommendations.py     # ルーター（薄い）＋ ErrorCode→HTTP 写像表
│       └── error_handling.py      # DomainError / RequestValidationError ハンドラ
├── infrastructure/
│   ├── _json_reading.py              # 2ローダ共有の JSON 読み取り部品（ErrorCode の出し分けは呼び出し側）
│   ├── config.py                     # pydantic-settings
│   ├── character_catalog_file.py     # 台帳 JSON ローダ（R-20 の検証・profile_text 破棄）
│   ├── embedding_index_file.py       # embedding_index JSON ローダ
│   ├── ruri_embedder.py              # Embedder の具象（sentence-transformers・prefix 適用）
│   └── startup_candidates_provider.py # 起動時1回の組み立て結果を保持
└── main.py                  # composition root（lifespan・結線・例外ハンドラ登録）
```

各モジュールは **200行以内**を目安とし、xenon `--max-absolute B` に収まる粒度に分けてある
（最も分岐が多い `RecommendationCandidates.assemble` は、検証6件を private メソッドへ分解して B 以内に保つ）。

**scripts（アプリ本体の外）**

```
backend/scripts/build_embedding_index.py   # 埋め込み生成スクリプト（公開してよい。§6.4）
```

### 4.1 コサイン類似度をどこに置くか — **domain に置く**（D1）

**決定: `backend/app/domain/embedding.py` に、標準ライブラリのみで実装する。numpy を使わない。**

理由:

1. **`similarity` はビジネス語彙そのもの。** 用語集に定義があり、R-2/R-3/R-7/R-13/R-24 という
   複数の受け入れ要件が「その値と並び」を直接規定している。ビジネスルールの中核を
   外側の層に置くと、domain が空洞になり、テストが infrastructure 経由になる。
2. **C3（domain 非依存）を満たす。** `numpy` は禁止 import 一覧には無いが、
   「domain は標準ライブラリのみ」というアーキ規約に従うと持ち込めない。
3. **性能上の問題が無い。** 256次元 × 14件 = **1リクエストあたり 3,584 回の積和**。
   純 Python でも実測レンジは数百マイクロ秒であり、NFR-1（p95 1000ms）に対して無視できる。
   支配項は埋め込み推論（10〜数十ms）であって類似度計算ではない。
   **候補が14件で固定・近似最近傍を使わない**という discovery の決定が、この選択を安全にしている。
4. **決定性（R-25/R-26）に有利。** 純 Python の逐次加算は加算順序が固定で、
   同一入力に対しビット単位で同一の結果を返す。numpy は BLAS の実装・スレッド数・SIMD 幅で
   加算順序が変わりうるため、環境をまたいだ再現性の議論が増える。

実装形:

```
cosine_similarity(a: Embedding, b: Embedding) -> Similarity
```

- 次元不一致は `DomainError(EMBEDDING_DIMENSION_MISMATCH)`。
- ノルム0は `Embedding` の不変条件で構築時に排除済みのため、**この関数の中で0除算は起こりえない**（R-24）。
  防御的に `norm == 0.0` の再チェックも置くが、到達不能である旨をコメントで示す。
- 総和は `math.fsum` ではなく**単純な逐次加算**を用いる（`fsum` は正確だが、
  「同一入力→同一出力」に必要なのは正確さではなく順序の固定であり、逐次加算で足りる）。

> **将来の見直し条件**: 候補が数千件規模に増える／複数の好み入力をバッチ処理する、
> のいずれかが起きた時点で、domain にポート（`SimilarityCalculator`）を切って
> numpy 実装を infrastructure に置く形へ移行する。現時点では YAGNI。

### 4.2 依存方向

```
main.py ──▶ infrastructure ──▶ adapters ──▶ application ──▶ domain
   （結線のみ・レイヤ契約の外）                                （何にも依存しない）
```

- `adapters/api` は **application の抽象と schemas だけ**を import する（`infrastructure` を知らない）。
- 具象の供給点 `get_*_usecase()` を `adapters/api` に置き、結線は `main.py` の `dependency_overrides`。
- 機械検証は `uv run lint-imports`（既存の layers ＋ forbidden 契約がそのまま効く。追加契約は不要）。

---

## 5. API 契約

### 5.1 エンドポイント

| メソッド | パス | 用途 |
| --- | --- | --- |
| `POST` | `/api/recommendations` | 好み入力1件に対する推薦を返す |

**`GET` ＋クエリ文字列にしない理由**: 好み入力は個人の嗜好を含むユーザー生成テキストであり、
URL に載せるとアクセスログ・リファラ・プロキシに残る。
discovery で「好み入力のログ保存ポリシーは対象外（＝残さない前提）」と決めた方針と整合させ、
**リクエストボディに載せる**。

### 5.2 リクエスト DTO（`adapters/schemas/recommendation.py`）

```
RecommendRequest:
    preference: str        # 生の文字列。正規化・長さ検証は domain が行う
    model_config = ConfigDict(extra="forbid")
```

**Pydantic に `max_length=200` を付けない。** 理由:
R-11 の正規化（前後空白・ゼロ幅文字の除去）を**行った後**に数えないと、
「200文字＋末尾改行」が誤って拒否される。文字数判定は `Preference.from_raw` の1箇所に集約する。

ただし DoS 対策として **`max_length=10_000`** の粗い上限のみ置く。
これに引っかかった場合は Pydantic の `RequestValidationError` になるが、
§5.5 のハンドラで**同一のエラー形式**に写像するため、呼び出し側から見た形は変わらない。

### 5.3 レスポンス DTO（200）

```
RecommendationItemResponse:            # ちょうど5項目（R-5）
    character_id: str
    display_name: str
    rank: int
    similarity: float
    character_kind: Literal["idol", "producer"]

RecommendationResponse:
    items: list[RecommendationItemResponse]     # 14件・rank 昇順
```

**R-14 をスキーマの構造で保証する**（3重）:

1. domain の `RecommendationItem` に `profile_text` / `embedding` の**フィールドが存在しない**（§3.7）。
   変換元に無いのだから、変換先に現れる経路が無い。
2. `RecommendationItemResponse` は上記5項目を明示宣言し、
   FastAPI の `response_model` がそれ以外を**シリアライズ対象から除外**する。
3. `similarity` は `float` 型で宣言する。ベクトルを表せる `list[float]` 型のフィールドが
   レスポンススキーマのどこにも存在しない。

**`similarity` の JSON 表現**: `float` をそのまま出す。丸めない（R-7）。
Python の `float` → JSON は `repr` 相当で往復精度が保たれるため、
`0.4213` を計算した結果は `0.4213` として出る。

レスポンス例（値は説明用）:

```json
{
  "items": [
    {"character_id": "char-a", "display_name": "…", "rank": 1,
     "similarity": 0.4213, "character_kind": "idol"},
    {"character_id": "char-b", "display_name": "…", "rank": 2,
     "similarity": -0.0187, "character_kind": "producer"}
  ]
}
```

### 5.4 エラー形式

**全ての失敗が同一の形**を取る（トップレベル・フラット）。

```json
{ "code": "PREFERENCE_TOO_LONG", "message": "preference must be at most 200 characters" }
```

- `code` は domain の `ErrorCode`（`StrEnum`）の値。**安定した内部エラーコード**として
  ログと API の両方から同じ語で追跡できる。
- `message` は **`ErrorCode` ごとの固定テンプレート**に、識別子・件数・次元などの
  **安全な値だけ**を差し込んで生成する。任意のデータ・例外文字列・パスを連結しない（R-15・R-27）。
- FastAPI の `HTTPException` は `detail` でラップするため使わず、
  **`DomainError` 専用の例外ハンドラ**（§5.5）で `JSONResponse` を直接返す。
  エラー本文の生成箇所を1つに絞ることが、R-15/R-27 の「漏らさない」の実効的な担保になる。

### 5.5 `ErrorCode` → HTTP ステータス写像表

`adapters/api/recommendations.py` に表として置き、本設計と一致させる。

| `ErrorCode` | HTTP | 意味 | 要件 |
| --- | --- | --- | --- |
| `PREFERENCE_EMPTY` | **422** | 正規化後に0文字 | R-8 |
| `PREFERENCE_TOO_LONG` | **422** | 正規化後に201文字以上 | R-9 |
| `EMBEDDING_MODEL_ID_MISMATCH` | **503** | 保存済み埋め込みのモデル識別子が設定と不一致 | R-16 |
| `EMBEDDING_DIMENSION_MISMATCH` | **503** | 次元不一致・混在 | R-17 |
| `EMBEDDING_ZERO_NORM` | **503** | ノルム0、または非有限値（`NaN`/`Infinity`）を含む埋め込み（§3.6） | R-24 |
| `EMBEDDING_INDEX_EMPTY` | **503** | 埋め込み0件 | R-21 |
| `EMBEDDING_INDEX_UNAVAILABLE` | **503** | **埋め込みインデックス**ファイルの不在・パース不能 | R-21 |
| `CHARACTER_CATALOG_UNAVAILABLE` | **503** | **キャラクター台帳**ファイルの不在・パース不能 | （補助・下記） |
| `CHARACTER_ID_SET_MISMATCH` | **503** | 台帳と埋め込みの識別子集合が不一致 | R-22 |
| `CHARACTER_COUNT_MISMATCH` | **503** | 件数が14でない | R-23 |
| `CHARACTER_PROFILE_TEXT_EMPTY` | **503** | プロフィール文が空のキャラクターがある | R-20 |
| `EMBEDDING_MODEL_UNAVAILABLE` | **503** | 埋め込みモデルの初期化に失敗 | R-27 |
| `EMBEDDER_TIMEOUT` | **504** | 推論がタイムアウト時間を超過 | R-28 |
| `SIMILARITY_OUT_OF_RANGE` | **500** | 計算バグ（到達しないはず） | §3.6 |
| （未登録の `ErrorCode`） | **500** | 写像漏れは 500。表の網羅性はテストで検証する | — |

> **`CHARACTER_CATALOG_UNAVAILABLE` の位置づけと、埋め込み側コードとの役割分担**
> （tasks.md 論点 **O1** の決定: **(b) 新設する**）
>
> 候補集合は**キャラクター台帳**と**埋め込みインデックス**という**2つのファイル**から組み立てる（§3.4）。
> 障害時にどちらのファイルが原因かを運用で即座に切り分けられるよう、**ファイルごとに別のコード**を割り当てる。
>
> | コード | 対象ファイル | 何を表すか |
> | --- | --- | --- |
> | `CHARACTER_CATALOG_UNAVAILABLE` | `characters.json`（**台帳側**） | ファイルが**読めない・壊れている**（不在・JSON パース失敗・キー欠落・型不正・**非有限値**（`NaN`/`Infinity`）） |
> | `EMBEDDING_INDEX_UNAVAILABLE` | `embedding_index.json`（**インデックス側**） | 同上を**埋め込みインデックス側**について表す |
> | `EMBEDDING_INDEX_EMPTY` | `embedding_index.json`（**インデックス側**） | ファイルは読めたが**中身が0件**（R-21） |
>
> **対応する要件**: `CHARACTER_CATALOG_UNAVAILABLE` に対応する EARS 要件は**新設しない**。
> これは **R-20〜R-23（台帳側のデータ不備は失敗として返す）を実装するうえで必要な補助的エラーコード**であり、
> 「台帳の中身を検証する以前に、読み込み自体が失敗した」場合を表す。
> **新しい要件・シナリオではない**ため specify（requirements.md / acceptance.feature）への差し戻しは不要。
>
> **HTTP は 503**。台帳が読めない状態はリクエストではなくサーバ側の候補データの問題であり、
> ゲート決定 **G2**（データ不備・モデル障害は 503／§10）と同じ理由づけがそのまま当てはまる。

**なぜデータ不備が 503 か**: リクエスト自体は正しく、サーバ側の候補データ／モデルが
使用不能な状態にある。呼び出し側は入力を直しても解決できず、時間をおいた再試行が正しい振る舞いになる。
400 系だと「入力が悪い」と誤って伝わる。

**`CHARACTER_PROFILE_TEXT_EMPTY` のメッセージ**（R-15・R-20）:
不備のあるキャラクターを**識別子で**特定できる形にし、原文は一切含めない。

```
"profile_text is empty for character(s): char-b"
```

### 5.6 ログ方針（R-15）

- 標準 `logging` の構造化ログ（`extra=` にキー値）。domain 層にはロガーを置かない（純粋）。
- 記録するキーは **識別子・件数・次元・`ErrorCode`・処理時間** に限る。
- **`Embedding` / `profile_text` / 好み入力の本文をログに渡さない。**
  `Embedding` の `__repr__` 封印（§3.7）が、うっかり `%s` で埋め込んだ場合の最後の砦になる。
- デバッグレベルでも同じ（R-15 のシナリオが検証する）。ログ出力箇所は
  infrastructure と adapters に限定し、レビューで確認できる範囲に留める。

---

## 6. データモデル（DB を使わない）

**DB は使わない**（discovery の決定: 14件・読み取り専用）。
したがって SQLAlchemy モデル・マイグレーション・`check_no_raw_sql.sh` の対象は生じない
（既存の `infrastructure/db.py` は本 feature では使用しない）。

保存場所は `backend/data/`（**`.gitignore` に追加する**）。

### 6.1 キャラクター台帳 `backend/data/characters.json`

```json
{
  "schema_version": 1,
  "characters": [
    {
      "character_id": "char-a",
      "display_name": "…",
      "character_kind": "idol",
      "profile_text": "…（性格）…\n…（印象的なエピソード）…"
    }
  ]
}
```

- `character_id` は**安定した英小文字スネークケースの文字列**。
  R-3 のタイブレークがこの昇順に依存するため、**一度決めたら変更しない**。
- `profile_text` は「性格」と「印象的なエピソード」を**連結した1本の文字列**
  （discovery の決定: 2項目を連結して1ベクトル）。
- **このファイルは非公開**（`.gitignore`）。

### 6.2 埋め込みインデックス `backend/data/embedding_index.json`

```json
{
  "schema_version": 1,
  "embedding_model_id": "cl-nagoya/ruri-v3-30m",
  "dimension": 256,
  "normalized": true,
  "document_prefix": "検索文書: ",
  "generated_at": "2026-07-20T00:00:00Z",
  "embeddings": [
    { "character_id": "char-a", "vector": [0.0123, -0.0456, "…256個…"] }
  ]
}
```

**なぜ `.npy` ではなく JSON か（D3）**:

1. **numpy を実行時依存から外せる。** 14 × 256 = 3,584 個の float で **約 60〜80KB**。
   起動時に1回パースするだけで、性能上の問題は無い。domain が純 Python である方針とも一貫する。
2. **R-25/R-26（再現性）が保証しやすい。** Python の `float` は `repr` ⇄ `float()` が
   往復で完全一致するため、JSON 経由でもビット単位で同じ値が復元される。
   `json.dump` は既定で `repr` 相当の最短往復表現を出す。
3. **人が差分を読める。** 非公開データではあるが、生成スクリプトの検証や
   モデル差し替え時の調査で、テキストであることの価値が大きい。

> **`normalized` / `document_prefix` / `generated_at` は来歴（provenance）情報**であり、
> 実行時の失敗判定には使わない（R-16 が規定するのは `embedding_model_id` の照合のみ）。
> 起動時に構造化ログへ1回出力し、調査可能性だけ確保する。
> ハードな検証へ格上げするかは §9.2 の論点 G3。

### 6.3 各検証をどこで行うか（R-16〜R-24）

**方針: infrastructure は「読んで形にする」だけ。「正しいかを判定する」のは domain。**

| 検証 | 場所 | 備考 |
| --- | --- | --- |
| **台帳**のファイル不在・JSON パース失敗・キー欠落・型不正・非有限値（`NaN`/`Infinity`） | **infrastructure**（台帳ローダ） | `DomainError(CHARACTER_CATALOG_UNAVAILABLE)` に変換（§5.5）。**ファイルパスを message に含めない**（R-27 と同じ理由） |
| **`embedding_index`** のファイル不在・JSON パース失敗・キー欠落・型不正・非有限値（`NaN`/`Infinity`） | **infrastructure**（インデックスローダ） | `DomainError(EMBEDDING_INDEX_UNAVAILABLE)` に変換。**ファイルパスを message に含めない**（R-27 と同じ理由）。`json.loads` は裸の `NaN`/`Infinity` を既定で受理するため、ベクトル要素は `math.isfinite` で検査し、型不正と同じ 503 として**起動時に確定させる**（§3.6・G2） |
| `profile_text` が空（R-20） | **infrastructure**（台帳ローダ） | 空の `character_id` を集め、`DomainError(CHARACTER_PROFILE_TEXT_EMPTY)` を識別子付きで送出。原文は破棄 |
| ノルム0（R-24）・非有限値（§3.6） | **domain**（`Embedding.__post_init__`） | 型の不変条件。ローダが `Embedding(...)` を構築した瞬間に判明 |
| 次元の混在（R-17） | **domain**（`EmbeddingIndex` + `assemble`） | — |
| 0件（R-21） | **domain**（`assemble`） | — |
| モデル識別子不一致（R-16） | **domain**（`assemble`） | — |
| 識別子集合の不一致（R-22） | **domain**（`assemble`） | — |
| 件数14でない（R-23） | **domain**（`assemble`） | — |

**表の上2行**（ファイルの読み取り）で使う部品（JSON の形の検査・数値の有限性検査・失敗ログ）は
`infrastructure/_json_reading.py` に**1つだけ**置き、2つのローダが共有する（§4）。
逐語で複製すると片方にだけ検査を足したときに静かに drift するためである。
**どの `ErrorCode` で表明するかは呼び出し側の責務として残す**（台帳＝`CHARACTER_CATALOG_UNAVAILABLE`／
インデックス＝`EMBEDDING_INDEX_UNAVAILABLE`）。切り分けの単位はファイルであり、部品ではない。

これにより **R-16〜R-24 の判定ロジックは実ファイル無しで単体テストできる**（C2）。
infrastructure 側のテストは「壊れた JSON を読ませる」だけの薄いものに留まる。

### 6.4 埋め込み生成スクリプト `backend/scripts/build_embedding_index.py`

**公開してよいコード**（生成物である `embedding_index.json` と `characters.json` は非公開）。

```
characters.json を読む
  → 各 profile_text に "検索文書: " を前置（§2.1）
  → SentenceTransformer("cl-nagoya/ruri-v3-30m").encode(..., normalize_embeddings=True)
  → character_id 昇順に並べて embedding_index.json へ書き出す
```

- **`character_id` 昇順で書き出す**ことで、ファイル自体が決定的になる（R-26 の補強）。
- モデル識別子・次元・prefix・`normalized` をメタデータとして必ず記録する。
- 本スクリプトは `embedding` extra（§9.1）が入っている環境でのみ実行する。
  アプリ本体からは import されない（`app/` の外に置く）。

---

## 7. モデルのロードと実行方式

### 7.1 `Embedder` ポート（application）と具象（infrastructure）

```python
# app/application/embedder.py  ※ 抜粋（形の提示。実装は implement 段階）
class Embedder(Protocol):
    def embed_preference(self, text: str) -> Embedding: ...
```

- **メソッド名が「役割」を表す**（`embed_preference` = クエリ側）。
  これが C1 の設計上の要点で、**prefix という語も文字列も application より内側には現れない**。
  どの prefix を付けるかは「クエリ側か文書側か」で決まり、その情報はメソッド名が運ぶ。
- 具象 `RuriEmbedder`（infrastructure）が `"検索クエリ: " + text` を組み立てて
  `SentenceTransformer.encode(..., normalize_embeddings=True)` を呼ぶ。
- 生成スクリプト側は `"検索文書: "` を前置する。
  **prefix 定数は `infrastructure/config.py` の1箇所**に置き、
  ランタイムと生成スクリプトの両方がそこを参照する（片方だけ変わる事故を防ぐ）。
- **テストはこのポートをフェイクに差し替える**（C2）。
  シナリオが要求する「手で置いた埋め込み」「ノルム0」「次元混在」「推論回数の計数」
  「タイムアウトする推論」は、すべてフェイクの `Embedder` と JSON フィクスチャで表現できる。

### 7.2 起動時1回のロード（R-19）と候補の組み立て（R-18）

`main.py` の **lifespan** で以下を1回だけ行い、結果を `app.state` に置く。

1. `RuriEmbedder.load()` — `SentenceTransformer` を1回だけ構築。
   **失敗しても例外を伝播させずアプリは起動する**。`DomainError(EMBEDDING_MODEL_UNAVAILABLE)` を
   保持し、リクエストのたびにそれを送出する（R-27 のシナリオは「起動失敗」ではなく
   「推薦要求が失敗を返す」を期待している）。
   ここで元例外の型・メッセージ・スタックは**サーバ側ログにのみ**記録し、レスポンスには載せない。
2. 台帳と `embedding_index` を読み、`RecommendationCandidates.assemble()` を実行。
   成功なら集約を、失敗なら `DomainError` を保持する（同上の理由でアプリは起動する）。

`CandidatesProvider`（application の Protocol）は `get() -> RecommendationCandidates` を持ち、
保持している `DomainError` があればそれを送出する。

これにより:
- **R-19**: モデルのロードは lifespan の1回のみ。リクエスト経路にロード処理が存在しない。
- **R-18**: `character` 側の `Embedding` は起動時に組み立て済み。
  リクエスト経路の推論は `embed_preference` の**1本だけ**。
- **R-26**: 再起動しても同じファイル・同じ整列規則から同じ集約が再構成される。

### 7.3 同期推論をイベントループから追い出す（NFR-2）と5秒タイムアウト（R-28）

```
adapters/api/recommendations.py（形の提示）

async def recommend(...):
    try:
        recommendation = await asyncio.wait_for(
            loop.run_in_executor(inference_pool, usecase.execute, RecommendInput(raw)),
            timeout=settings.inference_timeout_seconds,   # 既定 5.0
        )
    except TimeoutError:
        raise DomainError(ErrorCode.EMBEDDER_TIMEOUT, ...)
```

> **`inference_pool` の所有者は composition root**（tasks.md 論点 **O2** の決定: **(a)**）
>
> 上のコード片に現れる `inference_pool` を **`adapters` は自前で生成しない**。
> **`app/main.py`（composition root）が lifespan で
> `ThreadPoolExecutor(max_workers=settings.inference_max_workers)` を生成し、
> シャットダウン時に `shutdown(wait=False, cancel_futures=True)` で破棄する**。
> `adapters/api` は**供給点（DI）経由で受け取るだけ**で、モジュールレベルでの生成も行わない。
>
> 理由: (a) プロセス全体でエグゼキュータが**1つ**であることが構造的に保証される
> （NFR-2 の直列化は、プールが1つであって初めて意味を持つ）、
> (b) import 時に副作用が走らず、**テストごとに差し替え・作り直しができる**、
> (c) **モデルのロードを lifespan で1回だけ行う R-19（§7.2）と所有者・寿命を揃えられる**
> — 推論に必要な資源（モデルと実行プール）のライフサイクルが1箇所に集まる。
>
> **破棄は `shutdown(wait=False, cancel_futures=True)`（＝待ち行列を捨てて畳む）。**
> `cancel_futures` を省くと、キューに溜まった推論を**すべて完走させてから**停止することになる。
> `max_workers=1` で直列であり、タイムアウト後も裏で走り続ける推論（K6）の後ろに行列が伸びうるため、
> 待ち分は捨てる。**捨てられるのは待ち行列だけで、実行中の1本は止められない**
> — `ThreadPoolExecutor` は `threading._register_atexit` でワーカーを join するため、
> `wait=False` でもプロセス終了時にその1本の完了は待つ。
> これは既知の制約 **K6** と、それを受容したゲート決定 **G4** の範囲内であり、新たな縮退を足さない。

**`async def` エンドポイント ＋ 専用 `ThreadPoolExecutor` を選ぶ理由（D5）**:

| 方式 | 評価 |
| --- | --- |
| `def`（同期）エンドポイント | FastAPI が自動でスレッドプールに逃がすので NFR-2 は満たすが、**R-28 のタイムアウトを掛ける場所が無い**（同期関数の外から中断できない）。却下 |
| `async def` ＋ `asyncio.to_thread` | 既定エグゼキュータを他用途と共有し、ワーカー数も制御できない。却下 |
| **`async def` ＋ 専用 `ThreadPoolExecutor(max_workers=1)`** | 推論の同時実行数が1に固定され、`SentenceTransformer` の共有状態が**構造的に**壊れない（NFR-2）。イベントループは空く。`asyncio.wait_for` でタイムアウトが掛かる（R-28）。**採用** |

- ワーカー数1の妥当性: 30M パラメータ・入力1本の推論は CPU で 10〜数十ms。
  NFR-1（p95 1000ms）に対し、直列化しても十分な余裕がある。
  `torch.set_num_threads()` も明示設定し、スレッド爆発を防ぐ。
  ワーカー数は設定値にしておき、負荷測定の結果で上げられるようにする。
- **既知の限界（実装時に必ず知っておくこと）**:
  `asyncio.wait_for` は**待機を打ち切るだけで、走っているスレッドは止められない**
  （Python はスレッドを強制終了できない）。クライアントには 504 を返すが、
  裏の推論は完走してから結果が捨てられる。ワーカー数1のため、
  **本当にハングした推論はプール全体を塞ぐ**。R-28 の要件（無限に待たない）は満たすが、
  縮退は残る。これは §9.2 の論点 G4 として人間ゲートに上げる。
- タイムアウト値 **5.0 秒**は `config.py` の設定値とし、テストは短い値を注入する
  （requirements.md の R-28 補足の通り、値そのものがテストを不安定にしない構造）。

### 7.4 ユースケース `RecommendCharactersUseCase`（application）

```
execute(RecommendCharactersInput(raw_preference: str)) -> Recommendation
```

処理順序（**この順序自体が R-9 と R-17 の保証**）:

1. `Preference.from_raw(raw_preference)` → 失敗なら即 `DomainError`（**推論前**・R-9）
2. `candidates_provider.get()` → 保持中の組み立てエラーがあればここで `DomainError`
3. `embedder.embed_preference(preference.value)` → 推論はここ**1回だけ**（R-18）
4. `candidates.recommend(embedding)` → 整列済み `Recommendation`（R-1〜R-7・R-13）

2 と 3 の順序に注意: **候補データ不備は推論前に判明させる**（無駄な推論を避け、
R-17 の「類似度の計算は1件も行われていない」を自明にする）。

---

## 8. 要件 ↔ 設計 トレーサビリティ

**全30件（R-1〜R-28 ＋ NFR-1・NFR-2）** を設計要素へ対応づける。

| 要件 | 設計要素（層 / モジュール） | 節 |
| --- | --- | --- |
| R-1 | `POST /api/recommendations` ／ `RecommendCharactersUseCase.execute` ／ `RecommendationCandidates.recommend` | 5.1・7.4・3.4 |
| R-2 | `Recommendation.from_scored` の整列キー `(-similarity, character_id)` ＋ `__post_init__` の事後条件 | 3.5 |
| R-3 | 同上（第2キー `character_id` 昇順）／`EmbeddingIndex` が識別子昇順で保持 | 3.5・3.2 |
| R-4 | `RecommendationCandidates.assemble` の識別子集合一致・件数検証 ／ `Recommendation` の識別子一意性不変条件 | 3.4・3.5 |
| R-5 | `RecommendationItem`（5項目のみ）／ `RecommendationItemResponse`（5項目のみ） | 3.2・5.3 |
| R-6 | `Recommendation.from_scored` が `Rank(1..N)` を連番付与 ＋ 事後条件で検証 | 3.5 |
| R-7 | `Similarity` 値オブジェクト（値域 -1〜1・丸めなし）／ DTO は `float` のまま出力 | 3.6・5.3 |
| R-8 | `Preference.from_raw` 0文字判定 → `PREFERENCE_EMPTY` → **422** | 3.3・5.5 |
| R-9 | `Preference.from_raw` を `embedder` 呼び出し**より前**に実行 → `PREFERENCE_TOO_LONG` → **422** | 3.3・7.4 |
| R-10 | `Preference.from_raw` の受理範囲 1〜200（正規化後の文字数） | 3.3 |
| R-11 | `Preference.from_raw` の正規化手順（NFKC → `Cc`/`Cf` 除去 → strip）／ `embedder` には `Preference.value` のみ渡す | 3.3 |
| R-12 | 文字種による分岐を**設けない**（正規化は空白・不可視文字のみ対象） | 3.3 |
| R-13 | `Similarity` は負値を許容。閾値判定・フィルタを実装しない。全件を `Recommendation` に含める | 3.6・3.4 |
| R-14 | domain `Character`/`RecommendationItem` に該当フィールドが**無い** ＋ `response_model` による出力限定 | 3.7・5.3 |
| R-15 | `Embedding.__repr__` 封印 ／ `DomainError` メッセージのテンプレート化 ／ `profile_text` の寿命を infrastructure 内に限定 ／ ログのキー限定 | 3.7・5.4・5.6 |
| R-16 | `assemble` 検証2: `embedding_model_id` と設定値の照合 → `EMBEDDING_MODEL_ID_MISMATCH` → 503 | 3.4・6.3 |
| R-17 | `EmbeddingIndex` の次元一様性不変条件 ＋ `assemble` 検証3（`recommend` より前） → 503 | 3.4・6.3 |
| R-18 | 候補側 `Embedding` は lifespan で組み立て済み。リクエスト経路の推論は `embed_preference` の1回のみ | 7.2・7.4 |
| R-19 | lifespan で `RuriEmbedder.load()` を1回。リクエスト経路にロード処理を置かない | 7.2 |
| R-20 | 台帳ローダの空 `profile_text` 検出 → 識別子付き `CHARACTER_PROFILE_TEXT_EMPTY` → 503 | 6.3・5.5 |
| R-21 | `assemble` 検証1（0件）／ ローダの `EMBEDDING_INDEX_UNAVAILABLE`（不在）→ いずれも 503（空一覧を返さない） | 3.4・6.3 |
| R-22 | `assemble` 検証5: 識別子集合の一致 → `CHARACTER_ID_SET_MISMATCH` → 503 | 3.4 |
| R-23 | `assemble` 検証6: `expected_character_count`（14・設定値）との照合 → 503 | 3.4 |
| R-24 | `Embedding.__post_init__` のノルム>0 不変条件（構築時に排除）→ `cosine_similarity` に0除算経路が存在しない | 3.2・4.1 |
| R-25 | `Preference` の決定的正規化 ／ 全順序の整列キー ／ 純 Python の固定順序加算 ／ 状態を持たない読み取り専用処理 | 3.3・3.5・4.1 |
| R-26 | JSON float の完全往復 ／ `character_id` 昇順での保持と生成 ／ 起動ごとに同一の集約を再構成 | 6.2・6.4・7.2 |
| R-27 | lifespan のロード失敗を `EMBEDDING_MODEL_UNAVAILABLE` として保持 → 503。元例外はログのみ、メッセージは固定テンプレート（モデル名・パス・スタックを含めない） | 7.2・5.4 |
| R-28 | `asyncio.wait_for(..., timeout=settings.inference_timeout_seconds=5.0)` → `EMBEDDER_TIMEOUT` → **504** | 7.3・5.5 |
| **NFR-1** | 起動時ロード（推論のみがリクエスト時コスト）／ 候補14件固定・全件走査 O(14×256) ／ 純 Python 類似度が支配項でないことの見積り。**受け入れテストではなく必要時の負荷テストで測定** | 7.2・4.1 |
| **NFR-2** | `async def` ＋ **専用 `ThreadPoolExecutor(max_workers=1)`** で推論を直列化し、モデルの共有状態を構造的に保護。domain/application は状態を持たない純関数的処理。**シナリオを持たずコードレビューで担保** | 7.3 |
| C1 | ポートのメソッド名が役割を表す（`embed_preference`）／ prefix 定数は `config.py` の1箇所 ／ §2.1 の v3 規約 | 7.1・2.1 |
| C2 | `Embedder` をフェイクに差し替え ／ 検証ロジックが domain にあり実ファイル不要 ／ 重量級依存は optional extra ＋ `requires_model` マーカー | 7.1・6.3・9.1 |
| C3 | domain は標準ライブラリのみ（numpy も不採用）／ `lint-imports` と PreToolUse フックが強制 | 4.1・4.2 |

**確認: R-1〜R-28（28件）＋ NFR-1・NFR-2（2件）＝ 30件すべてが上表に現れる。欠番・重複なし。**

---

## 9. 依存関係とテスト戦略

### 9.1 依存の分離（C2）

`backend/pyproject.toml` に追加する:

```toml
[project.optional-dependencies]
embedding = [
    "sentence-transformers>=3.0",
    "transformers>=4.48.0",
    "torch>=2.4",
]
```

- **既定の依存には入れない。** CI・pre-commit・通常の `uv sync` では torch を落とさない。
- `torch` は **CPU ビルドを明示指定**する（`[[tool.uv.index]]` で PyTorch CPU wheel index を指定し、
  `[tool.uv.sources]` で `torch` をそこに固定）。GPU 版は数 GB あり不要。
- **`flash-attn` は入れない**（§2.1-4）。
- `infrastructure/ruri_embedder.py` は `sentence_transformers` を
  **`load()` の中で遅延 import** する。extra 未導入でもモジュールの import は成功し、
  ロード時に `EMBEDDING_MODEL_UNAVAILABLE` として扱われる（R-27 と同じ経路）。
- **本体依存の削減**: 本 feature は DB を使わないため `sqlalchemy` は不要になるが、
  既存スキャフォールド（`infrastructure/db.py`・`check_no_raw_sql.sh`・import-linter 契約）が
  参照しているため**この feature では削除しない**（スコープ外の変更を避ける）。§9.2 の論点 G5。

### 9.2 テストの層

| 対象 | 手段 | 備考 |
| --- | --- | --- |
| domain（`Preference`・`Embedding`・`Similarity`・`Recommendation`・`assemble`） | 素の単体テスト | 依存ゼロ。R-2/R-3/R-6/R-7/R-8〜R-13/R-16/R-17/R-21〜R-24 の核がここで green になる |
| application（ユースケース） | フェイク `Embedder` ＋ フェイク `CandidatesProvider` | R-9 の順序・R-18 の推論回数を**呼び出し回数の計数**で検証 |
| adapters/api | `TestClient` ＋ `dependency_overrides` | HTTP ステータス写像・エラー形式・R-14 のレスポンス全走査 |
| infrastructure（ローダ） | 壊れた JSON フィクスチャ | R-20・`EMBEDDING_INDEX_UNAVAILABLE` |
| 実モデルとの契約 | `@pytest.mark.requires_model` | **CI では既定で除外**（`addopts = "-m 'not requires_model'"`）。手動実行。検証項目: ロードできる・次元が256・同一入力で同一ベクトル・prefix 付きで所定時間内に返る |

`@backend` シナリオは pytest-bdd の **`@scenario(FEATURE, "シナリオ名")` 明示バインド**で束ねる
（Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を相対参照。コピーしない）。
`@R-1`〜`@R-28` タグはマーカーとして `pyproject.toml` に登録する。

---

## 10. 人間ゲート向けの論点・リスク

> **決定はこの節に追記して記録する。**

### 判断を求めたい論点

| # | 論点 | 選択肢 | 起草時の推奨 |
| --- | --- | --- | --- |
| **G1** | **`RecommendationCandidates`（候補集合）という新語を用語集に追加してよいか** | (a) 追加する (b) 別名にする (c) 集約を作らず検証を application に置く | **(a)**。R-16〜R-24 は台帳と `embedding_index` にまたがる整合性であり、一貫性境界を名指しできる語が要る。用語集への追加提案は §3.4 の定義をそのまま使う |
| **G2** | **データ不備（R-16〜R-24・R-27）の HTTP ステータスを 503 にしてよいか** | (a) 503（推奨） (b) 500 (c) 内容で 500/503 を分ける | **(a)**。リクエストは正しく、サーバ側の候補データ／モデルが使用不能。呼び出し側の正しい行動は「時間をおいて再試行」であり 503 が最も正確に伝える |
| **G3** | **`document_prefix` の不一致を失敗にするか** | (a) 来歴ログのみ（推奨） (b) `EMBEDDING_MODEL_ID_MISMATCH` に含めて失敗させる | **(a)**。R-16 が規定するのはモデル識別子の照合のみで、(b) は要件の拡張になる。ただし prefix ずれは C1 が警戒する「静かな精度劣化」そのもので、検出したい気持ちには根拠がある。要件を足すなら specify へ差し戻し |
| **G4** | **推論スレッドがハングした場合、プールが塞がる縮退を受け入れるか** | (a) 受け入れる（`max_workers=1`・推奨） (b) `max_workers` を 2〜4 にして余裕を持たせる (c) 別プロセスに切り出して強制終了可能にする | **(a)**。R-28 の要件（無限に待たない）は満たす。(c) は MVP には過剰。`max_workers` は設定値にしてあるので、負荷測定後に (b) へ動ける |
| **G5** | **本 feature で `sqlalchemy` 依存とスキャフォールド（`db.py`）を外すか** | (a) 残す（推奨） (b) 外す | **(a)**。DB を使わないので不要ではあるが、import-linter 契約・`check_no_raw_sql.sh`・pre-commit に波及する。ハーネスの変更は別途扱う |
| **G6** | **`RecommendRequest.preference` の粗い上限 10,000 文字は妥当か** | (a) 10,000（推奨） (b) 上限を置かず本文サイズ制限のみ (c) 別の値 | **(a)**。R-9 の 200 文字判定は正規化後に domain が行い、10,000 は DoS 対策の別目的。エラー形式は §5.5 のハンドラで統一するので呼び出し側から見た差は無い |

### ゲートでの決定（記録）

人間ゲートにて **G1〜G6 のすべてを起草時の推奨どおり (a) で決定**した。

| # | 決定 | 実装への含意 |
| --- | --- | --- |
| **G1** | (a) `RecommendationCandidates` を用語集に追加する | `ubiquitous-language` に §3.4 の定義で追加**済み**。集約ルートとして実装する |
| **G2** | (a) データ不備・モデル障害は **503** | R-16〜R-24・R-27 のエラー応答を 503 に統一。R-28 のタイムアウトは 504（§5.5） |
| **G3** | (a) `document_prefix` の不一致は**来歴ログのみ**、失敗にしない | R-16 の照合対象はモデル識別子のみに留める。要件を足す場合は specify へ差し戻すこと（本 feature では足さない） |
| **G4** | (a) `max_workers=1` の縮退を受け入れる | K6（`asyncio.wait_for` が下層スレッドを止められない）を既知の制約として受容。`max_workers` は設定値のまま残し、負荷測定後に見直す |
| **G5** | (a) `sqlalchemy` 依存と `db.py` を**残す** | 本 feature ではハーネス（import-linter 契約・`check_no_raw_sql.sh`・pre-commit）に手を入れない |
| **G6** | (a) 粗い上限 **10,000 文字** | adapters の DTO で DoS 対策として検証。R-9 の 200 文字判定は正規化後に domain が行う（目的が異なる二重の上限であることをコメントに残す） |

### リスク

| # | リスク | 影響 | 緩和 |
| --- | --- | --- | --- |
| **K1** | **`ruri-v3-pt-30m` との取り違え**（§2.1-1） | 品質が静かに劣化し、テストでは検出できない | モデル識別子を設定の既定値に固定 ／ R-16 の照合が起動時に効く ／ `requires_model` 契約テストで実 ID を確認 |
| **K2** | **prefix 規約の誤り**（v1/v2 の `"クエリ: "` を使う） | 同上（静かな精度劣化） | prefix 定数を `config.py` の1箇所に集約 ／ 生成スクリプトとランタイムが同じ定数を参照 ／ code-reviewer が §2.1-2 と突き合わせる |
| **K3** | **正規化と埋め込みインデックスの再生成漏れ** | `profile_text` を編集したのに `embedding_index` が古いまま。**R-16 では検出できない**（モデルは同一） | 生成スクリプトが `generated_at` を記録し起動時ログに出す。台帳のハッシュ照合まではスコープ外（新要件になるため specify 案件） |
| **K4** | **正規化仕様のずれ**（`Cf` 除去が全角スペースや絵文字の異体字セレクタに与える影響） | R-11/R-12 の境界で想定外の挙動 | 絵文字の異体字セレクタ（U+FE0F）は `Mn`/`Cf` の扱いに注意。R-12 の絵文字シナリオが red で検出できる。実装時に NFKC の副作用（全角→半角変換）も含めてテストで固定する |
| **K5** | **純 Python のコサイン類似度が想定より遅い** | NFR-1 を圧迫 | 3,584 積和は数百µs 見込みで支配項ではない。実測が想定を大きく外れた場合の移行路は §4.1 の「将来の見直し条件」に明記済み |
| **K6** | **`asyncio.wait_for` が下層スレッドを止められない** | R-28 の 504 は返るが裏で計算が続く | §7.3 に明記。G4 の判断待ち |

### specify への差し戻しが必要な点

**現時点では無し。** R-1〜R-28 と NFR-1・NFR-2 はすべて設計要素へ写像でき、
仕様の変更・追加を必要とする穴は見つからなかった。
G3・K3 は「要件を足すなら specify へ」という性質の論点であり、
**足さない限り差し戻しは不要**である。

### 本 feature のスコープ外だが記録に残す事項

- `backend/data/` を `.gitignore` に追加する必要がある（実装タスクとして tasks.md へ）。

> `specs/design-summary.md` の人数訂正（「14人」→「13人」）は **対応済み**。discovery.md
> と requirements.md に残っていた申し送りは削除済みで、以後この項目を引き継がない。
