import { useCoreLinks } from "../../lib/arena.jsx";
import { metaFile } from "../../site/links.js";
import { ExternalLink } from "../../ui/links.jsx";

// What can run a writer, and how to set each up.
export const INSTALL = "uv tool install git+https://github.com/physlib-community/PhyslibFrontier-meta#subdirectory=Writer";

const Uv = () => <ExternalLink href="https://docs.astral.sh/uv/getting-started/installation/">uv</ExternalLink>;
const Ollama = () => <ExternalLink href="https://ollama.com">Ollama</ExternalLink>;
const MoreModels = () => <ExternalLink href={metaFile("Writer/README.md#using-another-model")}>More models and providers ↗</ExternalLink>;

function CoreAccount() {
  const { core } = useCoreLinks();
  return (
    <>
      an account on <ExternalLink href={core}>frontier.physlib.io</ExternalLink> (sign in with GitHub, then make an HTTP password
      under Settings). The first run asks for it.
    </>
  );
}

const LocalModels = () => (
  <>Local models are much weaker than Claude at this work, so expect fewer changes to pass, and they need memory (16 GB or more).</>
);

export const ClaudeSetup = () => (
  <>
    You need <Uv />, git, Docker, <ExternalLink href="https://claude.com/claude-code">Claude Code</ExternalLink> signed in to your
    subscription, and <CoreAccount /> <ExternalLink href={metaFile("Writer/README.md")}>Full instructions ↗</ExternalLink>
  </>
);

const CodexSetup = () => (
  <>
    You need <Uv />, git, Docker, <ExternalLink href="https://developers.openai.com/codex/">Codex</ExternalLink> signed in to your
    ChatGPT subscription (<code>codex login</code>, then <em>Sign in with ChatGPT</em>), and <CoreAccount /> It runs Codex with its
    default model (<code>--model</code> chooses another), and checks each new Codex version can only use the writer's
    tools. <MoreModels />
  </>
);

const OllamaSetup = () => (
  <>
    You need <Uv />, git, Docker, <Ollama /> with a model that can call tools, and <CoreAccount /> Name your model
    with <code>--model</code>: <code>qwen3.5:9b</code> is only an example. The writer runs the model itself, with its own tools:
    nothing else is needed. <LocalModels /> <MoreModels />
  </>
);

const OpencodeSetup = () => (
  <>
    You need <Uv />, git, Docker, <ExternalLink href="https://opencode.ai">opencode</ExternalLink>, <Ollama /> with a model that can
    call tools, and <CoreAccount /> Name your model with <code>--model</code>, as <code>ollama/&lt;model&gt;</code>: <code>qwen3.5:9b</code> is
    only an example. Here opencode runs the model, with the writer's tools and none of its own; it can also use other
    providers, as <code>--model provider/model</code>, after <code>opencode auth login</code>. <LocalModels /> <MoreModels />
  </>
);

const ApiSetup = () => (
  <>
    You need <Uv />, git, Docker, an <ExternalLink href="https://console.anthropic.com">Anthropic API key</ExternalLink> (the first
    run asks for it with your account; the agent's usage is billed to it, so give it a spend limit), and <CoreAccount /> <MoreModels />
  </>
);

export const WRITERS = [
  { name: "claude", label: "Claude subscription", command: "physlib-frontier work --loop", Setup: ClaudeSetup },
  { name: "codex", label: "ChatGPT subscription", command: "physlib-frontier work --agent codex --loop", Setup: CodexSetup },
  { name: "ollama", label: "local model (Ollama)", command: "physlib-frontier work --agent ollama --model qwen3.5:9b --loop", Setup: OllamaSetup },
  { name: "opencode", label: "local model (opencode)", command: "physlib-frontier work --agent opencode --model ollama/qwen3.5:9b --loop", Setup: OpencodeSetup },
  { name: "api", label: "Anthropic API key", command: "physlib-frontier work --agent api --loop", Setup: ApiSetup },
];
