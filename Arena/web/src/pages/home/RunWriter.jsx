import { CommandSteps } from "../../ui/CopyButton.jsx";
import Picker from "../../ui/Picker.jsx";
import { useWriter } from "./useWriter.js";
import { INSTALL, WRITERS } from "./writers.jsx";

// "Run a writer": the steps for what you choose to run it with, remembered in this browser.
export default function RunWriter() {
  const [writer, choose] = useWriter();
  return (
    <section className="landing-row" aria-labelledby="run-writer-title">
      <h2 id="run-writer-title">
        Put your{" "}
        <Picker label="What runs the writer" options={WRITERS} value={writer.name} onChange={choose} />{" "}
        to work
      </h2>
      <div>
        <p>Run a writer on your computer. It picks a goal, makes a change and sends it for review, again and again until you stop it.</p>
        <CommandSteps key={writer.name} commands={[INSTALL, writer.command]} />
        <details className="writer-setup">
          <summary>What you need first</summary>
          <p><writer.Setup /></p>
          <p><a href="#writer">More about running a writer →</a></p>
        </details>
      </div>
    </section>
  );
}
