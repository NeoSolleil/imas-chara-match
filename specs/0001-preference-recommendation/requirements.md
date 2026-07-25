# 好み推薦（Preference Recommendation）（Requirements）

Status: Approved

入力: `specs/0001-preference-recommendation/discovery.md`（Status: Approved）
受け入れ基準: `specs/0001-preference-recommendation/acceptance.feature`

## 概要

765プロを知っているファンが、自分の「好きなキャラ像」を自然文（好み入力 `preference`）で書くと、その像に意味的に近いキャラクター（`character`）を近い順に並べた推薦（`recommendation`）を得られる。事前学習済みの日本語埋め込みモデル（`embedding_model`）でプロフィール文（`profile_text`）と好み入力をベクトル化し、コサイン類似度（`similarity`）で近さを測る。

価値の核は「自然文が入力になること」であり、推薦精度の高さではない。

## スコープ

### 含む

- 好み入力（自然文1件）を受け取り、推薦を返す API
- 対象キャラクター 14人（アイドル13人＋プロデューサー1人）
- 事前学習済み日本語埋め込みモデルの利用（ファインチューニングなし）
- 推薦に適さない好み入力（空・空白のみ・200文字超）の拒否
- 候補データ／埋め込みインデックス（`embedding_index`）の不備の検出
- 応答時間・並行性の非機能要件（NFR-1・NFR-2。受け入れシナリオは持たない）

### 含まない

- UI（本 feature は API まで。したがって acceptance.feature に `@e2e` シナリオは存在しない）
- 埋め込みモデルのファインチューニング、モデル重みの配布
- 765プロ以外のブランドへの拡張
- プロフィール文そのものの API 経由での返却
- 推薦理由の説明文生成、公開用の紹介文、フィードバック収集・精度改善ループ
- 認証・レート制限・課金
- 好み入力のログ保存ポリシー
- キャラクター名による検索（名前入力は仕様として何も保証しない）
- 低類似度の閾値判定（「近い子がいません」の明示）
- 近似最近傍探索（候補が14件のため全件走査で足りる）
- **設計・実装制約 C1（prefix 規約）・C2（実データ／実モデル無しでのテスト完走）・C3（domain 層の非依存）**
  — discovery.md の「設計・実装制約」節にある通り、これらは外から観測できないか既存の強制層が担保するため、要件にもシナリオにもしない。**C1・C2 は design.md で扱い、C3 は `lint-imports` と PreToolUse フックが決定論的に強制する。**

## 要件（EARS）

### Rule 1: 好み入力1件に対する推薦

- **R-1** WHEN 有効な `preference` を1件受け取る, the system SHALL その `preference` に対する `recommendation`（`character` の一覧）を返す。

### Rule 2: 推薦の並び順の一意性

- **R-2** the system SHALL `recommendation` を `similarity` の降順（先頭から末尾に向かって単調非増加）に並べる。
- **R-3** IF 複数の `character` の `similarity` が同値である, THEN the system SHALL それらを `character` の識別子の昇順に並べる。

### Rule 3: 全件が漏れなく返ること

- **R-4** WHEN `recommendation` を返す, the system SHALL 登録済み14人の `character` を1人あたり厳密に1件、計14件含める（重複・欠落を許さない）。

### Rule 4: 推薦項目の構成

- **R-5** the system SHALL `recommendation` の各 `recommendation_item` に、`character` の識別子・表示名・`rank`・`similarity`・`character_kind`（アイドル／プロデューサー）の5項目を含める。
- **R-6** the system SHALL `rank` を先頭を1として1ずつ増える連番で振る。
- **R-7** the system SHALL `similarity` をコサイン類似度の生値（値域 -1〜1）のまま返し、0〜100 等への正規化・丸めを行わない。

### Rule 5: 推薦に適さない好み入力の拒否

- **R-8** IF 正規化後の `preference` が0文字である, THEN the system SHALL `recommendation` を返さず、`preference` が空である旨を示す拒否を返す。
- **R-9** IF 正規化後の `preference` が201文字以上である, THEN the system SHALL `embedder` による推論を行う前に、文字数上限200文字を超えた旨を示す拒否を返す。
- **R-10** WHEN 正規化後の `preference` が1文字以上200文字以下である, the system SHALL その `preference` を受理して `recommendation` を返す。

### Rule 6: 表記ゆれの正規化

- **R-11** WHEN `preference` が前後の空白・改行・ゼロ幅文字・制御文字を含む, the system SHALL それらを除去して正規化し、正規化後の文字列が等しい `preference` には同一の `recommendation` を返す。

### Rule 7: 意味的に無関係な入力の受理

- **R-12** WHEN `preference` が記号のみ・絵文字のみ・日本語以外の言語で構成される, the system SHALL 文字種を理由に拒否せず `recommendation` を返す。
- **R-13** the system SHALL `similarity` の大小にかかわらず全件を返し、`similarity` が負値の `character` も負値のまま降順の並びに含める（低類似度による除外・閾値判定を行わない）。

