import assert from "node:assert/strict";
import { test } from "node:test";
import { countScenarios, ruleId, searchStages, stagesWithRules } from "./rules.js";

const scenario = (name, text) => ({ name, steps: [{ keyword: "Given", text }] });
const stages = stagesWithRules({
  features: [{ part: "Writer", name: "F", background: [], rules: [
    { name: "One rule", description: "", background: [], scenarios: [scenario("A", "a claim"), scenario("B", "a build")] },
    { name: "Two", description: "", background: [], scenarios: [scenario("C", "a vote")] },
  ] }],
  stages: [{ key: "waiting", name: "W", rules: [{ part: "Writer", index: 0 }] }, { key: "merged", name: "M", rules: [{ part: "Writer", index: 1 }] }, { key: "around", rules: [] }],
});

test("a rule keeps its id when others are added around it", () => {
  assert.equal(ruleId("Writer", "One rule: a change!", 4), "rule-writer-one-rule-a-change");
  assert.equal(ruleId("Core", "", 0), "rule-core-1");
});

test("searching keeps the situations that match, in their text or their rule's name", () => {
  assert.equal(stages.length, 2);
  const count = (query) => countScenarios(searchStages(stages, query).flatMap((stage) => stage.rules));
  assert.deepEqual([count(""), count("claim"), count("one rule"), count("nothing")], [3, 1, 2, 0]);
});
