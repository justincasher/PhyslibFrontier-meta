// The handbooks' pages, as the review's page lists them and as each is shown.
export const SOURCES = {
  physlib: "From Physlib's contribution handbook",
  replaces: "PhyslibFrontier's own version of a Physlib page",
  frontier: "PhyslibFrontier's own page",
};

// A page's file starts with its title, "# Title".
export function readPage(book, page) {
  const [, title, body] = /^# (.+)\n([\s\S]*)$/.exec(page.text) || [null, page.name.replace(/\.md$/, ""), page.text];
  return { ...page, book, title: title.trim(), body: body.trim(), key: `${book.name}:${page.name}`, href: `#handbooks/${encodeURIComponent(`${book.name}:${page.name}`)}` };
}

export const allPages = (handbooks) => handbooks.flatMap((book) => book.pages.map((page) => readPage(book, page)));

// What a reader would look for, and the pages that answer it: a short name for each, and its main
// rule in a line. A page's own title, which can be long, is at the top of the page.
const TOPICS = [
  ["Start here", {
    "Basic.md": ["The basics", "Take your time, build for reuse, work in small steps"],
  }],
  ["What goes where", {
    "Scope.md": ["Scope", "Add only established physics"],
    "MathematicsVsPhysics.md": ["Maths and physics", "Keep mathematics and physics in separate places"],
    "Organization.md": ["Organization", "Build each file around a definition"],
    "Location.md": ["File location", "Put each file where Physlib would put it"],
  }],
  ["Writing the code", {
    "Naming.md": ["Naming", "Use full names that physicists recognize"],
    "TypesAndInstances.md": ["Types", "Choose well between def, abbrev and structure"],
    "Proofs.md": ["Proofs", "Keep proofs clear, maintainable and fast"],
    "CodeSafety.md": ["Code safety", "Write only mathematics: no files, no network"],
  }],
  ["Explaining and crediting", {
    "Documentation.md": ["Documentation", "Write for a physicist, clearly and concisely"],
    "References.md": ["References", "Cite sources, and link to the exact page"],
    "CopyrightAndAuthors.md": ["Copyright", "Start every file with the standard header"],
  }],
  ["Doing the task", {
    "Task.md": ["Every task", "Make real progress, and change only what it needs"],
    "Evidence.md": ["Questions", "Prove exactly what the question asks"],
    "Direction.md": ["Directions", "Do what the direction asks, and say what is left"],
    "Paper.md": ["Papers", "Link each result to the Lean that states it"],
  }],
];

// The pages by topic, each with its short `name` and `about`. A page that no topic names yet is
// under "Miscellaneous", by its title.
export function groupPages(handbooks) {
  const pages = allPages(handbooks);
  const topics = TOPICS.map(([name, files]) => ({
    name,
    pages: Object.entries(files).flatMap(([file, [short, about]]) => pages.filter((page) => page.name === file).map((page) => ({ ...page, short, about }))),
  }));
  const listed = new Set(topics.flatMap((topic) => topic.pages.map(({ key }) => key)));
  const more = pages.filter(({ key }) => !listed.has(key)).map((page) => ({ ...page, short: page.title }));
  return [...topics, { name: "Miscellaneous", pages: more }].filter((topic) => topic.pages.length);
}
