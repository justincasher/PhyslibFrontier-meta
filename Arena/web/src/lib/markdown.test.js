import assert from "node:assert/strict";
import { test } from "node:test";
import { parseInline, parseMarkdown } from "./markdown.js";

const BASE = "https://example.org/docs/";

test("a line's code, bold, links and maths", () => {
  assert.deepEqual(parseInline("a `b` **c `d`** [e](f.md) $x_1$", BASE), [
    { type: "text", text: "a " }, { type: "code", text: "b" }, { type: "text", text: " " },
    { type: "bold", pieces: [{ type: "text", text: "c " }, { type: "code", text: "d" }] }, { type: "text", text: " " },
    { type: "link", text: "e", href: "https://example.org/docs/f.md" }, { type: "text", text: " " }, { type: "text", text: "$x_1$" },
  ]);
});

test("only web addresses become links", () => {
  for (const target of ["javascript:alert", "data:text/html,x", "#section"]) {
    assert.deepEqual(parseInline(`[x](${target})`, BASE), [{ type: "text", text: "x" }]);
  }
});

test("blocks", () => {
  const blocks = parseMarkdown("# Title\n\nOne\ntwo\n\n<a id=\"x\"></a>\n\n> q\n> r\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```lean\nx\n```\n");
  assert.deepEqual(blocks, [
    { type: "heading", level: 2, text: "Title" }, { type: "paragraph", text: "One two" }, { type: "quote", text: "q r" },
    { type: "table", rows: [["a", "b"], ["1", "2"]] }, { type: "code", language: "lean", text: "x" },
  ]);
});

test("lists: wrapped lines, nested lists and paragraphs in an item", () => {
  const [list, after] = parseMarkdown("3. one\n   wrapped\n   - inner\n     more\n\n   para\n\n4. two\n\nAfter");
  assert.deepEqual([list.ordered, list.start, list.items.length], [true, 3, 2]);
  assert.equal(list.items[0].text, "one wrapped");
  assert.equal(list.items[0].children[0].items[0].text, "inner more");
  assert.deepEqual(list.items[0].children[1], { type: "paragraph", text: "para" });
  assert.deepEqual(after, { type: "paragraph", text: "After" });
});

test("unfinished or odd text always ends", () => {
  for (const text of ["```", "|", "- ", ">", "<x", "1.", "#", "\n\n  \n", "- a\n\n\n- b", "* **"]) assert.ok(Array.isArray(parseMarkdown(text)), text);
});
