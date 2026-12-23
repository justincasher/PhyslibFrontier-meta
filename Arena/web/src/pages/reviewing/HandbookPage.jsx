import { ExternalLink } from "../../ui/links.jsx";
import Markdown, { Inline } from "../../ui/Markdown.jsx";
import { SOURCES, groupPages } from "./handbooks.js";

// The pages before and after this one, in the order of the Handbooks page.
function Neighbours({ before, after }) {
  return (
    <nav className="handbook-neighbours" aria-label="Other handbook pages">
      {before && <a href={before.href}><span>← Previous</span><Inline>{before.short}</Inline></a>}
      {after && <a className="handbook-next" href={after.href}><span>Next →</span><Inline>{after.short}</Inline></a>}
    </nav>
  );
}

// One page of the handbooks.
export default function HandbookPage({ handbooks, wanted }) {
  const pages = groupPages(handbooks).flatMap((group) => group.pages);
  const at = pages.findIndex(({ key }) => key === wanted);
  const page = pages[at];
  const back = <p className="goal-back"><a className="text-button" href="#handbooks">← Handbooks</a></p>;
  if (!page) return <section data-view="handbooks" className="guide-page">{back}<p>There is no handbook page with this address.</p></section>;
  return (
    <section data-view="handbooks" className="guide-page" aria-labelledby="handbook-title">
      {back}
      <h1 id="handbook-title" className="view-title handbook-title"><Inline>{page.title}</Inline></h1>
      <p className="handbook-about">
        {SOURCES[page.source]}, for {page.book.used_for}.{" "}
        <ExternalLink href={page.edit_url}>Suggest an edit ↗</ExternalLink>{" "}
        <ExternalLink href={page.url}>View on GitHub ↗</ExternalLink>
      </p>
      <div className="md handbook-text"><Markdown base={page.url}>{page.body}</Markdown></div>
      <Neighbours before={pages[at - 1]} after={pages[at + 1]} />
    </section>
  );
}
