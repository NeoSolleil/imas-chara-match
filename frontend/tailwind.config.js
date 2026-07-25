/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // 役割トークン（マジック値をコンポーネントに散らさず config に集約・design スキル）
        primary: "#4338ca", // 主要ボタン・強調（indigo 系・白背景で AA 以上のコントラスト）
        surface: "#f8fafc", // パネル・カード背景（淡いグレー）
        text: "#1e293b", // 本文テキスト
        muted: "#64748b", // 補助テキスト・プレースホルダ
        // 種別色（R-10 アイドル / プロデューサーの視覚区別・十分に異なる色相）
        idol: "#db2777", // アイドル（ローズ系）
        producer: "#0f766e", // プロデューサー（ティール系）
        // 状態色（エラー表示・R-12〜R-18）。種別色 idol を流用せず役割トークンに分離する
        danger: "#dc2626", // エラー文言（red-600・白背景で AA 以上のコントラスト）
        "danger-surface": "#fef2f2", // エラー領域の淡い背景（red-50）
      },
    },
  },
  plugins: [],
};
