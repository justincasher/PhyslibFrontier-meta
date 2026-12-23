import { META, PHYSLIB } from "./links.js";

// physlib.io's footer, as on every page of physlib.io, with the same links
// (physlib-community/physlib-website, src/site/SiteFooter.jsx, Apache-2.0).
const SITE = "https://physlib.io";
const page = (label, address) => ({ label, href: `${SITE}/${address}` });
const outside = (label, href) => ({ label, href, external: true });

const COLUMNS = [
  { title: "Learn", links: [page("Getting Started", "getting-started"), page("Writing Results", "writing-results"),
                            page("Resources", "useful-resources"), page("FAQ", "faq")] },
  { title: "Explore", links: [outside("Search", "https://physlibsearch.net"), page("Globe", "globe"),
                              page("API Docs", "docs/index.html"), page("API Maps", "api-maps"), page("Graphs", "dependencies"),
                              page("References", "references")] },
  { title: "Contribute", groups: [
    { title: "How to", links: [page("Overview", "get-involved"), page("GitHub", "gh-guide"),
                               page("Documentation", "documentation-guide"), page("AI Resources", "ai-resources"),
                               outside("Zulip", "https://leanprover.zulipchat.com/#narrow/channel/479953-physlib")] },
    { title: "Open work", links: [page("Tasks", "tasks"), page("Projects", "project-ideas"), page("PR Queue", "pr-tracker")] },
  ] },
  { title: "News", links: [page("Monthly", "monthly-updates")] },
  { title: "Lab", links: [page("Overview", "lab"), outside("Frontier", META)] },
  { title: "About", links: [page("Overview", "about"), page("Team", "team"), page("Feedback", "feedback")] },
  { title: "Support", links: [page("Priorities", "priorities"), page("Sponsors", "sponsors")] },
];

function Links({ links }) {
  return (
    <ul>
      {links.map(({ label, href, external }) => (
        <li key={label}><a href={href} {...(external && { target: "_blank", rel: "noopener noreferrer" })}>{label}</a></li>
      ))}
    </ul>
  );
}

export default function Footer() {
  return (
    <div className="site-foot" data-tone="dark">
      <footer className="site-footer">
        <div className="site-footer-map">
          <div>
            <a className="site-footer-wordmark" href={`${SITE}/`}>
              <span className="sr-only">Physlib</span>
              <span aria-hidden="true">Phys<span className="site-footer-lib">lib</span></span>
            </a>
            <p>The library for formalized physics in Lean 4.</p>
            <Links links={[outside("GitHub", PHYSLIB), outside("Website Source", "https://github.com/physlib-community/physlib-website")]} />
          </div>
          {COLUMNS.map(({ title, links, groups }) => (
            <div key={title}>
              <h2>{title}</h2>
              {links && <Links links={links} />}
              {groups?.map((group) => (
                <div key={group.title} className="site-footer-group"><h3>{group.title}</h3><Links links={group.links} /></div>
              ))}
            </div>
          ))}
        </div>
        <p className="site-footer-note">
          Maintained by the <a href={PHYSLIB}>Lean prover community</a>. Open source under Apache 2.0.
        </p>
      </footer>
    </div>
  );
}
