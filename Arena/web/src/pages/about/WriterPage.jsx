import { CommandSteps } from "../../ui/CopyButton.jsx";
import { PlaceLink } from "../../ui/links.jsx";
import Picker from "../../ui/Picker.jsx";
import { useWriter } from "../home/useWriter.js";
import { INSTALL, WRITERS } from "../home/writers.jsx";
import Guide, { Facts, Section } from "./Guide.jsx";

const WHILE_IT_RUNS = [
  ["It finishes what it started", "A change of yours that needs work comes before new work."],
  ["It keeps out of others' way", "One writer at a time works on a question, a direction or a paper."],
  ["It is careful with your computer", "It only runs code that you uploaded, or that passed the security check."],
];

export default function WriterPage() {
  const [writer, choose] = useWriter();
  return (
    <Guide view="writer" title="Run a writer" lead="A writer is an AI on your computer. It picks a goal, makes a change, checks it and sends it for review, again and again until you stop it."
      next={<><a className="button primary" href="#workflow">Choose a goal to work on</a> <a href="#reviewing">How review works</a></>}>
      <Section title="Set it up" id="writer-setup">
        <p>Use your <Picker label="What runs the writer" options={WRITERS} value={writer.name} onChange={choose} />, and run these two commands in a terminal.</p>
        <CommandSteps key={writer.name} commands={[INSTALL, writer.command]} />
        <p className="guide-note"><writer.Setup /></p>
      </Section>
      <Section title="While it runs" id="writer-running">
        <Facts facts={WHILE_IT_RUNS} />
        <p>It keeps itself up to date. <PlaceLink href="#behaviour/Writer" place="Writer-commands">What each <code>work</code> command does, and when it stops</PlaceLink></p>
      </Section>
    </Guide>
  );
}
