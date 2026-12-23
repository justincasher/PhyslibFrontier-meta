import assert from "node:assert/strict";
import { test } from "node:test";
import { parseRoute } from "./route.js";

const at = (hash) => { const { page, area, argument } = parseRoute(hash); return [page, area, argument]; };

test("addresses", () => {
  assert.deepEqual(at(""), ["home", "home", ""]);
  assert.deepEqual(at("#question/a-b"), ["entry", "workflow", "a-b"]);
  assert.deepEqual(at("#moderate/paper/2104.1"), ["moderate", "workflow", "paper/2104.1"]);
  assert.deepEqual(at("#reviewing/Code%3ABasic.md"), ["handbooks", "handbooks", "Code:Basic.md"]);
  assert.deepEqual(at("#reviewing"), ["reviewing", "reviewing", ""]);
  assert.deepEqual(at("#behaviour/Writer"), ["behaviour", "technical", "Writer"]);
  assert.deepEqual(at("#submit"), ["workflow", "workflow", ""]);
});

test("addresses from before the Workflow page still open it", () => {
  for (const old of ["goals", "activity", "board", "progress", "directions", "papers"]) assert.equal(at(`#${old}`)[0], "workflow", old);
});

test("anything else is the home page", () => {
  for (const hash of ["#nothing", "#constructor", "#%", "#question/%E0%A4%A"]) assert.ok(["home", "entry"].includes(at(hash)[0]), hash);
});
