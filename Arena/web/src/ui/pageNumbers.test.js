import assert from "node:assert/strict";
import { test } from "node:test";
import { pageNumbers } from "./pageNumbers.js";

test("page numbers, with gaps once there are many", () => {
  assert.deepEqual(pageNumbers(1, 1), [1]);
  assert.deepEqual(pageNumbers(3, 7), [1, 2, 3, 4, 5, 6, 7]);
  assert.deepEqual(pageNumbers(4, 12), [1, 2, 3, 4, 5, null, 12]);
  assert.deepEqual(pageNumbers(5, 12), [1, null, 4, 5, 6, null, 12]);
  assert.deepEqual(pageNumbers(9, 12), [1, null, 8, 9, 10, 11, 12]);
});