### Rule 8: 非公開データの非流出

- **R-14** the system SHALL `recommendation` のレスポンスに `profile_text` および `embedding` を一切含めない。
- **R-15** the system SHALL エラーメッセージおよび任意のログレベル（デバッグを含む）の出力に、`profile_text` および `embedding` を一切含めない。

### Rule 9: 事前計算した埋め込みの鮮度検証

- **R-16** IF `embedding_index` に記録された `embedding_model` の識別子が現在の設定と一致しない, THEN the system SHALL `recommendation` を返さず、モデル識別子の不一致を示す失敗を返す。
- **R-17** IF `embedding_index` 内の `embedding` の次元が設定値と一致しない、または複数の次元が混在する, THEN the system SHALL `similarity` の計算を開始する前に次元の不整合を示す失敗を返す。
- **R-18** WHEN 2件目以降の `recommendation` 要求を処理する, the system SHALL `character` 側の `embedding` を再計算せず、`embedder` による推論を当該 `preference` の1本のみに限る。
- **R-19** the system SHALL `embedding_model` のロードを起動時の1回のみ行い、`recommendation` 要求ごとの再ロードを行わない。

### Rule 10: 候補データ不備の検出

- **R-20** IF いずれかの `character` の `profile_text` が空である, THEN the system SHALL `recommendation` を返さず、不備のある `character` を識別子で特定できる失敗を返す。
- **R-21** IF `embedding_index` が存在しない、または `embedding` が0件である, THEN the system SHALL 空の `recommendation` ではなく失敗を返す。
- **R-22** IF `embedding_index` の識別子集合とキャラクター台帳の識別子集合が一致しない, THEN the system SHALL 不整合を示す失敗を返す。
- **R-23** IF `embedding_index` に含まれる `character` の件数が14件でない, THEN the system SHALL 件数の不一致を示す失敗を返す。
- **R-24** IF `embedding_index` にノルムが0の `embedding` が含まれる, THEN the system SHALL 0除算を発生させずデータ不備を示す失敗を返す。

### Rule 11: 推薦の再現性

- **R-25** WHEN 同一の `preference`・同一の `embedding_model`・同一の `profile_text` で複数回 `recommendation` を要求する, the system SHALL 毎回同一の並び順と同一の `similarity` の値を返す。
- **R-26** WHEN プロセスの再起動をまたいで同一の `preference` を要求する, the system SHALL 再起動前と同一の並び順と同一の `similarity` の値を返す。

### Rule 12: モデル障害時の扱い

- **R-27** IF `embedding_model` の初期化に失敗する, THEN the system SHALL `recommendation` を返さず失敗を返し、モデル名・ファイルパス・スタックトレース等の内部情報をレスポンスに含めない。
- **R-28** IF `embedder` の推論が 5 秒を超える, THEN the system SHALL 待機を打ち切り、タイムアウトを示す失敗を返す。

> **R-28 の補足**: タイムアウト値は **5 秒**（人間の決定）。NFR-1（p95 1 秒）に対して十分な余裕があり、モデルの初回推論やマシン負荷による一時的な遅延を異常と誤判定しない。要件としての検証点は「無限に待たずタイムアウトとして失敗する」ことであり、シナリオは設定値を注入する形で書いているため、値そのものはテストを不安定にしない。

## 非機能要件（EARS・受け入れシナリオを持たない）

以下は **`NFR-x` という `R-x` とは別の ID 体系**で管理する。**acceptance.feature にシナリオを書かない**のは意図的である。理由: 応答時間・並行性の検証は CI マシンの負荷とタイミングに左右され、シナリオ化すると不安定なテスト（flaky test）になるため。したがって「各 `R-x` に最低1シナリオ」というトレーサビリティ規則は `NFR-x` には適用されない。

- **NFR-1** WHILE `embedding_model` がロード済みである間, the system SHALL `recommendation` 要求への応答を p95 で1000ミリ秒以内に完了する。
  - 検証方法: 受け入れテストではなく、必要になった時点で負荷テストとして別途測定する。「ロードが起動時の1回のみ」という観測可能な部分は R-19 でシナリオ化済み。
- **NFR-2** WHEN 複数の `recommendation` 要求を同時に処理する, the system SHALL 各要求に対して単独実行時と同一の `recommendation` を返す（`embedding_model` の共有状態を破壊しない）。
  - 検証方法: design.md で実行方式（`def` エンドポイント／専用スレッドプール等）を決め、コードレビューで担保する。

## 要件 ↔ シナリオ 対応

