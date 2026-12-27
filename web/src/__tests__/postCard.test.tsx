import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CardPreview } from "@/components/preview";

/** A yes covers the exact words and pictures, so the card has to show all of them. */
describe("a post's card shows everything a yes covers", () => {
  const html = (preview: Record<string, unknown>) =>
    renderToStaticMarkup(<CardPreview preview={preview} payload={{}} currency={null} />);

  it("shows the picture and every part of a thread", () => {
    const out = html({
      platform: "x",
      text: "The first part",
      thread: ["The second part", "The third part"],
      media: [{ kind: "image", url: "https://files.example/cup.png", alt_text: "A blue cup" }],
    });
    for (const part of ["The first part", "The second part", "The third part", "https://files.example/cup.png"])
      expect(out).toContain(part);
  });

  it("says so when a file can't be shown, and shows nothing for no files", () => {
    expect(html({ text: "Words", media: [{ kind: "image" }] })).toContain("can&#x27;t be shown here");
    expect(html({ text: "Words", media: [] })).not.toContain("shown here");
  });
});
