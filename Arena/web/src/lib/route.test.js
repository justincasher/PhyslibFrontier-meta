import assert from "node:assert/strict";
import { test } from "node:test";
import { parseRoute, withOrigin } from "./route.js";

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
  for (const old of ["activity", "board", "progress", "directions", "papers"]) assert.equal(at(`#${old}`)[0], "workflow", old);
});

test("a goal and the form to propose one belong to the list the reader came from", () => {
  const from = (origin, hash) => { const { page, area } = withOrigin(parseRoute(hash), origin); return [page, area]; };
  assert.deepEqual(from("goals", "#question/a"), ["entry", "goals"]);
  assert.deepEqual(from("goals", "#submit"), ["goals", "goals"]);
  assert.deepEqual(from(undefined, "#submit"), ["workflow", "workflow"]);
  assert.equal(withOrigin(parseRoute("#workflow"), "goals").origin, "workflow");
  assert.equal(at("#review")[0], "maintainer");
});

test("anything else is the home page", () => {
  for (const hash of ["#nothing", "#constructor", "#%", "#question/%E0%A4%A"]) assert.ok(["home", "entry"].includes(at(hash)[0]), hash);
});
