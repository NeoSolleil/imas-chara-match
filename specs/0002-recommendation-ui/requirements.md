# 推薦 UI（Recommendation UI・最小 Web UI）（Requirements）

Status: Approved

入力: `specs/0002-recommendation-ui/discovery.md`（Status: Approved）
接続先 backend 契約: `specs/0001-preference-recommendation/design.md` §5（API 契約・**変更不可**）
受け入れ基準: `specs/0002-recommendation-ui/acceptance.feature`

## 概要

765プロのファンが、ブラウザ上で自分の言葉の「好み入力（`preference`）」を書いて送ると、
意味的に近い順（`rank`）に並んだキャラクター（`character`）一覧を受け取れる最小の Web UI（`recommendation_view`）。
この UI は feature 0001 の推薦 API を「人が初めて触れる形」に落とす薄いクライアントであり、
`POST /api/recommendations` を呼び、返った推薦（`recommendation`）を `rank` 昇順で提示する。

価値の核は 0001 と同じく「**自然文が入力になること**」である。UI は業務ルール
（長さ上限・正規化・整列・`similarity` の値域）を**再実装しない**。それらの唯一の正は backend/domain であり、
UI は backend 契約に忠実に従うだけである。

本要件の主語（システム）は **the UI**（`recommendation_view`）。EARS の応答はすべて UI の観測可能な振る舞いとして書く。

## スコープ

### 含む

- 好み入力（自然文1件）の入力欄（`preference_input`）と送信ボタン（`submit_button`）
- `POST /api/recommendations` の呼び出しと、返った推薦一覧（`recommendation_list`）の `rank` 昇順表示
  （`display_name`・`rank`・`character_kind` を提示）
- **`similarity` の数値を出さず、順位（近い順）だけで見せる**（本 feature の核心）
- 状態の3表示: 送信中のローディング表示（`loading_indicator`）／推薦一覧／エラー表示（`error_message`）
- エラーの HTTP クラス単位（入力起因／一時的に不可／タイムアウト／想定外／通信断）での日本語切り分け
- 二重送信防止・stale 応答の破棄・初期状態／空状態・状態遷移のクリーンさ

### 含まない

- `similarity` の数値表示・パーセント変換・バー等の視覚化（今回は順位のみ）
- 推薦理由の説明文・キャラクター画像・名鑑
- 履歴保存・お気に入り・共有（URL/SNS）・絞り込みフィルタ・複数入力の比較
- UI 側での入力バリデーション再実装（長さ・正規化・空白判定の正本は backend）
- 認証・レート制限・自動リトライ・入力内容の永続化（localStorage 等）
- backend の変更（CORS 追加等。dev 接続は Vite proxy で純 UI に閉じる）
- `@e2e`（playwright-bdd）の配線・実モデル＋非公開データを用いた E2E 実行（別タスク）。
  Gherkin の一次著作は本段階の1回のみのため、後続の E2E 実行を見据えたシナリオとして今きちんと書く。

## 参照する backend 契約（design.md §5・要点・変更不可）

- リクエスト: `POST /api/recommendations`、ボディ `{ "preference": "<生の文字列>" }`。
- 成功（200）: `{ "items": [ { "character_id", "display_name", "rank", "similarity", "character_kind" }, ... ] }`。
  `items` は14件・`rank` 昇順。`character_kind` は `"idol"` / `"producer"`。
- エラー: `{ "code": "<ErrorCode>", "message": "<英語テンプレート>" }`。HTTP ステータスで種別が分かる。
  - **422**: `PREFERENCE_EMPTY` / `PREFERENCE_TOO_LONG`（入力起因）
  - **503**: 候補データ・埋め込み・モデルの不備（一時的に不可）
  - **504**: `EMBEDDER_TIMEOUT`（タイムアウト）
  - **500**: `SIMILARITY_OUT_OF_RANGE` ほか写像外（想定外）

## 要件（EARS）

### Rule 1: 好み入力は自然文をそのまま送れる（UI は業務ルールを再実装しない）

