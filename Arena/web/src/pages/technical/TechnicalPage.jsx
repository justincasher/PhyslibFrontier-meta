import { useCoreLinks } from "../../lib/arena.jsx";
import { LITERATURE_LINKS, META, PHYSLIB, metaFile } from "../../site/links.js";
import { ExternalLink } from "../../ui/links.jsx";
import Markdown, { Inline } from "../../ui/Markdown.jsx";
import Guide, { Section } from "../about/Guide.jsx";
import { useReviewing } from "../reviewing/useReviewing.jsx";
import { firstSentence } from "./sentence.js";

function Check({ check }) {
  const [first, rest] = firstSentence(check.checks);
  return (
    <details className="ci-check">
      <summary><code>{check.name}</code><span><Inline base={check.url}>{first}</Inline></span></summary>
      <div>
        {rest && <p><Inline base={check.url}>{rest}</Inline></p>}
        <p className="guide-note">{check.origin && <>From: <Inline>{check.origin.replaceAll("`", "")}</Inline> · </>}<ExternalLink href={check.url}>See the script ↗</ExternalLink></p>
      </div>
    </details>
  );
}

function Instructions({ prompts }) {
  return prompts.map((prompt) => (
    <details key={prompt.name} className="ci-check prompt">
      <summary><span>{prompt.name}</span></summary>
      <div>
        <p className="guide-note"><ExternalLink href={prompt.edit_url}>Suggest an edit ↗</ExternalLink> · <ExternalLink href={prompt.url}>View on GitHub ↗</ExternalLink></p>
        <div className="md"><Markdown base={prompt.url}>{prompt.text}</Markdown></div>
      </div>
    </details>
  ));
}

function Files() {
  const { core } = useCoreLinks();
  return (
    <Section title="Where goals are kept" id="technical-files">
      <p>In the PhyslibFrontier repository on the <ExternalLink href={core}>Core server</ExternalLink>. The agents only ever read the repository, so what you see here is exactly what they work from.</p>
      <ul>
        <li>A question is <code>Questions/&lt;id&gt;/Question.md</code>. Its evidence is in <code>Questions/&lt;id&gt;/Evidence/</code>: <code>Basic.md</code> for physicists, <code>Challenge.lean</code> stating the question in Lean as lemmas left unproved, and <code>Solution.lean</code> proving those same lemmas. The reviewer servers check that the two state exactly the same lemmas.</li>
        <li>A direction is <code>Directions/&lt;id&gt;.md</code>.</li>
        <li>A paper is <code>Papers/&lt;arXiv id&gt;/</code>. Writers link its results to the library in its <code>links.jsonl</code> (the <ExternalLink href={LITERATURE_LINKS}>Literature Links</ExternalLink> format).</li>
      </ul>
    </Section>
  );
}

function Suggest({ excluded }) {
  return (
    <Section title="Suggest a change to the review" id="suggest-title">
      <ul>
        <li><strong>PhyslibFrontier's own pages, the instructions and the CI checks</strong> are in <ExternalLink href={META}>PhyslibFrontier-meta</ExternalLink>. A new page is a new file in a handbook's folder; a new CI check is a new script in <code>Reviewer/CI-scripts</code>.</li>
        <li><strong>Physlib's pages</strong> are part of <ExternalLink href={`${PHYSLIB}/tree/master/docs/ContributionHandbook`}>Physlib's contribution handbook</ExternalLink>, and are changed there. To replace one only for PhyslibFrontier, add a page with the same name to the Code handbook; to leave one out, add it to <code>physlib_exclude</code> in <ExternalLink href={metaFile("Reviewer/reviewer.toml")}><code>reviewer.toml</code></ExternalLink>{excluded.length > 0 && ` (left out now: ${excluded.join(", ")})`}.</li>
        <li><strong>Once merged</strong>, the reviewer servers and every writer use the new version within minutes.</li>
      </ul>
    </Section>
  );
}

// What few need, exactly: linked from the pages of About, but not in the header's menu.
export default function TechnicalPage() {
  const { reviewing, missing } = useReviewing();
  return (
    <Guide view="technical" title="Technical details" lead="For people working on the tools, or finding out exactly why a change was sent back.">
      {missing}
      <Section title="How it behaves" id="technical-behaviour">
        <p>What the writers, the reviewer and the Core do in each situation. Every situation is also a test, run against the real code. <a href="#behaviour">See every situation</a></p>
      </Section>
      <Section title="CI checks" id="technical-ci">
        <p>Scripts that decide a rule for certain, without judgement. They run in order, in a sandbox with no network, on the files the change adds or modifies. Each must pass.</p>
        <div className="ci-list">{reviewing?.ci.map((check) => <Check key={check.name} check={check} />)}</div>
      </Section>
      <Section title="The reviewers' instructions" id="technical-prompts">
        <p>What each AI reviewer is told about how to judge, besides its page{reviewing?.model && ` (the model is ${reviewing.model})`}.</p>
        <div className="ci-list">{reviewing && <Instructions prompts={reviewing.prompts} />}</div>
      </Section>
      <Files />
      <Suggest excluded={reviewing?.physlib_exclude || []} />
    </Guide>
  );
}
