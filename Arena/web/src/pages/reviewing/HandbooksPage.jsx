import { Inline } from "../../ui/Markdown.jsx";
import Guide from "../about/Guide.jsx";
import HandbookPage from "./HandbookPage.jsx";
import { groupPages } from "./handbooks.js";
import { useReviewing } from "./useReviewing.jsx";

// A page's row: the whole of it opens the page.
function Row({ page }) {
  return (
    <li>
      <a href={page.href}>
        <strong><Inline>{page.short}</Inline></strong>
        <span>{page.about}</span>
        <i aria-hidden="true">→</i>
      </a>
    </li>
  );
}

function Index({ handbooks }) {
  return groupPages(handbooks).map(({ name, pages }) => (
    <section key={name} className="handbook-group">
      <h2>{name}</h2>
      <ul>{pages.map((page) => <Row key={page.key} page={page} />)}</ul>
    </section>
  ));
}

// The handbooks' pages by title; #handbooks/<handbook>:<page> is one of them.
export default function HandbooksPage({ route }) {
  const { reviewing, missing } = useReviewing();
  if (route.argument && reviewing) return <HandbookPage handbooks={reviewing.handbooks} wanted={route.argument} />;
  if (route.argument && !missing) return <p className="muted">Loading…</p>;
  return (
    <Guide view="handbooks" title="Handbooks" lead="The rules that every change is reviewed against, one page at a time."
      next={<a href="#reviewing">How review works</a>}>
      {missing}
      {reviewing && <Index handbooks={reviewing.handbooks} />}
      <p className="guide-note">Something wrong or missing? Each page has a “Suggest an edit” link.</p>
    </Guide>
  );
}