- **R-1** WHEN 好み入力欄に自然文が入力された状態で送信ボタンが押される, the UI SHALL その入力文字列を加工せず `POST /api/recommendations` のリクエストボディ（`preference`）に載せて送信する。
- **R-2** the UI SHALL 好み入力欄に自由記述であることを示すプレースホルダ（自然文の例）を表示し、選択肢の一覧を提示しない。
- **R-3** WHILE 好み入力欄が空（前後の空白を除いて0文字）である間, the UI SHALL 送信ボタンを無効化し、リクエストを送信しない。
- **R-4** the UI SHALL 好み入力の長さ・空白・正規化の妥当性を UI 側で判定せず、送信可能な入力を事前に弾かずそのまま backend へ送信する（空白類が正規化後に空になるかの判定は backend に委ねる）。

### Rule 2: 結果は「近い順（rank）」を主役に見せ、`similarity` の数値は出さない

- **R-5** WHEN 推薦一覧を表示する, the UI SHALL 各 `recommendation_item` を `rank` の昇順（`rank` 1 を最上部）に縦に並べて表示する。
- **R-6** the UI SHALL いかなる状態でも `similarity` の数値（生値・パーセント・点数・バー等の視覚化を含む）を画面に一切表示しない。
- **R-7** WHEN 推薦一覧を表示する, the UI SHALL 各 `recommendation_item` に `display_name` と `character_kind`（アイドル／プロデューサー）を表示する。

### Rule 3: backend の順序・件数・種別を忠実に提示する（UI で再ソート・加工しない）

- **R-8** WHEN backend が 200 で推薦を返す, the UI SHALL レスポンスの `items` を全件、欠落・重複・追加なく表示する。
- **R-9** the UI SHALL backend が返した `rank` の順序をそのまま表示順とし、UI 側で並べ替え・絞り込み・件数の増減を行わない。
- **R-10** the UI SHALL `character_kind` の `idol` と `producer` を視覚的に区別できる形で表示する。
- **R-11** IF `display_name` が長い文字列または特殊文字を含む, THEN the UI SHALL 折返し等で表示し、レイアウトを崩さず全項目を表示する。

### Rule 4: エラーを、ユーザーの次の行動が変わる形で日本語に切り分けて提示する

- **R-12** IF backend が 422 を返す, THEN the UI SHALL 入力を直すよう促す日本語の案内を好み入力欄の近くに表示し、推薦一覧を表示しない。
- **R-13** IF backend が 503 を返す, THEN the UI SHALL 一時的に利用できない旨と時間をおいた再試行を促す日本語を表示する。
- **R-14** IF backend が 504 を返す, THEN the UI SHALL 時間内に応答がなかった旨と再試行を促す日本語を表示する。
- **R-15** IF backend が 500 またはエラー写像にない HTTP ステータスを返す, THEN the UI SHALL 想定外のエラーである旨の汎用の日本語を表示する。
- **R-16** IF backend への到達に失敗する（ネットワーク断など HTTP ステータスを伴わない失敗）, THEN the UI SHALL 通信に失敗した旨の日本語を表示し（画面を空白のまま無反応にしない）、backend が返すエラーとは区別する。
- **R-17** IF 応答が 200 だが本文が壊れている、または `items` を欠く, THEN the UI SHALL パース失敗を握りつぶさず、想定外のエラー状態として汎用の日本語を表示する。
- **R-18** the UI SHALL いかなるエラー表示にも backend の英語 `message`・`code`・スタックトレースを含めず、`code` を画面に表示しない（`code` は開発者向けの保持に留める）。

### Rule 5: 送信中の状態が観測でき、二重送信・古い応答で破綻しない

- **R-19** WHILE 送信したリクエストの応答を待っている間, the UI SHALL ローディング表示を出す。
- **R-20** WHILE リクエストが処理中（in-flight）である間, the UI SHALL 追加の送信を受け付けず、同時に複数のリクエストを発生させない。
- **R-21** WHEN リクエストの応答（成功またはエラー）を受け取る, the UI SHALL ローディング表示を解消する（永久にローディングのままにしない）。
- **R-22** IF 先行リクエストの応答より前に新たなリクエストを送信する, THEN the UI SHALL 古い（stale な）応答で新しい結果を上書きせず、最新のリクエストの結果のみを反映する。

### Rule 6: 初期状態・空状態・状態遷移がクリーン（前回の結果／エラーが残留しない）

