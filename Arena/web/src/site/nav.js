import { useArena, useCoreLinks } from "../lib/arena.jsx";
import { META } from "./links.js";

// The pages of About.
const ABOUT = [
  { label: "Overview", href: "#about" },
  { label: "Propose a goal", href: "#propose" },
  { label: "Run a writer", href: "#writer" },
  { label: "How review works", href: "#reviewing" },
  { label: "Handbooks", href: "#handbooks" },
];

// The header's tabs: a page, or a menu of links. The phone menu shows the same.
export function useNav() {
  const { code, mirror } = useCoreLinks();
  const { state: { user, waiting } } = useArena();
  const count = waiting ? waiting.proposals + waiting.stuck + (waiting.needs_person || 0) : 0;
  return [
    { label: "Goals", href: "#goals" },
    { label: "Workflow", href: "#workflow" },
    ...(user?.maintainer ? [{ label: "Maintainer", href: "#maintainer", count }] : []),
    { label: "View the code", links: [
      { label: "Browse the Physlib-Frontier library", note: "on Gerrit", href: code, external: true },
      { label: "Browse the Physlib-Frontier library", note: "on GitHub", href: mirror, external: true },
      { label: "See the infrastructure code", note: "on GitHub", href: META, external: true },
    ] },
    { label: "About", href: "#about", links: ABOUT, also: "technical" },
  ];
}
