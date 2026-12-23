// The behaviour files' rules, in the order a change meets them (Behaviour/Stages.toml).

// A rule's id on the page, from its name, so a link to it keeps working when rules are added around it.
export function ruleId(part, name, index) {
  const slug = (name || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 60).replace(/^-+|-+$/g, "");
  return `rule-${part.toLowerCase()}-${slug || index + 1}`;
}

function describe(feature, index) {
  const rule = feature.rules[index];
  return {
    id: ruleId(feature.part, rule.name, index),
    part: feature.part, editUrl: feature.edit_url,
    name: rule.name || feature.name, description: rule.description,
    background: [...feature.background, ...rule.background],
    scenarios: rule.scenarios,
    search: `${rule.name} ${feature.part} ${rule.description}`.toLowerCase(),
  };
}

export function stagesWithRules({ features, stages = [] }) {
  const byPart = Object.fromEntries(features.map((feature) => [feature.part, feature]));
  return stages.filter((stage) => stage.rules.length)
    .map((stage) => ({ ...stage, rules: stage.rules.map(({ part, index }) => describe(byPart[part], index)) }));
}

export const countScenarios = (rules) => rules.reduce((sum, rule) => sum + rule.scenarios.length, 0);

// The stages with only the situations that have every word searched for, in their own text or in
// their rule's; rules and stages left with none go too.
export function searchStages(stages, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return stages;
  const matches = (rule) => (scenario) => {
    const text = [scenario.name, ...scenario.steps.map((step) => step.text)].join(" ").toLowerCase();
    return words.every((word) => text.includes(word) || rule.search.includes(word));
  };
  return stages
    .map((stage) => ({
      ...stage,
      rules: stage.rules.map((rule) => ({ ...rule, scenarios: rule.scenarios.filter(matches(rule)) })).filter((rule) => rule.scenarios.length),
    }))
    .filter((stage) => stage.rules.length);
}