- **R-23** WHILE まだ一度も送信していない初期状態である間, the UI SHALL 推薦一覧でもエラー表示でもない初期状態であることが分かる表示を出す。
- **R-24** WHEN エラー表示の状態から新たな送信が成功する, the UI SHALL エラー表示を消して推薦一覧を表示する。
- **R-25** WHEN 新たな送信を行う, the UI SHALL 直前の推薦一覧およびエラー表示をクリアしてから、新しい結果またはエラーに置き換える（前回の結果・エラーを残留させない）。

## 用語

`ubiquitous-language` を参照。既存語（`preference`・`recommendation`・`recommendation_item`・`rank`・
`similarity`・`character`・`character_kind`）は定義どおり用いる。**`similarity` は本 UI では数値を画面に出さない**（R-6）。

本 feature で新たに UI 固有語が必要になった。以下を `ubiquitous-language` への**追加提案**とする
（UI の見た目ではなく役割で命名。実装の識別子は英語）。

| 日本語 | 英語（識別子） | 定義 |
| --- | --- | --- |
| 推薦画面 | `recommendation_view` | 好み入力の送信と推薦一覧の提示を行う最小の Web 画面。本要件の主語（システム）。 |
| 好み入力欄 | `preference_input` | ユーザーが `preference` を自然文で入力するテキスト入力欄。 |
| 送信ボタン | `submit_button` | 好み入力の送信を明示的にトリガーするボタン（Enter 送信は含まない）。 |
| 推薦一覧 | `recommendation_list` | `recommendation` を `rank` 昇順に並べて提示する表示。`similarity` の数値は含まない。 |
| ローディング表示 | `loading_indicator` | 送信から応答までの処理中であることを示す表示。 |
| エラー表示 | `error_message` | HTTP クラス単位で切り分けた日本語のエラー文言の表示。`code`・英語 message を含まない。 |
| 初期状態 | `initial_state` | 未入力・未送信で、推薦一覧でもエラーでもないことが分かる開始時の表示。 |

## トレーサビリティ

### 🔵Rule（discovery）→ EARS 要件

| discovery の 🔵Rule | EARS 要件 |
| --- | --- |
| Rule 1: 好み入力は自然文をそのまま送れる | R-1・R-2・R-3・R-4 |
| Rule 2: 近い順を主役に、`similarity` 数値は出さない | R-5・R-6・R-7 |
| Rule 3: backend の順序・件数・種別を忠実に提示 | R-8・R-9・R-10・R-11 |
| Rule 4: エラーを日本語で切り分けて提示 | R-12・R-13・R-14・R-15・R-16・R-17・R-18 |
| Rule 5: 送信中状態の観測・二重送信/stale 耐性 | R-19・R-20・R-21・R-22 |
| Rule 6: 初期/空状態・状態遷移のクリーンさ | R-23・R-24・R-25 |

### EARS 要件 → シナリオ（`acceptance.feature` の `@R-x`）

全 25 要件が `acceptance.feature` に1本以上のシナリオを持つ。全シナリオは UI 挙動のため `@e2e`
（本 feature に `@backend` シナリオは無い）。詳細な対応は `acceptance.feature` のタグを参照。

### 🟢Example（discovery）→ シナリオ（漏れ確認）

- Rule 1 の4例（一文送信／プレースホルダ／空でボタン無効／空白のみ→422 提示）→ R-1・R-2・R-3・R-4/R-12 のシナリオ。
- Rule 2 の4例（14件昇順／表示名+種別／僅差でも数値なし／負値でも破綻しない）→ R-5・R-7・R-6（2本）。
- Rule 3 の4例（14件欠落重複なし／順序一致・再ソートしない／種別の視覚区別／長い・特殊文字でも破綻しない）→ R-8・R-9・R-10・R-11。
- Rule 4 の7例（422／503／504／500／通信断／200 破損・items 欠落／内部詳細を出さない）→ R-12〜R-18。
- Rule 5 の3例（送信中ローディング＋永久スピナー回避／連打で1本／stale 破棄）→ R-19・R-21・R-20・R-22。
- Rule 6 の4例（初期状態／エラー→成功遷移／成功後 422 で前回一覧が残らない／エラー後の再送でクリア）→ R-23・R-24・R-25（2本）。