| 要件 | シナリオ（acceptance.feature） | 観点 |
| --- | --- | --- |
| R-1 | 自然文の好み入力に推薦一覧が返る | 正常 |
| R-2 | 推薦一覧は類似度の降順に並ぶ／小数表示では同点に見える僅差でも順位が一意に定まる | 正常・境界 |
| R-3 | 類似度が同値のときは識別子の昇順に並ぶ／同値の並びは実行のたびに入れ替わらない | 境界 |
| R-4 | 推薦一覧は14件で同一キャラクターが重複しない／登録済みの全キャラクターが1回ずつ現れる | 正常 |
| R-5 | 推薦項目は5項目を持つ／プロデューサーは種別で判別できる | 正常 |
| R-6 | 順位は1から連番で振られる | 正常 |
| R-7 | 類似度はコサイン類似度の生値で返る | 正常 |
| R-8 | 空文字の好み入力は拒否される／空白と改行のみの好み入力は拒否される／ゼロ幅文字のみの好み入力は正規化後に空となり拒否される | 異常・境界 |
| R-9 | 201文字の好み入力は推論前に拒否される | 境界 |
| R-10 | 200文字ちょうどの好み入力は受理される／1文字の好み入力は受理される | 境界 |
| R-11 | 前後の空白と改行の有無は推薦結果に影響しない／ゼロ幅文字と制御文字は正規化で除去される／ゼロ幅文字のみの好み入力は正規化後に空となり拒否される | 正常・境界 |
| R-12 | 文字種によらず推薦が返る（記号のみ／絵文字のみ／英語） | 境界 |
| R-13 | 意味的に無関係な好み入力でも順位付き一覧が返る／最上位の類似度が負値でも負値のまま降順で返る | 境界 |
| R-14 | 推薦レスポンスにプロフィール文と埋め込みベクトルが現れない | 正常 |
| R-15 | データ不備の失敗メッセージにプロフィール文の断片が含まれない／デバッグログレベルでも埋め込みベクトルがログに出ない | 異常・境界 |
| R-16 | 保存済み埋め込みのモデル識別子が設定と異なると失敗する | 異常 |
| R-17 | 埋め込みの次元が混在すると類似度計算の前に失敗する | 異常 |
| R-18 | 2回目のリクエストでキャラクター側の埋め込みを再計算しない | 正常 |
| R-19 | 埋め込みモデルのロードは起動時の1回のみ | 正常 |
| R-20 | プロフィール文が空のキャラクターがあると失敗する | 異常 |
| R-21 | 埋め込みインデックスが0件だと空の一覧ではなく失敗を返す | 異常 |
| R-22 | 埋め込みとキャラクター台帳の識別子が一致しないと失敗する | 異常 |
| R-23 | キャラクターの件数が14件でないと失敗する | 異常 |
| R-24 | ノルムが0の埋め込みが混ざると0除算にならず失敗する | 境界 |
| R-25 | 同一の好み入力を10回連続で送ると10回とも同一結果 | 正常 |
| R-26 | プロセス再起動をまたいでも同一結果 | 境界 |
| R-27 | モデルの初期化に失敗すると内部情報を出さずに失敗する | 異常 |
| R-28 | 推論が 5 秒を超えるとタイムアウトとして失敗する | 異常 |
| NFR-1 | **なし（意図的）** — CI の負荷に左右され不安定なため、負荷テストで別途測定 | — |
| NFR-2 | **なし（意図的）** — CI の負荷に左右され不安定なため、design.md とレビューで担保 | — |

## 用語

`ubiquitous-language` を参照する。本 feature で用語集へ追加提案する新語は以下（discovery.md の提案のうち、本書で実際に使用したもの）。

| 日本語 | 識別子 | 定義 |
| --- | --- | --- |
| 埋め込み器 | `embedder` | テキストを `embedding` に変換する能力の抽象。application が定義し infrastructure が実装する（`embedding_model` = モデルそのもの、と区別する） |
| 推薦項目 | `recommendation_item` | `recommendation` の1要素。`character` 1人と、その `rank`・`similarity`・`character_kind` の組 |
| 順位 | `rank` | `recommendation` における位置。`similarity` の降順で1から振る |
| キャラクター種別 | `character_kind` | `character` がアイドルかプロデューサーかの区別 |
| 埋め込みインデックス | `embedding_index` | 全 `character` の `embedding` と、生成元 `embedding_model` の識別子・次元をまとめた集合（R-16・R-17 の整合検証の単位） |

`prefix`（プレフィックス）は discovery.md の追加提案に含まれるが、本書では扱わない（C1 として design 段階の関心事のため）。

## 申し送り

- **acceptance.feature に実キャラクター名を出さない**（discovery.md の決定・C2）。シナリオは架空の候補（キャラクターA/B/C）と手で置いた `embedding`・`similarity` で構成し、14件を検証するシナリオでも実名を列挙しない。
- C1・C2・C3 は **design 段階**で扱う（R-28 のタイムアウト値は 5 秒に確定済み）。
