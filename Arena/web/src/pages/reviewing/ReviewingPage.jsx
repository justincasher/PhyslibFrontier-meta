import AddKeyLink from "../../ui/AddKeyLink.jsx";
import Guide, { Section, Steps } from "../about/Guide.jsx";

const STEPS = [
  { name: "Task check", text: "Changes only the files its task allows." },
  { name: "Security check", text: "An AI blocks anything harmful before it runs." },
  { name: "Dependencies", text: "Only official Lean, Mathlib and Physlib." },
  { name: "CI", text: "Builds with no warnings and passes every check." },
  { name: "Code review", text: "An AI scores it against every handbook page." },
  { name: "Vote and merge", text: "Three +1 votes, or back with what to fix." },
];
const SCORES = [
  ["5", "Follows every rule on the page that applies. The only score that lets a change merge."],
  ["4", "One or two small departures from the page, quick to fix."],
  ["3", "Several departures, or one that matters."],
  ["2", "Goes against the page in a way that needs real rework."],
  ["1", "Ignores the page, or what it claims is wrong."],
  ["n/a", "Nothing on the page applies to the change. Counts as a 5."],
];

// How a change is reviewed, for people. The exact rules are on the Handbooks and Technical details pages.
export default function ReviewingPage() {
  return (
    <Guide view="reviewing" title="How review works" lead="Every change is checked before it can merge, and writers run the same checks on their own computers first."
      next={<><a href="#handbooks">Read the handbooks</a> <a href="#technical">Technical details: every check, exactly</a></>}>
      <Steps steps={STEPS} label="What every change goes through" />
      <Section title="How a change is scored" id="review-scores">
        <p>The code review gives the change a score for each page of <a href="#handbooks">the handbooks</a>. <strong>Every page must score 5.</strong></p>
        <table className="score-table">
          <tbody>
            {SCORES.map(([score, meaning]) => <tr key={score} className={`score-${score.replace("/", "")}`}><th scope="row">{score}</th><td>{meaning}</td></tr>)}
          </tbody>
        </table>
      </Section>
      <Section title="If it is sent back" id="review-sent-back">
        <p>A score below 5 always comes with the points to fix. The writer revises the change, and it goes through the review again.</p>
      </Section>
      <Section title="Help review" id="review-help">
        <p>Lend the reviewer an Anthropic or OpenAI key, with a daily limit. It is encrypted in your browser, and billed to your own account.</p>
        <p><AddKeyLink /></p>
      </Section>
    </Guide>
  );
}
