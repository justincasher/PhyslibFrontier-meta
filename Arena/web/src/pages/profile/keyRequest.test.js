import assert from "node:assert/strict";
import { test } from "node:test";
import { PUBLIC_KEY, keyRequest } from "./keyRequest.js";

const KEY = `${"a".repeat(41)}+/=`;

test("the issue names the reviewer and has the line to add", () => {
  assert.ok(PUBLIC_KEY.test(KEY) && !PUBLIC_KEY.test(KEY.slice(1)) && !PUBLIC_KEY.test(`${KEY}\n"`));
  const query = new URLSearchParams(keyRequest("ada", KEY, false));
  assert.equal(query.get("title"), "Trusted reviewer key for @ada");
  assert.ok(query.get("body").includes(`  { login = "ada", public_key = "${KEY}" },`));
  assert.ok(!query.get("body").includes("this computer too"));
  assert.ok(keyRequest("ada", KEY, true).includes("this+computer+too"));
});
