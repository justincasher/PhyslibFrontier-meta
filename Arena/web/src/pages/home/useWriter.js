import { useState } from "react";
import { recall, remember } from "../../lib/storage.js";
import { WRITERS } from "./writers.jsx";

const CHOICE = "arena.writer";

// What the reader chose to run a writer with, remembered in this browser, and how to change it.
export function useWriter() {
  const [choice, setChoice] = useState(() => recall(CHOICE));
  const choose = (name) => {
    setChoice(name);
    remember(CHOICE, name);
  };
  return [WRITERS.find(({ name }) => name === choice) || WRITERS[0], choose];
}
