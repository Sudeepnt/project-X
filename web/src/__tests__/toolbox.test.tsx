import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { defaults, missing, OptionsForm, sent, shown, type Values } from "@/components/toolbox/options";
import type { Tool } from "@/components/toolbox/types";
import { accepts, choiceWord, factRows, howMany, sizeWord } from "@/components/toolbox/words";

const split: Tool = {
  key: "pdf.split",
  group: "pdf",
  title: "Split a PDF",
  blurb: "One PDF becomes several.",
  takes: ["pdf"],
  takes_words: "PDF",
  files: [1, 1],
  gives: "files",
  keywords: [],
  ready: true,
  waits: false,
  options: {
    required: [],
    properties: {
      into: {
        type: "string",
        title: "How to split",
        enum: ["single_pages", "equal_parts", "ranges"],
        default: "single_pages",
      },
      pages_each: {
        type: "integer",
        title: "Pages in each part",
        default: 2,
        minimum: 1,
        when: { into: "equal_parts" },
      },
      ranges: {
        type: "string",
        title: "Page ranges",
        description: "Like 1-3, 4-10.",
        default: "",
        when: { into: "ranges" },
      },
    },
  },
};
const lock: Tool = {
  ...split,
  key: "pdf.lock",
  title: "Put a password on a PDF",
  options: { required: ["password"], properties: { password: { type: "string", title: "Password", secret: true } } },
};

function Form({ tool }: { tool: Tool }) {
  const [values, setValues] = useState<Values>(() => defaults(tool));
  return (
    <>
      <OptionsForm tool={tool} values={values} onChange={setValues} />
      <output>{JSON.stringify(sent(tool, values))}</output>
    </>
  );
}

describe("a tool's options, drawn from what the server says it asks for", () => {
  it("asks only what matters now, and sends only that", () => {
    render(<Form tool={split} />);
    expect(screen.getByLabelText("How to split")).toHaveValue("single_pages");
    expect(screen.getByRole("option", { name: "Equal parts" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Page ranges")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent('{"into":"single_pages"}');

    fireEvent.change(screen.getByLabelText("How to split"), { target: { value: "ranges" } });
    expect(screen.queryByLabelText("Pages in each part")).toBeNull();
    fireEvent.change(screen.getByLabelText("Page ranges"), { target: { value: "1-2, 3" } });
    expect(screen.getByText("Like 1-3, 4-10.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent('{"into":"ranges","ranges":"1-2, 3"}');
  });

  it("hides what is typed into a secret option, and says what is still missing", () => {
    render(<Form tool={lock} />);
    expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
    expect(missing(lock, {})).toBe("Fill in “Password”.");
    expect(missing(lock, { password: "s3cret" })).toBeNull();
    expect(missing(split, defaults(split))).toBeNull();
  });

  it("an option can wait on one of several values", () => {
    expect(shown({ when: { make: ["password", "PIN"] } }, { make: "PIN" })).toBe(true);
    expect(shown({ when: { make: ["password", "PIN"] } }, { make: "number" })).toBe(false);
  });
});

describe("the words around a tool", () => {
  it("reads choices, sizes and file kinds as a person would say them", () => {
    expect(choiceWord("single_pages")).toBe("Single pages");
    expect(choiceWord("png")).toBe("PNG");
    expect(choiceWord("X% of Y")).toBe("X% of Y");
    expect(choiceWord("Title Case")).toBe("Title Case");
    expect(sizeWord(900)).toBe("900 bytes");
    expect(sizeWord(2048)).toBe("2 KB");
    expect(sizeWord(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(accepts(split)).toBe(".pdf");
    expect(accepts({ ...split, takes: ["jpg", "png"] })).toBe(".jpg,.jpeg,.png");
    expect(accepts({ ...split, takes: ["*"] })).toBeUndefined();
    expect(howMany(split)).toBe("One file");
    expect(howMany({ ...split, files: [2, 30] })).toBe("2 to 30 files");
    expect(howMany({ ...split, files: [1, 60] })).toBe("Up to 60 files");
  });

  it("lays facts out as rows, a line for each record in a list", () => {
    expect(factRows({ pages: 3, locked: false, title: null, working_days: 19.5 })).toEqual([
      ["Pages", "3"],
      ["Locked", "No"],
      ["Title", "—"],
      ["Working days", "19.5"],
    ]);
    expect(factRows({ colours: [{ colour: "#c81e1e", share: "65%" }], holidays: [] })).toEqual([
      ["Colours 1", "colour: #c81e1e · share: 65%"],
      ["Holidays", "None"],
    ]);
  });
});
