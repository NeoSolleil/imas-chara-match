/** キャラクター種別（アイドル／プロデューサー）。backend 契約 §5.2 と一致。 */
export type CharacterKind = "idol" | "producer";

/** 種別を画面表示用の日本語ラベルへ写像する（R-7・R-10）。色分けは styling で別途行う。 */
export function characterKindLabel(kind: CharacterKind): "アイドル" | "プロデューサー" {
  switch (kind) {
    case "idol":
      return "アイドル";
    case "producer":
      return "プロデューサー";
    default: {
      const exhaustive: never = kind;
      return exhaustive;
    }
  }
}
