import Guide, { Facts, Section } from "./Guide.jsx";

const KINDS = [
  ["Direction", "Established physics that we think will be generally useful."],
  ["Question", "Something physicists want to know the answer to, open or established, with evidence for the answer in Lean."],
  ["Paper", "A research paper: get its results into the library, and establish that they are correct."],
];
export default function ProposePage() {
  return (
    <Guide view="propose" title="Propose a goal" lead="Suggest a direction, a physics question or a paper to work on."
      next={<><a className="button primary" href="#submit">Propose a goal</a> <a href="#workflow">See the goals so far</a></>}>
      <Section title="What to suggest" id="propose-kinds"><Facts facts={KINDS} /></Section>
      <Section title="Write it yourself" id="propose-writing">
        <p>Everything you submit should be human written; do not use an AI. Think of it as the “prompt” you would give to the AI: this is the input we will run the AI on.</p>
      </Section>
      <Section title="What happens next" id="propose-next">
        <p>A maintainer reads your proposal and approves or rejects it. Once it is approved, writers can start working on it.</p>
        <p>Upvotes decide what is worked on more often. Comments are for people: the AIs never read them.</p>
      </Section>
    </Guide>
  );
}
