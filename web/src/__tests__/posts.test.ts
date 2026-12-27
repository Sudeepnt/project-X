import { describe, expect, it } from "vitest";
import { forBox, lengthNote, needsPicture, postState, stateOf, takesFiles, textLength } from "@/components/posts/words";
import type { PlatformInfo } from "@/lib/types";

const platform = (key: string, limit: number, ...formats: string[]) =>
  ({ key, label: key, text_limit: limit, formats: formats.map((f) => ({ key: f, label: f })) }) as PlatformInfo;
const x = platform("x", 280, "text_post", "thread", "feed_image");
const instagram = platform("instagram", 2200, "vertical_video", "feed_image", "carousel");
const youtube = platform("youtube", 5000, "long_video", "vertical_video");

describe("how a post is counted", () => {
  it("counts like X does: links are 23, emoji and Asian letters are two", () => {
    expect(textLength("x", "hello")).toBe(5);
    expect(textLength("x", `see https://example.com/${"a".repeat(200)}`)).toBe(27);
    expect(textLength("x", "日本")).toBe(4);
    expect(textLength("x", "☕ ok")).toBe(5);
    expect(textLength("bluesky", "日本")).toBe(2);
  });
  it("says a long one becomes a thread where that works, and is too long elsewhere", () => {
    expect(lengthNote(x, "short")).toBeNull();
    expect(lengthNote(x, "a".repeat(300))).toContain("thread of about 2");
    expect(lengthNote(instagram, "a".repeat(2210))).toContain("10 letters too long");
  });
});

describe("where a post can go", () => {
  it("knows who needs a picture and who takes which file", () => {
    expect([x, instagram, youtube].map(needsPicture)).toEqual([false, true, true]);
    expect(takesFiles(instagram, [{ kind: "image" }])).toBe(true);
    expect(takesFiles(youtube, [{ kind: "image" }])).toBe(false);
    expect(takesFiles(youtube, [{ kind: "video" }])).toBe(true);
  });
});

describe("what the screen says", () => {
  it("has words for every state, and never breaks on a new one", () => {
    for (const s of ["writing", "to_approve", "by_hand", "missed", "unsure", "failed", "published"])
      expect(stateOf(s).word).not.toBe(s);
    expect(stateOf("something_new").word).toBe("something new");
    expect(postState({ status: "failed", outcome_unknown: true }).word).toBe("Did it go out?");
  });
  it("fills the date box in the person's own clock", () => {
    expect(forBox(new Date(2026, 11, 5, 9, 5))).toBe("2026-12-05T09:05");
  });
});
