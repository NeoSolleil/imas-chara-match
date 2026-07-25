Feature: 推薦 UI（Recommendation UI・最小 Web UI）

  765プロのファンが、ブラウザで自分の言葉の好み入力を送ると、
  意味的に近い順（rank）に並んだキャラクター一覧を受け取れる。
  similarity の数値は見せず、順位という事実だけで「近い順」を伝える。

  対応要件: specs/0002-recommendation-ui/requirements.md（R-1〜R-25）
  接続先 backend 契約: specs/0001-preference-recommendation/design.md §5（変更不可）
  本 feature はすべて UI 挙動のため、シナリオはすべて @e2e（@backend は無い）。
  DoD は vitest ＋ 実 backend での手動目視までで playwright-bdd の配線は別タスクだが、
  Gherkin の一次著作は本段階の1回のみのため、E2E 実行を見据えて書く。

  Background:
    Given 推薦画面が表示されている

  Rule: 好み入力は自然文をそのまま送れる（UI は業務ルールを再実装しない）（R-1〜R-4）

    @R-1 @e2e
    Scenario: 自然文の好み入力を送信すると推薦一覧が表示される
      Given 好み入力欄に「努力家で不器用だけど芯が強い子」が入力されている
      When 好み入力を送信する
      Then 入力文字列が加工されずそのまま backend へ送信される
      And backend が返した推薦一覧が表示される

    @R-2 @e2e
    Scenario: 入力欄は自由記述だと分かるプレースホルダを示す
      When 推薦画面を初めて開く
      Then 好み入力欄に自然文の例を示すプレースホルダが表示される
      And 選択肢の一覧は提示されない

    @R-3 @e2e
    Scenario: 空入力では送信ボタンが無効で無駄なリクエストを送らない
      Given 好み入力欄が空（前後の空白を除いて0文字）である
      Then 送信ボタンは無効である
      And リクエストは送信されない

    @R-4 @e2e
    Scenario: UI は空白・長さ・正規化を判定せず入力をそのまま送信する
      Given 好み入力欄に、UI の前後空白除去では取り除かれない不可視文字のみが入力されている
      When 好み入力を送信する
      Then UI は入力を事前に弾かず、入力をそのまま backend へ送信する

  Rule: 結果は近い順（rank）を主役に見せ、similarity の数値は出さない（R-5〜R-7）

    @R-5 @e2e
    Scenario: 推薦一覧は rank 昇順で1位を最上部に縦に並べる
      Given backend が rank 1 から 14 までの推薦を返す
      When 有効な好み入力を送信する
      Then 推薦一覧は rank の昇順に縦に並ぶ
      And rank 1 の項目が最上部に表示される

    @R-7 @e2e
    Scenario: 各項目に表示名とキャラクター種別が表示される
      Given backend が14件の推薦を返す
      When 有効な好み入力を送信する
      Then 各項目に display_name が表示される
      And 各項目にキャラクター種別（アイドル／プロデューサー）が表示される

    @R-6 @e2e
    Scenario: 僅差の類似度でも数値を出さないので差が誇張されない
      Given backend が similarity 0.21・0.19・0.18 の僅差を含む推薦を返す
      When 有効な好み入力を送信する
      Then 推薦一覧のどの項目にも similarity の数値は表示されない
      And 順位（rank）のみが表示される

    @R-6 @e2e
    Scenario: 類似度が負値のキャラクターがいても表示は破綻しない
      Given backend が similarity に負値を含む推薦を返す
      When 有効な好み入力を送信する
      Then 推薦一覧のどの項目にも similarity の数値は表示されない
      And 負値の項目も順位どおりに崩れず表示される

  Rule: backend の順序・件数・種別を忠実に提示する（UI で再ソート・加工しない）（R-8〜R-11）

    @R-8 @e2e
    Scenario: 成功時は返った全件を欠落も重複もなく表示する
      Given backend が14件の推薦を返す
      When 有効な好み入力を送信する
      Then 推薦一覧の件数は14件である
      And 推薦一覧に同一の識別子が2回以上現れない

    @R-9 @e2e
    Scenario: 表示順は backend の rank と一致し UI で再ソートしない
      Given backend が rank 1 から 14 までの順序で推薦を返す
      When 有効な好み入力を送信する
      Then 推薦一覧の表示順は backend が返した rank の順序と一致する

    @R-10 @e2e
    Scenario: アイドルとプロデューサーが視覚的に区別できる
      Given backend が producer 1名を含む14件の推薦を返す
      When 有効な好み入力を送信する
      Then producer の項目が idol の項目と視覚的に区別できる形で表示される

    @R-11 @e2e
    Scenario: 表示名が長い・特殊文字を含んでもレイアウトが崩れない
      Given backend が長い display_name と特殊文字を含む display_name の項目を返す
      When 有効な好み入力を送信する
      Then すべての項目が折返し等で表示され、レイアウトが崩れない

  Rule: エラーを、ユーザーの次の行動が変わる形で日本語に切り分けて提示する（R-12〜R-18）

    @R-12 @e2e
    Scenario: 422 は入力を直すよう促す日本語を入力欄の近くに出す
      Given 好み入力欄に入力があり送信された
      When backend が 422 を返す
      Then 入力を直すよう促す日本語の案内が好み入力欄の近くに表示される
      And 推薦一覧は表示されない

    @R-13 @e2e
    Scenario: 503 は一時的に利用できない旨と再試行を促す
      Given 有効な好み入力が送信された
      When backend が 503 を返す
      Then 一時的に利用できない旨と時間をおいた再試行を促す日本語が表示される

    @R-14 @e2e
    Scenario: 504 は時間内に応答がなかった旨と再試行を促す
      Given 有効な好み入力が送信された
      When backend が 504 を返す
      Then 時間内に応答がなかった旨と再試行を促す日本語が表示される

    @R-15 @e2e
    Scenario: 500 は想定外のエラーとして汎用の日本語を出す
      Given 有効な好み入力が送信された
      When backend が 500 を返す
      Then 想定外のエラーである旨の汎用の日本語が表示される

    @R-16 @e2e
    Scenario: 通信断は backend エラーと区別して通信失敗を伝える
      Given 有効な好み入力が送信された
      When backend への到達に失敗する（HTTP ステータスを伴わない失敗）
      Then 通信に失敗した旨の日本語が表示される
      And 画面は空白のまま無反応にならない

    @R-17 @e2e
    Scenario: 200 でも本文が壊れていれば想定外エラーへ落とす
      Given 有効な好み入力が送信された
      When backend が 200 で items を欠く壊れた本文を返す
      Then パース失敗は握りつぶされず、想定外のエラーである旨の汎用の日本語が表示される

    @R-18 @e2e
    Scenario: エラー表示に backend の内部詳細を出さない
      Given 有効な好み入力が送信された
      When backend が code と英語 message を含むエラーを返す
      Then 画面に backend の英語 message・code・スタックトレースは表示されない

  Rule: 送信中の状態が観測でき、二重送信・古い応答で破綻しない（R-19〜R-22）

    @R-19 @e2e
    Scenario: 送信中はローディングが表示される
      Given 有効な好み入力が入力されている
      When 好み入力を送信し応答が保留されている
      Then ローディング表示が出る
      And 推薦一覧もエラー表示も出ていない

    @R-21 @e2e
    Scenario: 応答を受け取るとローディングが解消する
      Given 好み入力を送信しローディングが表示されている
      When backend が応答（成功またはエラー）を返す
      Then ローディング表示が消える

    @R-20 @e2e
    Scenario: 送信ボタンを連打してもリクエストは1本だけ
      Given 有効な好み入力が入力されている
      When 送信ボタンを応答が返る前に続けて2回押す
      Then backend への推薦リクエストは1回だけ送信される

    @R-22 @e2e
    Scenario: 応答前に再送すると古い応答が新しい結果を上書きしない
      Given 好み入力を送信し、その応答がまだ返っていない
      When 入力を書き換えて再度送信する
      Then 先に送ったリクエストの応答が届いても推薦一覧は上書きされない
      And 最新のリクエストの結果のみが表示される

  Rule: 初期状態・空状態・状態遷移がクリーン（前回の結果／エラーが残留しない）（R-23〜R-25）

    @R-23 @e2e
    Scenario: 初回表示は初期状態と分かる
      When 推薦画面を初めて開く
      Then 推薦一覧でもエラー表示でもない初期状態であることが分かる表示が出る

    @R-24 @e2e
    Scenario: エラー状態から成功へ遷移するとエラーが消え一覧が出る
      Given 直前の送信でエラー表示が出ている
      When 新たな好み入力を送信し backend が推薦を返す
      Then エラー表示が消える
      And 推薦一覧が表示される

    @R-25 @e2e
    Scenario: 成功後に 422 経路へ戻ると前回の一覧が残らない
      Given 直前の送信が成功し推薦一覧が表示されている
      When 新たな送信に対して backend が 422 を返す
      Then 前回の推薦一覧は表示されない
      And 入力を直すよう促す日本語の案内が表示される

    @R-25 @e2e
    Scenario: エラー後に再送すると前回のエラーがクリアされる
      Given 直前の送信でエラー表示が出ている
      When 新たな好み入力を送信する
      Then 前回のエラー表示はクリアされ、新しい結果またはエラーに置き換わる
