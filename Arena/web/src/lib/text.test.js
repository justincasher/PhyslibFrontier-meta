import assert from "node:assert/strict";
import { test } from "node:test";
import { highlightLean } from "./lean.js";
import { splitMath } from "./math.js";
import { creditFacts, facets, parts } from "./goals.js";

test("maths is found between its marks, and the rest is kept", () => {
  const pieces = splitMath("Mass $m$ and $$x^2$$.");
  assert.deepEqual(pieces.filter((piece) => piece.tex !== undefined).map((piece) => [piece.tex, piece.display]), [["m", false], ["x^2", true]]);
  assert.deepEqual(splitMath("costs $5").map((piece) => piece.text).join(""), "costs $5");
});

test("highlighting Lean changes nothing in it", () => {
  const source = "/-- Doc -/\ntheorem foo (n : ℕ) : n = n := by\n  simp $ \"s\" -- c\n  sorry";
  const pieces = highlightLean(source);
  assert.equal(pieces.map((piece) => piece.text).join(""), source);
  const kinds = Object.fromEntries(pieces.filter((piece) => piece.kind).map((piece) => [piece.text, piece.kind]));
  assert.deepEqual([kinds.theorem, kinds.foo, kinds.sorry, kinds["-- c"]], ["keyword", "declaration", "sorry", "comment"]);
});

test("a goal's file: its text, folder, reference and credit", () => {
  const { body, credit } = parts("# T\n\nWhy?\n\nPhyslib folder: relativity, cosmology\nReference: https://a.org/x\n\n---\n\nProposed by [@ada](https://github.com/ada) on PhyslibArena, 2026-12-20.");
  const { summary, reference, tags } = facets(body);
  assert.deepEqual([summary, reference, tags], ["Why?", "https://a.org/x", ["relativity", "cosmology"]]);
  assert.match(creditFacts(credit).join(" "), /ada/);
});
