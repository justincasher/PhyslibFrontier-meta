import assert from "node:assert/strict";
import { test } from "node:test";
import { firstSentence } from "./sentence.js";

test("the first sentence of a text, and the rest", () => {
  assert.deepEqual(firstSentence("One. Two `a. B` three. Four."), ["One.", "Two `a. B` three. Four."]);
  assert.deepEqual(firstSentence("Uses `x. Y` here. Then more."), ["Uses `x. Y` here.", "Then more."]);
  assert.deepEqual(firstSentence("**Before.** The checks run. More."), ["**Before.** The checks run.", "More."]);
  assert.deepEqual(firstSentence("Only one, in v4.2 files."), ["Only one, in v4.2 files.", ""]);
});
