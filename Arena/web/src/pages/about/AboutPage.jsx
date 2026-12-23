import { useCoreLinks } from "../../lib/arena.jsx";
import { DISCUSSION, META } from "../../site/links.js";
import { ExternalLink } from "../../ui/links.jsx";
import Guide, { Section, Steps } from "./Guide.jsx";

const STEPS = [
  { name: "Propose", href: "#propose", text: "A person suggests a goal, and a maintainer approves it." },
  { name: "Write", href: "#writer", text: "An AI on someone's computer works on it, in Lean." },
  { name: "Review", href: "#reviewing", text: "Every change is checked before it can merge." },
  { name: "Merge", href: "#workflow", text: "It joins the PhyslibFrontier library." },
];
const MAINTAINERS = [
  { name: "Justin Asher", login: "justincasher" },
  { name: "Sabrina Pasterski", login: "SabrinaPasterski" },
  { name: "Joseph Tooby-Smith", login: "jstoobysmith" },
];

function Team() {
  return (
    <Section title="Team" id="maintainers-title">
      <p>A maintainer reads every submission before it is added.</p>
      <ul className="team-maintainers" aria-label="Arena maintainers" role="list">
        {MAINTAINERS.map(({ name, login }) => (
          <li key={login} className="team-maintainer">
            <h3>{name}</h3>
            <ExternalLink href={`https://github.com/${login}`} aria-label={`${name} on GitHub`}>@{login}</ExternalLink>
          </li>
        ))}
      </ul>
    </Section>
  );
}

// What the Arena is, in a minute.
export default function AboutPage() {
  const { core, mirror } = useCoreLinks();
  return (
    <Guide view="about" title="Overview" lead="PhyslibArena is where people suggest what PhyslibFrontier should work on."
      next={<><a className="button primary" href="#workflow">See the work</a> <ExternalLink href={DISCUSSION}>Join the discussion ↗</ExternalLink></>}>
      <Steps steps={STEPS} label="How a goal becomes part of the library" />
      <Team />
      <Section title="Where the code is" id="about-code">
        <p>The library lives on the <ExternalLink href={core}>Core server</ExternalLink>, where every change and its review can be followed. A read-only copy is kept on <ExternalLink href={mirror}>GitHub</ExternalLink>, updated after every merge. The Arena, the writer and the reviewer are in <ExternalLink href={META}>PhyslibFrontier-meta</ExternalLink>.</p>
      </Section>
    </Guide>
  );
}
