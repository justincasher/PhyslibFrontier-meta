import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { test } from "node:test";
import { groupPages, readPage } from "./handbooks.js";

const page = (name, source, text = `# About ${name}\n\nRules.`) => ({ name, source, text });
const books = [
  { name: "Code", pages: [page("Basic.md", "physlib"), page("Task.md", "frontier"), page("CopyrightAndAuthors.md", "replaces")] },
  { name: "Paper", pages: [page("Paper.md", "frontier")] },
];

test("a page's title is its first heading, and is not repeated in its text", () => {
  const read = readPage(books[0], books[0].pages[0]);
  assert.deepEqual([read.title, read.body, read.href], ["About Basic.md", "Rules.", "#handbooks/Code%3ABasic.md"]);
  assert.deepEqual([readPage(books[0], page("Odd.md", "physlib", "No heading")).title, readPage(books[0], page("Odd.md", "physlib", "No heading")).body], ["Odd", "No heading"]);
});

test("every page is listed once, by topic, and one that no topic names is under Miscellaneous", () => {
  const more = [{ ...books[0], pages: [...books[0].pages, page("New.md", "frontier")] }, books[1]];
  assert.deepEqual(groupPages(more).map(({ name, pages }) => [name, pages.map((each) => each.name)]), [
    ["Start here", ["Basic.md"]],
    ["Explaining and crediting", ["CopyrightAndAuthors.md"]],
    ["Doing the task", ["Task.md", "Paper.md"]],
    ["Miscellaneous", ["New.md"]],
  ]);
});

// Physlib can add a page at any time, so its pages may be under Miscellaneous; ours are given a topic.
test("every page of PhyslibFrontier's own handbooks has a topic", () => {
  const handbooks = new URL("../../../../../Reviewer/handbooks/", import.meta.url);
  const names = readdirSync(handbooks, { withFileTypes: true }).filter((entry) => entry.isDirectory())
    .flatMap(({ name }) => readdirSync(new URL(`${name}/`, handbooks)))
    .filter((name) => name.endsWith(".md") && name !== "README.md");
  assert.ok(names.length);
  const own = groupPages([{ name: "Own", pages: names.map((name) => page(name, "frontier")) }]);
  assert.deepEqual(own.find(({ name }) => name === "Miscellaneous")?.pages.map(({ name }) => name) ?? [], [], "add these to TOPICS in handbooks.js");
});
