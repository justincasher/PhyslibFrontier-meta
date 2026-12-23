import assert from "node:assert/strict";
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

test("every page is listed once, by topic, and one that no topic names is under More", () => {
  const more = [{ ...books[0], pages: [...books[0].pages, page("New.md", "frontier")] }, books[1]];
  assert.deepEqual(groupPages(more).map(({ name, pages }) => [name, pages.map((each) => each.name)]), [
    ["Start here", ["Basic.md"]],
    ["Explaining and crediting", ["CopyrightAndAuthors.md"]],
    ["Doing the task", ["Task.md", "Paper.md"]],
    ["More", ["New.md"]],
  ]);
});
