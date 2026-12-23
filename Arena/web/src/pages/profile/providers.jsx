import { ExternalLink } from "../../ui/links.jsx";

// Whose API keys a reviewer can use, what each one's keys look like (to catch a key pasted under
// the wrong one), and how to make one with a spend limit.
export const PROVIDERS = {
  anthropic: {
    name: "Anthropic", label: "Anthropic (Claude)", pattern: /^sk-ant-[A-Za-z0-9_-]{20,}$/, placeholder: "sk-ant-…",
    steps: <>In the <ExternalLink href="https://console.anthropic.com/settings/workspaces">Anthropic Console</ExternalLink>, create a workspace for PhyslibFrontier, set its monthly spend limit, and create an API key in it. Anthropic</>,
  },
  openai: {
    name: "OpenAI", label: "OpenAI (GPT)", pattern: /^sk-(?!ant-)[A-Za-z0-9_-]{20,}$/, placeholder: "sk-proj-…",
    steps: <>In the <ExternalLink href="https://platform.openai.com/settings/organization/projects">OpenAI dashboard</ExternalLink>, create a project for PhyslibFrontier, give it a spend limit, and create an API key in it. OpenAI</>,
  },
};
