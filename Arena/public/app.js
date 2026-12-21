// PhyslibArena: goals (directions, questions and papers) from the repository, a form to
// submit a question, a direction or a paper, and the maintainers' holding area.
// User text is only ever set with textContent, never as HTML.

const $ = (selector) => document.querySelector(selector);
let state = { user: null, submissions_open: false, sign_in: false };

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, { credentials: "same-origin", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `The Arena answered ${response.status}.`);
  return data;
}

function notice(text) {
  const box = $("#notice");
  box.textContent = text || "";
  box.hidden = !text;
}

function date(seconds) {
  return new Date(seconds * 1000).toISOString().slice(0, 10);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function itemNode({ title, href, meta, text, kind }) {
  const node = $("#item-template").content.firstElementChild.cloneNode(true);
  const heading = node.querySelector(".item-title");
  if (href) {
    const link = element("a", title);
    link.href = href;
    heading.append(link);
  } else {
    heading.textContent = title;
  }
  node.querySelector(".item-meta-text").textContent = meta || "";
  if (kind) {
    const tag = node.querySelector(".item-kind");
    tag.textContent = kind;
    tag.hidden = false;
  }
  node.querySelector(".prose").textContent = text || "";
  node.querySelector(".prose").hidden = !text;
  typeset(node.querySelector(".prose"));
  return node;
}

// Maths written in LaTeX ($…$, $$…$$, \(…\), \[…\]) in questions, directions, papers and
// submissions, typeset with KaTeX (public/vendor/katex). The text stays text until then,
// and KaTeX only adds its own markup: it runs no commands that load links or styles.
const MATH = [
  { left: "$$", right: "$$", display: true },
  { left: "\\[", right: "\\]", display: true },
  { left: "\\(", right: "\\)", display: false },
  { left: "$", right: "$", display: false },
];
function typeset(...nodes) {
  if (typeof window.renderMathInElement !== "function") return;
  for (const node of nodes) {
    if (!node) continue;
    // One text node per paragraph: KaTeX leaves everything after an unclosed delimiter as
    // text, so a stray $ then only affects its own paragraph. "\\(" is Markdown's escape
    // of "\(", which is what the author meant (but "\\[" stays: it is LaTeX's line break).
    // Every text node, in paragraphs and lists too, but not in code.
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT,
      { acceptNode: (text) => (text.parentElement.closest("code, pre.lean-code") ? NodeFilter.FILTER_REJECT
                                                                                 : NodeFilter.FILTER_ACCEPT) });
    const texts = [];
    while (walker.nextNode()) texts.push(walker.currentNode);
    for (const text of texts) {
      text.replaceWith(...text.data.replace(/\\\\([()])/g, "\\$1").split(/(?<=\n[ \t]*\n)/));
    }
    try {
      window.renderMathInElement(node, { delimiters: MATH, throwOnError: false, trust: false,
                                         ignoredTags: ["script", "noscript", "style", "textarea", "option", "code"] });
    } catch { /* leave the text as it was */ }
  }
}

function emptyNode(text) {
  return element("li", text, "item empty muted");
}

// The repository files start with "# Title" and end with a credit line
// after "---". Split them into the description and the credit, with the
// credit's Markdown links reduced to their text. Only who proposed it, and
// when, is shown: not which maintainer approved it.
function parts(text) {
  const withoutTitle = text.replace(/^# .*\n+/, "");
  const cut = withoutTitle.lastIndexOf("\n---\n");
  if (cut < 0) return { body: withoutTitle.trim(), credit: "" };
  const credit = withoutTitle.slice(cut + 5).trim().replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\s*Approved by @[\w-]+\.?/g, "").trim();
  return { body: withoutTitle.slice(0, cut).trim(), credit };
}

// ------------------------------------------------------------ moderation

// A maintainer edits, moves or removes a question, a direction or a paper.
// Each action opens a change on the Core server, which the reviewers merge (see Writer/tasks.toml).
const MODERATE_WORDS = {
  question: {
    name: "question",
    move: "Make it a direction",
    moveLead: "Make this question a direction: general guidance every writer reads, rather than a question to answer. Its evidence (Basic.md and the Lean statement and proof) is removed; code it led to in the library stays.",
    removeLead: "Removes the question and its evidence from PhyslibFrontier. Code it led to in the library stays.",
  },
  direction: {
    name: "direction",
    move: "Make it a question",
    moveLead: "Make this direction a question: a physics result that writers work on and gather evidence for, rather than guidance for all the work.",
    removeLead: "Removes the direction from PhyslibFrontier, so writers stop following it.",
  },
  paper: { name: "paper", removeLead: "Removes the paper and its links to the library from PhyslibFrontier." },
};

let moderating = null;

async function showModerate(argument = "") {
  const [kind, ...rest] = argument.split("/");
  const id = decodeURIComponent(rest.join("/"));
  const words = MODERATE_WORDS[kind];
  const allowed = Boolean(state.user?.maintainer);
  moderating = null;
  $("#moderate-forbidden").hidden = allowed;
  $("#moderate-tools").hidden = true;
  $("#moderate-result").hidden = true;
  $("#moderate-confirm").hidden = true;
  $("#moderate-remove").hidden = false;
  $("#moderate-reason").value = "";
  if (!allowed) return;
  if (!words || !id) throw new Error("There is nothing to moderate here.");
  let item;
  if (kind === "question") {
    item = { ...(await api(`/api/questions/${encodeURIComponent(id)}`)), back: `#question/${encodeURIComponent(id)}` };
  } else if (kind === "direction") {
    item = (await api("/api/directions")).directions.find((direction) => direction.id === id);
    if (!item) throw new Error("No such direction.");
    item = { ...item, back: `#direction/${encodeURIComponent(id)}` };
  } else {
    item = { ...(await api(`/api/papers/${encodeURIComponent(id)}`)), back: `#paper/${encodeURIComponent(id)}` };
  }
  moderating = { kind, id };
  $("#moderate-title").textContent = item.title;
  $("#moderate-lead").textContent = `Moderating a ${words.name}.`;
  $("#moderate-back").href = item.back;
  $("#moderate-edit-box").hidden = kind === "paper";
  $("#moderate-move-box").hidden = kind === "paper";
  $("#moderate-text").value = item.text || "";
  $("#moderate-move").textContent = words.move || "";
  $("#moderate-move-lead").textContent = words.moveLead || "";
  $("#moderate-remove-lead").textContent = words.removeLead;
  $("#moderate-tools").hidden = false;
}

async function moderate(action, extra = {}) {
  if (!moderating) return;
  const buttons = [...document.querySelectorAll("#moderate-tools button")];
  for (const button of buttons) button.disabled = true;
  try {
    const result = await api("/api/moderate", {
      action, kind: moderating.kind, id: moderating.id, reason: $("#moderate-reason").value, ...extra,
    });
    const box = $("#moderate-result");
    box.replaceChildren("Done: ", link("the change on the Core server ↗", result.change_url),
      ". It takes effect once the reviewers merge it, usually within a few minutes.");
    box.hidden = false;
    $("#moderate-tools").hidden = true;
    box.scrollIntoView({ block: "nearest" });
  } catch (error) {
    notice(error.message);
  } finally {
    for (const button of buttons) button.disabled = false;
    $("#moderate-confirm").hidden = true;
    $("#moderate-remove").hidden = false;
  }
}

// An entry's Description and Evidence panels can be hidden. Each choice is remembered in this
// browser, for every entry.
for (const button of document.querySelectorAll(".panel-toggle[data-panel]")) {
  const panel = document.getElementById(button.dataset.panel);
  const key = `arena.hidden.${button.dataset.panel}`;
  const show = (shown) => {
    panel.hidden = !shown;
    button.textContent = shown ? "Hide" : "Show";
    button.setAttribute("aria-expanded", String(shown));
  };
  try { show(localStorage.getItem(key) !== "1"); } catch { show(true); }
  button.addEventListener("click", () => {
    const shown = panel.hidden;
    show(shown);
    try { localStorage.setItem(key, shown ? "0" : "1"); } catch { /* not remembered */ }
  });
}
$("#goal-work").addEventListener("click", () => {
  const box = $("#goal-work-box");
  box.hidden = !box.hidden;
  $("#goal-work").setAttribute("aria-expanded", String(!box.hidden));
});
$("#goal-work-copy").addEventListener("click", async () => {
  const button = $("#goal-work-copy");
  try {
    await navigator.clipboard.writeText($("#goal-work-command").textContent);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Select and copy it";
  }
  setTimeout(() => { button.textContent = "Copy"; }, 2000);
});
$("#moderate-save").addEventListener("click", () => moderate("edit", { text: $("#moderate-text").value }));
$("#moderate-move").addEventListener("click", () => moderate("move"));
$("#moderate-remove").addEventListener("click", () => {
  $("#moderate-remove").hidden = true;
  $("#moderate-confirm").hidden = false;
});
$("#moderate-remove-cancel").addEventListener("click", () => {
  $("#moderate-confirm").hidden = true;
  $("#moderate-remove").hidden = false;
});
$("#moderate-remove-confirm").addEventListener("click", () => moderate("delete"));

// ------------------------------------------------------------ views

// "Proposed by @name on PhyslibArena, 2026-12-12. Approved by @other." as the two short
// facts a row has room for; the whole line shows when the row is open.
function creditFacts(credit) {
  const who = /@[\w-]+/.exec(credit || "");
  const when = /\d{4}-\d{2}-\d{2}/.exec(credit || "");
  return [who && `proposed by ${who[0]}`, when && when[0]].filter(Boolean);
}

// The subfields and Physlib folders a proposer chose are lines of the text
// ("Subfield: hep-th, gr-qc"); a row shows them as chips and the rest as its summary.
function facets(body) {
  const tags = [];
  let reference = null;
  const kept = (body || "").split("\n").filter((line) => {
    const link = /^Reference:\s*(https:\/\/\S+)$/.exec(line.trim());
    if (link) reference = link[1];
    if (link) return false;
    const match = /^(Subfield|Physlib folder):\s*(.+)$/.exec(line.trim());
    if (match) tags.push(...match[2].split(",").map((tag) => tag.trim()).filter(Boolean));
    return !match;
  });
  return { summary: kept.join("\n").trim(), tags, reference };
}

// The discussion of an entry: its comments, with a box to add one. `section` holds a `.direction-list`
// and a `.direction-compose` form; `onCount` hears how many comments there are. Returns the loader.
function discussion(section, item, onCount = () => {}) {
  const comments = section.querySelector(".direction-list");
  const compose = section.querySelector(".direction-compose");
  const commentNode = (comment) => {
    const row = element("li", undefined, "direction-row");
    const body = element("div", undefined, "direction-comment");
    const byline = element("div", undefined, "comment-byline");
    const author = element("a", comment.author, "arena-profile site-tag");
    author.href = `https://github.com/${encodeURIComponent(comment.author)}`;
    author.target = "_blank";
    author.rel = "noopener";
    const when = element("span", undefined, "comment-time-reaction");
    when.append(element("time", date(comment.created_at)));
    byline.append(author, when);
    if (state.user && (state.user.login === comment.author || state.user.maintainer)) {
      const remove = element("button", "✕", "text-button direction-delete");
      remove.setAttribute("aria-label", "Remove comment");
      remove.title = "Remove comment";
      remove.type = "button";
      remove.addEventListener("click", async () => {
        try {
          await api("/api/comments/delete", { id: comment.id });
          row.remove();
          onCount(comments.childElementCount);
        } catch (error) {
          notice(error.message);
        }
      });
      row.append(remove);
    }
    const text = element("p", comment.text, "direction-text");
    body.append(byline, text);
    typeset(text);
    row.prepend(body);
    return row;
  };
  const load = async () => {
    const data = await api(`/api/comments?item=${encodeURIComponent(item)}`);
    comments.replaceChildren(...data.comments.map(commentNode));
    onCount(data.comments.length);
  };
  compose.elements.text.disabled = !state.user;
  compose.querySelector("[type=submit]").hidden = !state.user;
  section.querySelector(".sign-in-note").hidden = Boolean(state.user);
  section.querySelector("[data-sign-in-inline]").onclick = (event) => {
    event.preventDefault();
    $("#access-dialog").showModal();
  };
  compose.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const { comment } = await api("/api/comments", { item, text: compose.elements.text.value });
      comments.append(commentNode(comment));
      onCount(comments.childElementCount);
      compose.reset();
    } catch (error) {
      notice(error.message);
    }
  };
  return load;
}

// A question's page: the question, its evidence file by file, how far it has got, the changes made for it,
// and the writers' scratchpad.
const EVIDENCE = [
  { name: "Basic.md", step: "Evidence written", missing: "No evidence is written yet." },
  { name: "Challenge.lean", step: "Stated in Lean", missing: "The question isn't stated in Lean yet." },
  { name: "Solution.lean", step: "Proved in Lean", missing: "The challenge isn't proved yet." },
];

function goalProgress(files) {
  if (files["Solution.lean"]) return ["Solved", "solved"];
  if (files["Challenge.lean"]) return ["Challenge stated", "stated"];
  if (files["Basic.md"]) return ["Evidence written", "evidence"];
  return ["Not started", "open"];
}

function evidenceContent(name, text, base) {
  if (name.endsWith(".lean")) return leanBlock(text);          // Lean's `$` is function application, not maths
  const content = element("div", undefined, "md evidence-md");
  content.append(renderMarkdown(text, base));
  typeset(content);
  return content;
}

// What each kind of entry's page says and has.
const ENTRY = {
  question: { tag: "Question", back: ["#workflow", "← Workflow"], api: "questions", item: "question",
              work: "Put your writer on this question. Run this where the writer is installed: it makes one step of progress on this question, checks it and uploads it.",
          moderate: "Edit, move or remove", description: "Description" },
  direction: { tag: "Direction", back: ["#workflow", "← Workflow"], api: "directions", item: "direction",
               work: "Put your writer on this direction. Run this where the writer is installed: it brings one part of the library in line with this direction, checks it and uploads it. Every writer also reads it, whatever it works on.",
               moderate: "Edit, move or remove", description: "Description" },
  paper: { tag: "Paper", back: ["#workflow", "← Workflow"], api: "papers", item: "paper",
           work: "Put your writer on this paper. Run this where the writer is installed: it links some of the paper's results to the library, checks it and uploads it.",
           moderate: "Remove this paper", description: "Abstract" },
};

async function showEntry(kind, id) {
  const about = ENTRY[kind];
  const entry = await api(`/api/${about.api}/${encodeURIComponent(id)}`);
  const { body, credit } = kind === "paper" ? { body: entry.abstract || "", credit: paperByline(entry) } : parts(entry.text);
  const { summary, tags, reference } = kind === "paper" ? { summary: body, tags: [], reference: null } : facets(body);
  $("#entry-back").href = about.back[0];
  $("#entry-back").textContent = about.back[1];
  $("#entry-kind").textContent = about.tag;
  $("#goal-title").textContent = entry.title;
  $("#goal-credit").textContent = credit;
  $("#goal-progress").hidden = kind !== "question";
  if (kind === "question") {
    const [progress, progressKey] = goalProgress(entry.files);
    $("#goal-progress").textContent = progress;
    $("#goal-progress").className = `goal-progress progress-${progressKey}`;
  }
  // The Physlib folders a maintainer filed it under, as tags; a maintainer files it here too.
  const item = `${about.item}/${id}`;
  const votes = await api("/api/votes").catch(() => ({ folders: {} }));
  const filed = new Set(votes.folders?.[item] || []);
  const showTags = () => $("#goal-tags").replaceChildren(...[...filed, ...tags].map((tag) => element("span", tag, "filter-chip")));
  showTags();
  const filing = $("#goal-folders");
  filing.hidden = !state.user?.maintainer;
  if (state.user?.maintainer) {
    filing.querySelector(".site-filter-row").replaceChildren(...[...document.querySelectorAll('#submit-form input[name="folder"]')].map((input) => {
      const chip = element("button", input.value, "filter-chip");
      chip.type = "button";
      chip.setAttribute("aria-pressed", String(filed.has(input.value)));
      chip.addEventListener("click", async () => {
        filed.has(input.value) ? filed.delete(input.value) : filed.add(input.value);
        try {
          await api("/api/folders", { item, folders: [...filed] });
          chip.setAttribute("aria-pressed", String(filed.has(input.value)));
          showTags();
        } catch (error) {
          notice(error.message);
        }
      });
      return chip;
    }));
  }
  $("#entry-description-heading").textContent = about.description;
  $("#entry-description-panel").hidden = !summary;
  const description = $("#goal-text");
  description.replaceChildren(kind === "paper" ? element("p", summary) : renderMarkdown(summary, `${entry.url}/`));
  typeset(description);
  $("#goal-reference").hidden = !reference;
  $("#goal-reference").replaceChildren(...(reference ? ["Reference: ", link(reference, reference)] : []));
  $("#entry-abs").hidden = $("#entry-pdf").hidden = kind !== "paper";
  if (kind === "paper") { $("#entry-abs").href = entry.abs_url; $("#entry-pdf").href = entry.pdf_url; }
  $("#goal-source").href = entry.url;
  $("#goal-history").href = entry.history_url;
  $("#goal-moderate").href = `#moderate/${kind}/${encodeURIComponent(id)}`;
  $("#goal-moderate").textContent = about.moderate;
  $("#entry-work-text").textContent = about.work;
  $("#goal-work").textContent = `Work on this ${kind}`;
  $("#goal-work-command").textContent = `physlib-frontier work --${kind} ${id}`;
  $("#goal-work-box").hidden = true;
  $("#goal-work").setAttribute("aria-expanded", "false");

  // A question's evidence and progress; a paper's results.
  $("#entry-evidence-panel").hidden = $("#entry-progress-panel").hidden = kind !== "question";
  $("#entry-results-panel").hidden = kind !== "paper";
  if (kind === "question") showEvidence(entry);
  if (kind === "paper") showPaperResults(entry);

  const scratchpad = $("#goal-scratchpad");
  scratchpad.replaceChildren(renderMarkdown(entry.scratchpad || "", `${entry.url}/`));
  typeset(scratchpad);
  $("#goal-scratchpad-box").hidden = !entry.scratchpad;

  // The discussion: the same comments as on the Goals list.
  const count = $("#goal-discussion-count");
  discussion($(".goal-discussion"), `${about.item}/${id}`,
             (n) => { count.textContent = n ? `${n} comment${n === 1 ? "" : "s"}` : ""; })()
    .catch((error) => notice(error.message));

  // The changes made for this entry over the last 30 days, newest first.
  const changes = $("#goal-changes");
  changes.replaceChildren(element("li", "Loading…", "muted"));
  try {
    const data = await api("/api/activity");
    const mine = data.changes.filter((c) => c[kind] === id).sort((a, b) => b.updated - a.updated).slice(0, 8);
    changes.replaceChildren(...mine.map((c) => {
      const item = element("li", undefined, "goal-change");
      const head = element("div", undefined, "goal-change-head");
      head.append(statusPill(c.status, c.status_text), link(c.subject, c.url));
      const meta = element("p", [c.author, c.patch_set > 1 ? `patch set ${c.patch_set}` : null].filter(Boolean)
        .join(" · ") + " · ", "activity-meta");
      meta.append(when(c.updated));
      item.append(head, meta);
      return item;
    }));
    if (!mine.length) changes.append(element("li", `No changes for this ${kind} in the last 30 days.`, "muted"));
  } catch {
    changes.replaceChildren(element("li", "The changes couldn't be loaded.", "muted"));
  }
}

// A question's evidence: one tab per file, the first one there is open; and its progress.
function showEvidence(question) {
  const tabs = $("#goal-evidence-tabs");
  const panel = $("#goal-evidence");
  const show = (name) => {
    for (const tab of tabs.children) tab.setAttribute("aria-selected", String(tab.dataset.file === name));
    const file = EVIDENCE.find((f) => f.name === name);
    panel.replaceChildren(question.files[name] ? evidenceContent(name, question.files[name], `${question.url}/Evidence/`)
      : element("p", file.missing, "muted evidence-missing"));
  };
  tabs.replaceChildren(...EVIDENCE.map(({ name }) => {
    const tab = element("button", undefined, `evidence-tab ${question.files[name] ? "present" : "absent"}`);
    tab.type = "button";
    tab.setAttribute("role", "tab");
    tab.dataset.file = name;
    tab.append(element("span", "", "evidence-dot"), name);
    if (!question.files[name]) tab.append(element("span", "not yet", "evidence-absent"));
    tab.addEventListener("click", () => show(name));
    return tab;
  }));
  show((EVIDENCE.find((f) => question.files[f.name]) || EVIDENCE[0]).name);
  $("#goal-steps").replaceChildren(...EVIDENCE.map(({ name, step }) => {
    const item = element("li", undefined, question.files[name] ? "done" : "todo");
    item.append(element("span", question.files[name] ? "✓" : "", "goal-step-mark"), element("span", step),
                element("code", name));
    return item;
  }), element("li", "A question can also be answered from the library alone, with Basic.md naming the results.",
              "goal-steps-note"));
}

const RELATION_CLASS = {
  exactMatch: "rel-exact", closeMatch: "rel-close", broadMatch: "rel-broad", narrowMatch: "rel-narrow",
  relatedMatch: "rel-related", hasPart: "rel-part", isCitedBy: "rel-related", noMatch: "rel-none",
};

function link(text, href) {
  const node = element("a", text);
  node.href = href;
  node.target = "_blank";
  node.rel = "noopener";
  return node;
}

function paperByline(paper) {
  const authors = paper.authors.length > 4 ? `${paper.authors.slice(0, 3).join(", ")} and others` : paper.authors.join(", ");
  return [authors, paper.year, `arXiv:${paper.arxiv}${paper.version || ""}`].filter(Boolean).join(" · ");
}

function relationCounts(relations) {
  const names = { exactMatch: "exact", closeMatch: "close", broadMatch: "more general", narrowMatch: "less general",
                  relatedMatch: "related", hasPart: "in part", isCitedBy: "cited", noMatch: "not formalized",
                  unlinked: "not yet linked" };
  return Object.entries(relations).map(([key, count]) => `${count} ${names[key] || key}`).join(", ");
}

function leanEnd(end) {
  const box = element("div", undefined, "lean-end");
  const name = end.declaration || end.module || end.title || "PhyslibFrontier";
  const code = element("code", name);
  if (end.link) {
    const anchor = link("", end.link);
    anchor.append(code);
    box.append(anchor);
  } else {
    box.append(code);
  }
  if (end.declaration && end.module) box.append(element("span", ` in ${end.module}`, "muted"));
  for (const junk of end.junk) box.append(element("p", `Junk value: ${junk}`, "muted small"));
  return box;
}

// A paper's results: each one, and how it is linked to the library.
function showPaperResults(paper) {
  const problems = $("#paper-problems");
  problems.textContent = paper.problems.length ? `Some link files couldn't be read: ${paper.problems.join("; ")}` : "";
  problems.hidden = !paper.problems.length;
  const counts = {};
  for (const item of paper.links) {
    const key = item.object.length ? item.relation || "linked" : "unlinked";
    counts[key] = (counts[key] || 0) + 1;
  }
  $("#paper-summary").textContent = paper.links.length
    ? `${paper.links.length} result${paper.links.length === 1 ? "" : "s"}: ${relationCounts(counts)}.`
    : "No results have been linked yet.";
  $("#paper-results").replaceChildren(...paper.links.map((item) => {
    const node = $("#link-template").content.firstElementChild.cloneNode(true);
    const subject = item.subject[0] || {};
    const heading = [subject.title || (item.kind ? item.kind[0].toUpperCase() + item.kind.slice(1) : "Result"),
                     subject.page ? `page ${subject.page}` : null].filter(Boolean).join(" · ");
    node.querySelector(".link-heading").textContent = heading;
    const statement = item.subject.map((end) => end.transcription).filter(Boolean).join("\n\n");
    node.querySelector(".link-statement").textContent = statement;
    node.querySelector(".link-statement").hidden = !statement;
    const relation = node.querySelector(".relation");
    if (!item.object.length) {
      relation.textContent = "Not yet linked";
      relation.classList.add("rel-unlinked");
    } else {
      relation.textContent = item.relation_text || "Linked";
      relation.classList.add(RELATION_CLASS[item.relation] || "rel-related");
    }
    if (item.status) relation.after(element("span", item.status.replace(/_/g, " "), "status"));
    const lean = node.querySelector(".link-lean");
    if (item.relation === "noMatch") {
      // A checked absence: the object is the library that was searched, not a result in it.
      lean.replaceChildren(...item.object.map((end) => element("p", `Searched ${end.declaration || end.module
        || "PhyslibFrontier"}; no counterpart found.`, "searched")));
    } else {
      lean.replaceChildren(...item.object.map(leanEnd));
    }
    node.querySelector(".link-note").textContent = item.note || "";
    node.querySelector(".link-note").hidden = !item.note;
    return node;
  }));
}

function showSubmit() {
  const closed = $("#submit-closed");
  const form = $("#submit-form");
  if (!state.submissions_open) {
    closed.textContent = "Submissions are closed on this Arena for now.";
  }
  const signedOut = state.submissions_open && !state.user;
  const locked = !(state.submissions_open && state.user);
  closed.hidden = state.submissions_open;
  $("#submit-sign-in").hidden = !signedOut;
  // Signed out, the form is shown but locked, with the way to sign in beside its button.
  form.toggleAttribute("data-locked", locked);
  form.querySelector("button[type=submit]").disabled = locked;
  $("#submit-status").hidden = true;
  // The form opens over the goals, which is where a submission ends up.
  const dialog = $("#submit-dialog");
  if (!dialog.open) dialog.showModal();
  return showProgress();
}

function statusText(submission) {
  if (submission.status === "pending") return "Waiting for a maintainer";
  if (submission.status === "approved" && submission.kind === "paper") return `Approved by @${submission.decided_by}`;
  if (submission.status === "rejected") return `Rejected by @${submission.decided_by}`;
  return `Approved by @${submission.decided_by}`;
}

async function showMine(argument) {
  closeDeleteAccount();
  // #mine/reviewer-keys (the home page's "Add a reviewer key"): straight to the reviewer keys.
  if (argument === "reviewer-keys") setTimeout(() => $("#reviewer-keys-title").scrollIntoView({ block: "start" }), 50);
  const list = $("#mine-list");
  // What the reader upvoted, by title.
  const [votes, questions, directions, papers] = await Promise.all(
    ["/api/votes", "/api/questions", "/api/directions", "/api/papers"].map((path) => api(path)));
  const titles = new Map([
    ...questions.questions.map((question) => [`question/${question.id}`, question.title]),
    ...directions.directions.map((direction) => [`direction/${direction.id}`, direction.title]),
    ...papers.papers.map((paper) => [`paper/${paper.id}`, paper.title]),
  ]);
  const upvoted = Object.entries(votes.mine).filter(([item, value]) => value > 0 && titles.has(item));
  $("#mine-votes").replaceChildren(...upvoted.map(([item]) => {
    const row = element("li");
    row.append(link(titles.get(item), "#goals"));
    return row;
  }));
  if (!upvoted.length) $("#mine-votes").append(emptyNode("You haven't upvoted anything yet."));
  const { submissions } = await api("/api/submissions/mine");
  list.replaceChildren(...submissions.map((submission) => {
    const node = itemNode({
      title: submission.title,
      meta: `${kindName(submission)} · ${date(submission.created_at)} · ${statusText(submission)}`,
      text: submission.text,
    });
    const actions = node.querySelector(".item-actions");
    if (submission.note) actions.append(element("p", `Maintainer's note: ${submission.note}`, "muted"));
    if (submission.change_url) {
      const link = element("a", "Its change on the Core server ↗");
      link.href = submission.change_url;
      link.target = "_blank";
      link.rel = "noopener";
      actions.append(link);
    }
    return node;
  }));
  if (!submissions.length) list.append(emptyNode("You haven't submitted anything yet."));
  await showReviewerKeys();
}

// ------------------------------------------------------------ deleting the account (Profile)

function closeDeleteAccount() {
  $("#delete-account").hidden = true;
  $("#delete-account-open").setAttribute("aria-expanded", "false");
  $("#delete-account-form").reset();
  $("#delete-account-status").hidden = true;
}

$("#delete-account-open").addEventListener("click", () => {
  const panel = $("#delete-account");
  if (!panel.hidden) return closeDeleteAccount();
  panel.hidden = false;
  $("#delete-account-open").setAttribute("aria-expanded", "true");
  panel.querySelector("input[name=confirm]").focus();
});
$("#delete-account-cancel").addEventListener("click", closeDeleteAccount);

$("#delete-account-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("#delete-account-status");
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const { deleted } = await api("/api/account/delete", { confirm: form.elements.confirm.value.trim() });
    status.textContent = `Your account is deleted (${deleted.reviewer_keys} reviewer keys, ${deleted.votes} votes, `
      + `${deleted.comments} comments, ${deleted.submissions} submissions).`;
    status.classList.remove("key-status--bad");
    status.hidden = false;
    setTimeout(() => { location.href = "/"; }, 2500);
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("key-status--bad");
    status.hidden = false;
    button.disabled = false;
  }
});

// ------------------------------------------------------------ reviewer keys (Profile)

// What each state of a key means to its owner (Arena/backend/reviewer_keys.py has the states).
const KEY_STATES = {
  new: ["dot", "Not used yet"],
  working: ["check", "Working"],
  invalid: ["x", "Refused by its provider"],
  unreadable: ["x", "The reviewer couldn't decrypt it"],
  out_of_credit: ["hourglass", "Out of credit or at its spend limit"],
  rate_limited: ["hourglass", "Rate limited"],
  error: ["hourglass", "Failed once; resting"],
};
// What each provider's API keys look like, to catch a key pasted under the wrong one.
const KEY_FORMATS = {
  anthropic: { name: "Anthropic", pattern: /^sk-ant-[A-Za-z0-9_-]{20,}$/, placeholder: "sk-ant-…" },
  openai: { name: "OpenAI", pattern: /^sk-(?!ant-)[A-Za-z0-9_-]{20,}$/, placeholder: "sk-proj-…" },
};
let reviewerKeySetup = null;

async function showReviewerKeys() {
  try {
    [reviewerKeySetup, { keys: reviewerKeyList }] = await Promise.all([
      reviewerKeySetup ? Promise.resolve(reviewerKeySetup) : api("/api/reviewer-keys/setup"), api("/api/reviewer-keys/mine")]);
  } catch (error) {
    $("#reviewer-key-list").replaceChildren(emptyNode(`Couldn't load your reviewer keys: ${error.message}`));
    return;
  }
  const open = reviewerKeySetup.servers.length > 0;
  $("#reviewer-keys-closed").hidden = open;
  $("#reviewer-key-add").hidden = !open || reviewerKeyList.length >= reviewerKeySetup.max_keys;
  const form = $("#reviewer-key-form");
  form.elements.daily_limit.max = reviewerKeySetup.max_daily;
  const chosen = () => {
    const provider = form.elements.provider.value;
    $("#reviewer-key-consent").textContent = reviewerKeySetup.consent[provider]?.[form.elements.scope.value] || "";
    form.querySelectorAll(".key-step[data-provider]").forEach((step) => { step.hidden = step.dataset.provider !== provider; });
    form.elements.key.placeholder = KEY_FORMATS[provider].placeholder;
  };
  [...form.elements.scope, ...form.elements.provider].forEach((radio) => { radio.onchange = chosen; });
  chosen();
  renderReviewerKeys();
}
let reviewerKeyList = [];

function renderReviewerKeys() {
  const list = $("#reviewer-key-list");
  list.replaceChildren(...reviewerKeyList.map(reviewerKeyRow));
  if (!reviewerKeyList.length) list.append(emptyNode("You haven't added a reviewer key."));
}

function reviewerKeyRow(key) {
  const row = element("li", undefined, `key-row key-${key.state}${key.paused ? " key-paused" : ""}`);
  const [symbol, words] = key.paused ? ["pause", "Paused"] : (KEY_STATES[key.state] || ["dot", key.state]);
  const head = element("p", undefined, "key-head");
  head.append(icon(symbol, words), element("strong", `${KEY_FORMATS[key.provider]?.name || key.provider} key …${key.hint}`),
              element("span", key.scope === "own" ? "only my changes" : "anyone's changes", "key-scope-label"),
              element("span", words, "key-state"));
  const facts = [`${key.reviews_today} of ${key.daily_limit} reviews today`, `${key.total_reviews} in all`,
                 key.last_used ? `last used ${date(key.last_used)}` : null, `added ${date(key.created_at)}`];
  if (key.resting_until) facts.push(`tried again after ${new Date(key.resting_until * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`);
  row.append(head, element("p", facts.filter(Boolean).join(" · "), "activity-meta"));
  if (key.message) row.append(element("p", key.message, "key-message"));

  // Whether the reviews it does name its owner, which they choose; and what it reviewed.
  const named = element("label", undefined, "key-named");
  const tick = element("input");
  Object.assign(tick, { type: "checkbox", checked: key.named });
  tick.onchange = () => changeReviewerKey("update", { id: key.id, named: tick.checked });
  named.append(tick, ` Name me (@${state.user?.login || "you"}) on the reviews it does`);
  row.append(named);
  if (key.uses?.length) {
    const uses = element("details", undefined, "key-uses");
    uses.append(element("summary", `What it reviewed (the latest ${key.uses.length})`));
    const list = element("ul");
    for (const use of key.uses) {
      const item = element("li");
      const where = link(`Change ${use.change}${use.patch_set ? `, patch set ${use.patch_set}` : ""}`,
                         `${(state.core_url || "").replace(/\/?$/, "/")}${use.change}`);
      where.target = "_blank";
      where.rel = "noopener";
      item.append(where, element("span", ` · ${date(use.at)}`, "muted"));
      list.append(item);
    }
    uses.append(list);
    row.append(uses);
  }

  const controls = element("div", undefined, "key-controls");
  const limit = element("input");
  Object.assign(limit, { type: "number", min: 1, max: reviewerKeySetup?.max_daily || 500, step: 1, value: key.daily_limit });
  limit.setAttribute("aria-label", "Reviews a day, at most");
  const save = element("button", "Save limit", "button button--secondary");
  save.type = "button";
  save.onclick = () => changeReviewerKey("update", { id: key.id, daily_limit: Number(limit.value) });
  const pause = element("button", key.paused ? "Resume" : "Pause", "button button--secondary");
  pause.type = "button";
  pause.onclick = () => changeReviewerKey("update", { id: key.id, paused: !key.paused });
  controls.append(limit, save, pause);
  if (["invalid", "unreadable", "error", "out_of_credit", "rate_limited"].includes(key.state)) {
    const retry = element("button", "Try it again", "button button--secondary");
    retry.type = "button";
    retry.onclick = () => changeReviewerKey("update", { id: key.id, retry: true });
    controls.append(retry);
  }
  // Deleting asks once more on the button itself, rather than in a browser dialog.
  const remove = element("button", "Delete", "button button--secondary key-delete");
  remove.type = "button";
  remove.onclick = () => {
    if (remove.dataset.armed) return changeReviewerKey("delete", { id: key.id });
    remove.dataset.armed = "1";
    remove.textContent = "Delete: are you sure?";
  };
  controls.append(remove);
  row.append(controls);
  return row;
}

async function changeReviewerKey(action, body) {
  try {
    ({ keys: reviewerKeyList } = await api(`/api/reviewer-keys/${action}`, body));
    renderReviewerKeys();
    $("#reviewer-key-add").hidden = reviewerKeyList.length >= (reviewerKeySetup?.max_keys || 5);
  } catch (error) {
    notice(error.message);
  }
}

$("#reviewer-key-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("#reviewer-key-status");
  const say = (text, bad) => { status.textContent = text; status.hidden = false; status.classList.toggle("key-status--bad", Boolean(bad)); };
  const apiKey = form.elements.key.value.trim();
  const provider = form.elements.provider.value;
  const format = KEY_FORMATS[provider];
  if (!format.pattern.test(apiKey)) return say(`That doesn't look like an ${format.name} API key (${format.placeholder}).`, true);
  if (!state.user) return say("Sign in first.", true);
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  say("Encrypting in your browser…");
  try {
    // Loaded only here: the post-quantum encryption (vendor/noble) is needed nowhere else.
    const encryption = await import("./reviewer-key-encrypt.js");
    if (!(await encryption.supported())) throw new Error("This browser can't do the encryption (it needs X25519 in WebCrypto); try a current Chrome, Firefox or Safari.");
    const id = crypto.randomUUID();
    const scope = form.elements.scope.value;
    const ciphertexts = {};
    for (const server of reviewerKeySetup.servers) {
      ciphertexts[server.id] = await encryption.encryptKey(server.encryption_key, apiKey, { id, owner: state.user.login, scope, provider });
    }
    form.elements.key.value = "";   // the key itself never goes further than this page
    await api("/api/reviewer-keys", {
      id, scope, provider, ciphertexts, hint: apiKey.slice(-4), daily_limit: Number(form.elements.daily_limit.value),
      consent: form.elements.consent.checked, consent_version: reviewerKeySetup.consent_version,
      named: form.elements.named.checked,
    });
    say("Added. The reviewer checks it the first time it uses it.");
    form.elements.consent.checked = false;
    form.elements.named.checked = false;
    await showReviewerKeys();
  } catch (error) {
    say(error.message, true);
  } finally {
    button.disabled = false;
  }
});

async function showReview() {
  const list = $("#review-list");
  const { submissions, can_approve: canApprove } = await api("/api/submissions/pending");
  const warning = $("#review-warning");
  warning.textContent = canApprove ? "" : "The Arena has no Gerrit account set up, so approving is turned off. Rejecting still works.";
  warning.hidden = canApprove;
  list.replaceChildren(...submissions.map((submission) => {
    const node = itemNode({
      title: submission.title,
      meta: `${kindName(submission)} from @${submission.author} · ${date(submission.created_at)}`,
      text: submission.kind === "paper" ? [paperDetails(submission.meta), submission.text].filter(Boolean).join("\n\n")
        : submission.text,
    });
    const actions = node.querySelector(".item-actions");
    if (submission.kind === "paper" && submission.meta) {
      actions.append(link("arXiv page ↗", `https://arxiv.org/abs/${submission.meta.arxiv}`));
    }
    const note = element("input");
    note.placeholder = "Optional note to the author";
    note.maxLength = 2000;
    note.className = "note";
    const approve = element("button", { question: "Approve as a question", direction: "Approve as a direction",
                                        paper: "Approve the paper" }[submission.kind], "button primary");
    const reject = element("button", "Reject", "button");
    approve.disabled = !canApprove;
    for (const [button, decision] of [[approve, "approve"], [reject, "reject"]]) {
      button.type = "button";
      button.addEventListener("click", async () => {
        approve.disabled = reject.disabled = true;
        try {
          const { submission: decided } = await api("/api/submissions/decide", { id: submission.id, decision, note: note.value });
          notice(decision === "approve" ? `Approved. Its change: ${decided.change_url}` : "Rejected.");
          await showReview();
        } catch (error) {
          notice(error.message);
          approve.disabled = !canApprove;
          reject.disabled = false;
        }
      });
    }
    actions.append(note, approve, reject);
    return node;
  }));
  if (!submissions.length) list.append(emptyNode("Nothing is waiting."));
}

// ------------------------------------------------------------ activity

// The stages a change goes through, in order, with the colour each is shown in.
const STAGES = [
  { status: "holding", icon: "inbox", label: "In the holding area", hint: "submitted, waiting for a maintainer" },
  { status: "working", icon: "pencil", label: "Being worked on", hint: "a writer has claimed the direction, question or paper" },
  { status: "in_review", icon: "clock", label: "Waiting for review", hint: "uploaded, the reviewer hasn't voted yet" },
  { status: "sent_back", icon: "return", label: "Sent back", hint: "a check failed; a writer can revise it" },
  { status: "approved", icon: "check", label: "Approved", hint: "every check passed, merging" },
  { status: "merged", icon: "merge", label: "Merged", hint: "in PhyslibFrontier" },
  { status: "abandoned", icon: "x", label: "Abandoned", hint: "closed without merging" },
];
// The symbol for each kind of event in a log (an event may name its own: "icon").
const EVENT_ICONS = { submitted: "plus", approved: "check", upload: "upload", review: "check", sent_back: "return",
                      merged: "merge", abandoned: "x", claim: "flag", progress: "search" };

// A symbol from the sprite in index.html. With a label it is announced; without, it is decoration
// beside words that say the same.
function icon(name, label) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", `icon icon-${name}`);
  svg.setAttribute("viewBox", "0 0 24 24");
  if (label) {
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
  } else {
    svg.setAttribute("aria-hidden", "true");
  }
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function stageIcon(status) {
  return icon(STAGES.find((stage) => stage.status === status)?.icon || "dot");
}

// A status as a chip: its symbol, then its words.
function statusPill(status, text) {
  const pill = element("span", undefined, `pill status-${status}`);
  pill.append(stageIcon(status), document.createTextNode(text));
  return pill;
}

// The reviewer's stages, as its progress notes name what comes next.
const REVIEW_STEPS = ["Security check", "Dependencies", "Build and CI", "Code review", "Verdict"];

function ago(seconds) {
  const minutes = Math.round((Date.now() / 1000 - seconds) / 60);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  const days = Math.round(minutes / 60 / 24);
  return `${days} day${days === 1 ? "" : "s"} ago`;
}

function when(seconds) {
  const node = element("time", ago(seconds), "when");
  node.dateTime = new Date(seconds * 1000).toISOString();
  node.title = new Date(seconds * 1000).toLocaleString();
  return node;
}

// Which of REVIEW_STEPS the reviewer is on, from its latest note.
function reviewStep(progress) {
  const text = progress.text || "";
  if (/Next: the code review/.test(text)) return 3;
  if (/Next: downloading the dependencies/.test(text)) return 1;
  if (/Next: the build/.test(text)) return 2;
  return 0;
}

// One event of a change's log, as a line: when, what, and what the message said.
function logEntry(event, withSubject) {
  const item = element("li", undefined, `event event-${event.kind}`);
  const badge = element("span", undefined, "log-badge");
  badge.append(icon(event.icon || EVENT_ICONS[event.kind] || "dot"));
  item.append(badge);
  const text = withSubject && event.href ? link(`${event.text} — ${event.subject}`, event.href)
    : element("span", withSubject && event.subject ? `${event.text} — ${event.subject}` : event.text);
  item.append(when(event.at), text);
  if (!withSubject && event.detail && event.detail !== event.text) {
    const detail = element("p", event.detail.length > 600 ? `${event.detail.slice(0, 600)}…` : event.detail, "event-detail");
    item.append(detail);
  }
  return item;
}

function kindName(submission) {
  return { question: "Question", direction: "Direction", paper: "Paper" }[submission.kind] || submission.kind;
}

function paperDetails(meta) {
  if (!meta) return "";
  const byline = [meta.authors.length > 4 ? `${meta.authors.slice(0, 3).join(", ")} and others` : meta.authors.join(", "),
                  meta.year, `arXiv:${meta.arxiv}`].filter(Boolean).join(" · ");
  return [byline, meta.abstract].filter(Boolean).join("\n\n");
}

// ------------------------------------------------------------ review process

// A small Markdown renderer for the handbook pages: headings, paragraphs, lists, tables, quotes,
// code, **bold**, `code` and links. It only ever creates text nodes, never HTML from the page.
function inline(text, base) {
  const out = document.createDocumentFragment();
  const pattern = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)|(\$\$[^$]+\$\$|\$[^$\n]+\$)/g;
  let at = 0;
  for (const match of text.matchAll(pattern)) {
    out.append(text.slice(at, match.index));
    if (match[5] !== undefined) out.append(match[5]);
    else if (match[1] !== undefined) out.append(element("code", match[1]));
    else if (match[2] !== undefined) {
      const strong = element("strong");
      strong.append(inline(match[2], base));             // bold can hold code and links
      out.append(strong);
    }
    else {
      const [label, target] = [match[3], match[4]];
      if (target.startsWith("#")) out.append(label);       // a link within the page on GitHub
      else {
        let href = null;
        try { href = new URL(target, base).href; } catch { href = null; }
        out.append(href && /^https?:/.test(href) ? link(label, href) : label);
      }
    }
    at = match.index + match[0].length;
  }
  out.append(text.slice(at));
  return out;
}

// ------------------------------------------------------------ Lean

// Lean 4 source, coloured: comments, strings, keywords, tactics, `sorry`, attributes, the names
// being declared, types and operators. It only makes text nodes and spans, so nothing in the
// file can become markup.
const LEAN_KEYWORDS = new Set(("theorem lemma def abbrev instance structure class inductive where extends namespace "
  + "section end open variable universe import noncomputable private protected partial unsafe example axiom opaque "
  + "set_option attribute deriving mutual macro syntax macro_rules notation infix infixl infixr prefix postfix local "
  + "scoped export fun λ let have show from by at with match if then else do return for in calc suffices obtain "
  + "using termination_by decreasing_by Type Prop Sort").split(" "));
const LEAN_DECLARES = new Set("theorem lemma def abbrev instance structure class inductive axiom opaque".split(" "));
const LEAN_TACTICS = new Set(("intro intros exact exacts apply refine rw rwa erw nth_rw nth_rewrite simp simp_all simpa "
  + "dsimp simp_rw ring ring_nf field_simp linarith nlinarith norm_num omega constructor cases rcases rintro induction "
  + "use aesop decide rfl trivial unfold specialize ext funext congr gcongr positivity conv change subst "
  + "contradiction exfalso by_contra push_neg left right haveI letI infer_instance assumption tauto continuity "
  + "measurability fun_prop filter_upwards split_ifs by_cases interval_cases fin_cases bound").split(" "));
const LEAN_IDENT = /[\p{L}_][\p{L}\p{N}_'!?₀-₉ₐ-ₜᵢ-ᵪ]*(?:\.[\p{L}_][\p{L}\p{N}_'!?₀-₉ₐ-ₜᵢ-ᵪ]*)*/uy;
const LEAN_NUMBER = /\d+(?:\.\d+)?/y;
const LEAN_OPERATOR = /[:=<>|&+\-*/^∘×→←↔↦∀∃¬∧∨≤≥≠∈∉⊆⊂⊇⊃∩∪∑∏∫⟨⟩⟪⟫‖•·√∞⁻¹≃≅⊗⊕†∂∇]+/uy;

function highlightLean(text) {
  const out = document.createDocumentFragment();
  let plain = "";
  const flush = () => { if (plain) out.append(plain); plain = ""; };
  const token = (value, kind) => { flush(); out.append(element("span", value, `lean-${kind}`)); };
  let declaring = false;
  const rest = (prefix, at) => text.startsWith(prefix, at);
  let i = 0;
  while (i < text.length) {
    if (rest("/-", i)) {                                  // block comment, nested; /-- and /-! are documentation
      let depth = 0, j = i;
      while (j < text.length) {
        if (text.startsWith("/-", j)) { depth += 1; j += 2; }
        else if (text.startsWith("-/", j)) { depth -= 1; j += 2; if (!depth) break; }
        else j += 1;
      }
      token(text.slice(i, j), rest("/--", i) || rest("/-!", i) ? "doc" : "comment");
      i = j;
      continue;
    }
    if (rest("--", i)) {
      const end = text.indexOf("\n", i);
      const j = end < 0 ? text.length : end;
      token(text.slice(i, j), "comment");
      i = j;
      continue;
    }
    if (text[i] === '"') {
      let j = i + 1;
      while (j < text.length && text[j] !== '"' && text[j] !== "\n") j += text[j] === "\\" ? 2 : 1;
      token(text.slice(i, j + 1), "string");
      i = j + 1;
      continue;
    }
    if (rest("@[", i)) {
      const end = text.indexOf("]", i);
      const j = end < 0 ? text.length : end + 1;
      token(text.slice(i, j), "attribute");
      i = j;
      continue;
    }
    LEAN_IDENT.lastIndex = i;
    const word = LEAN_IDENT.exec(text);
    if (word) {
      const value = word[0];
      if (value === "sorry" || value === "admit") token(value, "sorry");
      else if (LEAN_KEYWORDS.has(value)) token(value, "keyword");
      else if (declaring) token(value, "declaration");
      else if (LEAN_TACTICS.has(value)) token(value, "tactic");
      // A type: a capitalised name (one capital letter alone is usually a variable), or ℝ, ℂ, ℕ, ℤ, ℚ.
      else if (/^(\p{Lu}[\p{L}\p{N}_']|[ℝℂℕℤℚ])/u.test(value.split(".").pop())) token(value, "type");
      else plain += value;
      declaring = LEAN_DECLARES.has(value);
      i += value.length;
      continue;
    }
    LEAN_NUMBER.lastIndex = i;
    const number = /[\p{L}\p{N}_]/u.test(text[i - 1] || "") ? null : LEAN_NUMBER.exec(text);
    if (number) {
      token(number[0], "number");
      i += number[0].length;
      continue;
    }
    LEAN_OPERATOR.lastIndex = i;
    const operator = LEAN_OPERATOR.exec(text);
    if (operator) {
      token(operator[0], "operator");
      i += operator[0].length;
      continue;
    }
    if (!/\s/.test(text[i])) declaring = false;
    plain += text[i];
    i += 1;
  }
  flush();
  return out;
}

function leanBlock(text, className = "code") {
  const pre = element("pre", undefined, `${className} lean-code`);
  const code = element("code");
  code.append(highlightLean(text));
  pre.append(code);
  return pre;
}

function renderMarkdown(text, base) {
  const root = document.createDocumentFragment();
  const lines = text.replace(/\r/g, "").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim() || /^\s*<[^>]+>\s*(<\/[^>]+>)?\s*$/.test(line)) { i += 1; continue; }   // blank, or an HTML anchor
    if (line.trimStart().startsWith("```")) {
      const language = line.trim().slice(3).trim().toLowerCase();
      const code = [];
      for (i += 1; i < lines.length && !lines[i].trimStart().startsWith("```"); i += 1) code.push(lines[i]);
      i += 1;
      if (language === "lean" || language === "lean4") {
        root.append(leanBlock(code.join("\n"), "md-code"));
      } else {
        const pre = element("pre", undefined, "md-code");
        pre.append(element("code", code.join("\n")));
        root.append(pre);
      }
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      const node = element(`h${Math.min(heading[1].length + 1, 6)}`);
      node.append(inline(heading[2], base));
      root.append(node);
      i += 1;
      continue;
    }
    if (line.trimStart().startsWith("|")) {
      const table = element("table", undefined, "md-table");
      for (; i < lines.length && lines[i].trimStart().startsWith("|"); i += 1) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        if (cells.every((c) => /^:?-{2,}:?$/.test(c))) continue;
        const row = element("tr");
        for (const cell of cells) {
          const td = element(table.rows.length ? "td" : "th");
          td.append(inline(cell, base));
          row.append(td);
        }
        table.append(row);
      }
      root.append(table);
      continue;
    }
    const bullet = /^(\s*)([-*]|\d+\.)\s+(.*)$/;
    if (bullet.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const list = element(ordered ? "ol" : "ul", undefined, "md-list");
      if (ordered) list.start = Number(line.match(/\d+/)[0]);
      // A blank line inside the list, followed by an indented line or another item of it.
      const continues = (at) => !lines[at].trim() && at + 1 < lines.length
        && (bullet.test(lines[at + 1]) && /^\s/.test(lines[at + 1]) || /^\s{2,}\S/.test(lines[at + 1])
            || bullet.test(lines[at + 1]) && /^\s*\d+\./.test(lines[at + 1]) === ordered);
      // Items indented further than the first are a list inside the item before them. A wrapped
      // line goes on the item it wraps; after a blank line, an indented paragraph goes on the
      // top-level item.
      const indent = line.match(bullet)[1].length;
      let last = null;
      let afterBlank = false;
      for (; i < lines.length && (bullet.test(lines[i]) || /^\s{2,}\S/.test(lines[i]) || continues(i)); i += 1) {
        if (!lines[i].trim()) { afterBlank = true; continue; }
        const item = lines[i].match(bullet);
        if (item) {
          const li = element("li");
          li.append(inline(item[3], base));
          if (item[1].length > indent && list.lastChild) {
            const tag = /^\d+\./.test(item[2]) ? "OL" : "UL";
            let sub = list.lastChild.lastElementChild;
            if (!sub || sub.tagName !== tag || !sub.classList.contains("md-sublist") || afterBlank) {
              sub = element(tag.toLowerCase(), undefined, "md-list md-sublist");
              if (tag === "OL") sub.start = Number(item[2].slice(0, -1));
              list.lastChild.append(sub);
            }
            sub.append(li);
          } else {
            list.append(li);
          }
          last = li;
        } else if (afterBlank && list.lastChild) {
          last = element("p", undefined, "md-item-paragraph");
          last.append(inline(lines[i].trim(), base));
          list.lastChild.append(last);
        } else if (last) {
          last.append(" ", inline(lines[i].trim(), base));
        }
        afterBlank = false;
      }
      root.append(list);
      continue;
    }
    if (line.startsWith(">")) {
      const quote = element("blockquote");
      const text = [];
      for (; i < lines.length && lines[i].startsWith(">"); i += 1) text.push(lines[i].replace(/^>\s?/, ""));
      quote.append(inline(text.join(" "), base));
      root.append(quote);
      continue;
    }
    const paragraph = [];
    for (; i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|\s*\||\s*([-*]|\d+\.)\s|>|\s*<)/.test(lines[i]); i += 1) {
      paragraph.push(lines[i].trim());
    }
    if (!paragraph.length) { paragraph.push(line.trim()); i += 1; }
    const p = element("p");
    p.append(inline(paragraph.join(" "), base));
    root.append(p);
  }
  return root;
}

const SOURCES = {
  physlib: ["Physlib", "From Physlib's contribution handbook"],
  replaces: ["PhyslibFrontier", "PhyslibFrontier's own version of a Physlib page"],
  frontier: ["PhyslibFrontier", "PhyslibFrontier's own page"],
};
let reviewing = null;

async function showReviewing(argument) {
  reviewing = reviewing || await api("/api/reviewing");
  const available = reviewing.available;
  $("#reviewing-unavailable").hidden = available;
  if (!available) return;
  $("#review-model").textContent = reviewing.model ? `the reviewers' model (${reviewing.model})` : "the reviewers' model";
  $("#excluded-pages").textContent = reviewing.physlib_exclude.length
    ? ` (left out now: ${reviewing.physlib_exclude.join(", ")})` : "";

  // Which page to show: #reviewing/<handbook>:<page>, or the first PhyslibFrontier page of the Code handbook.
  const [wantedBook, wantedPage] = decodeURIComponent(argument || "").split(":");
  const book = reviewing.handbooks.find((h) => h.name === wantedBook) || reviewing.handbooks[0];
  const page = book.pages.find((p) => p.name === wantedPage)
    || book.pages.find((p) => p.source !== "physlib") || book.pages[0];

  $("#handbook-list").replaceChildren(...reviewing.handbooks.map((handbook) => {
    const group = element("div", undefined, "handbook-group");
    const title = element("p", undefined, "handbook-name");
    title.append(element("strong", `${handbook.name} handbook`), element("span", ` for ${handbook.used_for}`, "muted"));
    const pages = element("ul");
    for (const p of handbook.pages) {
      const item = element("li");
      const a = element("a", p.name.replace(/\.md$/, ""));
      a.href = `#reviewing/${encodeURIComponent(`${handbook.name}:${p.name}`)}`;
      if (handbook === book && p === page) a.setAttribute("aria-current", "page");
      a.append(element("span", SOURCES[p.source][0], `source source-${p.source}`));
      item.append(a);
      pages.append(item);
    }
    group.append(title, pages);
    return group;
  }));

  const reader = $("#handbook-reader");
  const head = element("div", undefined, "reader-head");
  const where = element("p", undefined, "muted small");
  where.append(`${book.name} handbook · ${SOURCES[page.source][1]}`);
  const actions = element("p", undefined, "reader-actions");
  const edit = link("Suggest an edit ↗", page.edit_url);
  edit.className = "button button--secondary";
  actions.append(edit, link("View on GitHub ↗", page.url));
  head.append(where, actions);
  const body = element("div", undefined, "md");
  body.append(renderMarkdown(page.text, page.url));
  reader.replaceChildren(head, body);

  $("#ci-list").replaceChildren(...reviewing.ci.map((check) => {
    const item = element("li", undefined, "ci-check");
    const name = link(check.name, check.url);
    name.className = "ci-name";
    const what = element("p");
    what.append(inline(check.checks || "", check.url));
    item.append(name, what);
    if (check.origin) item.append(element("p", `From: ${check.origin.replace(/`/g, "")}`, "muted small"));
    return item;
  }));
  $("#review-prompts").replaceChildren(...reviewing.prompts.map((prompt) => {
    const box = element("details", undefined, "file prompt");
    const summary = element("summary", `${prompt.name}: its instructions`);
    const body = element("div", undefined, "md");
    body.append(renderMarkdown(prompt.text, prompt.url));
    const actions = element("p", undefined, "reader-actions");
    actions.append(link("Suggest an edit ↗", prompt.edit_url), link("View on GitHub ↗", prompt.url));
    box.append(summary, actions, body);
    return box;
  }));
}

// ------------------------------------------------------------ how it behaves

let behaviour = null;
let pendingAnchor = null;   // where a link with data-anchor goes, once its page is shown

function behaviourSteps(steps, className) {
  const list = element("ol", undefined, className);
  for (const step of steps) {
    const item = element("li", undefined, `step step-${step.keyword.toLowerCase()}`);
    item.append(element("span", step.keyword, "step-keyword"), element("span", step.text, "step-text"));
    list.append(item);
  }
  return list;
}

async function showBehaviour(argument) {
  behaviour = behaviour || await api("/api/behaviour");
  $("#behaviour-unavailable").hidden = behaviour.available;
  if (!behaviour.available) return;
  // Which part to show: #behaviour/<part>, or the first (the writer).
  const feature = behaviour.features.find((f) => f.part === decodeURIComponent(argument || ""))
    || behaviour.features[0];

  $("#behaviour-parts").replaceChildren(...behaviour.features.map((f) => {
    const chip = element("a", undefined, "filter-chip");
    chip.href = `#behaviour/${encodeURIComponent(f.part)}`;
    chip.append(f.part, element("span", ` ${f.scenario_count}`, "chip-count"));
    if (f === feature) chip.setAttribute("aria-current", "page");
    return chip;
  }));

  const head = element("div", undefined, "reader-head");
  const where = element("p", undefined, "muted small");
  where.append(`The ${feature.part}${feature.what ? `: ${feature.what}` : ""} · ${feature.scenario_count} scenarios`);
  const actions = element("p", undefined, "reader-actions");
  const edit = link("Suggest an edit ↗", feature.edit_url);
  edit.className = "button button--secondary";
  actions.append(edit, link("View on GitHub ↗", feature.url), link("The tests behind it ↗", feature.tests_url));
  head.append(where, actions);

  const body = [head];
  const ruleIds = Object.fromEntries(feature.rules.map((rule, index) => [rule.name, `rule-${feature.part}-${index + 1}`]));
  if (feature.commands) body.push(behaviourCommands(feature, ruleIds));
  body.push(element("h2", feature.name, "behaviour-name"));
  if (feature.description) body.push(element("p", feature.description, "behaviour-description"));
  if (feature.background.length) {
    const background = element("div", undefined, "behaviour-background");
    background.append(element("p", "In every scenario below", "behaviour-label"), behaviourSteps(feature.background, "steps"));
    body.push(background);
  }
  const contents = element("nav", undefined, "behaviour-contents");
  contents.setAttribute("aria-label", "Rules");
  const rules = [];
  feature.rules.forEach((rule, index) => {
    const id = `rule-${feature.part}-${index + 1}`;
    if (rule.name) {
      const a = element("a", rule.name);
      a.href = `#behaviour/${encodeURIComponent(feature.part)}`;
      a.dataset.anchor = id;
      contents.append(a);
    }
    const section = element("section", undefined, "behaviour-rule");
    section.id = id;
    if (rule.name) section.append(element("h3", rule.name, "rule-name"));
    if (rule.description) section.append(element("p", rule.description, "muted"));
    if (rule.background.length) {
      const background = element("div", undefined, "behaviour-background");
      background.append(element("p", "In every scenario of this rule", "behaviour-label"), behaviourSteps(rule.background, "steps"));
      section.append(background);
    }
    const scenarios = element("div", undefined, "scenarios");
    for (const scenario of rule.scenarios) {
      const card = element("div", undefined, "scenario");
      card.append(element("p", scenario.name, "scenario-name"), behaviourSteps(scenario.steps, "steps"));
      scenarios.append(card);
    }
    section.append(scenarios);
    rules.push(section);
  });
  if (contents.childElementCount > 1) body.push(contents);
  $("#behaviour-feature").replaceChildren(...body, ...rules);
  // A link from another page to a place on this one (data-anchor), now that it exists.
  if (pendingAnchor) {
    document.getElementById(pendingAnchor)?.scrollIntoView({ block: "start" });
    pendingAnchor = null;
  }
}

// A part's commands at a glance (Behaviour/<Part>Commands.toml): what each does and when it stops, with
// links to the rules below that test it.
function behaviourCommands(feature, ruleIds) {
  const table = feature.commands;
  const rich = (tag, text, className) => {   // an element holding text with `code` and **bold**
    const node = element(tag, undefined, className);
    node.append(inline(text));
    return node;
  };
  const section = element("section", undefined, "behaviour-commands");
  section.id = `${feature.part}-commands`;
  const heading = element("div", undefined, "behaviour-commands-head");
  const edit = link("Suggest an edit ↗", table.edit_url);
  heading.append(element("h2", table.title, "behaviour-name"), edit);
  section.append(heading);
  if (table.intro) section.append(rich("p", table.intro, "behaviour-description"));
  const testedBy = (rules) => {
    const known = rules.filter((name) => ruleIds[name]);
    if (!known.length) return null;
    const p = element("p", "Tested by: ", "muted small tested-by");
    known.forEach((name, index) => {
      const a = element("a", name);
      a.href = `#behaviour/${encodeURIComponent(feature.part)}`;
      a.dataset.anchor = ruleIds[name];
      p.append(...(index ? ["; ", a] : [a]));
    });
    return p;
  };
  const grid = element("table", undefined, "commands-table");
  const head = element("tr");
  for (const label of ["Command", "What it does", "When it stops"]) head.append(element("th", label));
  const thead = element("thead");
  thead.append(head);
  grid.append(thead);
  const rows = element("tbody");
  for (const entry of table.commands) {
    const row = element("tr");
    const command = element("td", undefined, "command-cell");
    command.append(element("code", entry.command));
    if (entry.also) command.append(rich("span", entry.also, "muted small command-also"));
    const does = rich("td", entry.does);
    does.dataset.label = "What it does";
    const proof = testedBy(entry.rules);
    if (proof) does.append(proof);
    const stops = rich("td", entry.stops);
    stops.dataset.label = "When it stops";
    row.append(command, does, stops);
    rows.append(row);
  }
  grid.append(rows);
  const scroller = element("div", undefined, "commands-scroll");
  scroller.append(grid);
  section.append(scroller);
  for (const note of table.notes) {
    const block = element("div", undefined, "commands-note");
    block.append(rich("h3", note.title, "rule-name"), ...note.text.map((paragraph) => rich("p", paragraph)));
    const proof = testedBy(note.rules);
    if (proof) block.append(proof);
    section.append(block);
  }
  return section;
}

// ------------------------------------------------------------ progress

// One page for every goal and the work on it (#workflow), laid out as projects that readers could
// follow have done it: the goals as rows, each with a plain status word and, only when something is
// happening, a line saying what; the changes in progress, each with its steps; and a digest of what
// happened, day by day. Everything comes from the repository, Gerrit and the reviewer (never set by
// hand), from /api/activity, /api/questions, /api/directions, /api/papers and /api/votes, and it
// updates every 30 seconds while it is open.

const GOAL_KINDS = [
  { kind: "direction", title: "Directions", purpose: "Formalize established physics that will be generally useful." },
  { kind: "question", title: "Questions", purpose: "Answer questions physicists want answered, with the evidence in Lean." },
  { kind: "paper", title: "Papers", purpose: "Get research papers' results into the library, and establish they are correct." },
];
const LIVE = new Set(["working", "in_review", "sent_back", "approved"]);
const STEPS = ["Security check", "Build", "Review", "Merged"];
const DAY = 24 * 60 * 60;
let progressTimer = null;
let progressData = null;

// The goal a change is for, as "question/<id>", "direction/<id>" or "paper/<id>". (Claims from before
// questions were renamed call a question a "goal".)
function changeGoal(change) {
  if (change.question) return `question/${change.question}`;
  if (change.direction) return `direction/${change.direction}`;
  if (change.paper) return `paper/${change.paper}`;
  if (change.claim?.item) return `${change.claim.kind === "goal" ? "question" : change.claim.kind}/${change.claim.item}`;
  return null;
}

// A change the Arena itself made: adding, editing, moving or removing a goal a maintainer decided on.
function isHousekeeping(change) {
  return /^(add|edit|remove)-|-to-/.test(change.task || "");
}

// A claim let go before anything was uploaded: it holds no work, so the page leaves it out.
function isReleasedClaim(change) {
  return change.status === "abandoned" && !change.events.some((event) => event.kind === "upload");
}

function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function duration(seconds) {
  const minutes = Math.max(0, Math.round((Date.now() / 1000 - seconds) / 60));
  return minutes < 60 ? `${minutes} min` : minutes < 60 * 24 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min`
    : plural(Math.round(minutes / 60 / 24), "day");
}

// Which of STEPS a change has reached (0 to 3), and whether the review stopped there.
function changeStep(change) {
  if (change.status === "approved" || change.status === "merged") return { at: 3, stopped: false };
  if (change.status === "sent_back") {
    const votes = change.votes || {};
    return { at: votes["Security check"] < 0 ? 0 : votes.CI < 0 ? 1 : 2, stopped: true };
  }
  if (change.status === "in_review" && change.progress) {
    return { at: [0, 1, 1, 2][reviewStep(change.progress)] ?? 0, stopped: false };
  }
  return { at: 0, stopped: false };
}

// Why a change was sent back, in one sentence from the reviewer's verdict.
function sentBackReason(change) {
  const verdict = [...change.events].reverse().find((event) => event.kind === "sent_back");
  const text = verdict?.detail || "";
  const reason = /Security check: (?:blocked|failed)[^.]*\.|`[^`]+` failed[^.]*\.|CI: failed[^.]*\.|Code review: [^.]*\./.exec(text);
  return reason ? reason[0] : change.status_text;
}

// Why a change was closed without merging, in a few words.
function closedReason(change) {
  const last = change.events[change.events.length - 1];
  const text = last?.detail || "";
  if (/at most \d+ patch sets/.test(text)) return "it was sent back too many times";
  if (/claim[^.]*lapsed/.test(text)) return "its writer's time ran out";
  return "";
}

// What is happening on a goal now, in one line: who, doing what, for how long.
function nowNote(change) {
  const who = change.author || "A writer";
  if (change.status === "working") {
    const until = change.claim?.deadline && !change.claim.lapsed
      ? ` · until ${new Date(change.claim.deadline * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "";
    return `Being written by ${who} · ${duration(change.created)}${until}`;
  }
  if (change.status === "in_review") {
    return change.progress ? `Change in review: ${STEPS[changeStep(change).at].toLowerCase()} · ${duration(change.progress.started)}`
      : `Change waiting for the reviewer · ${duration(change.updated)}`;
  }
  if (change.status === "sent_back") return `Change sent back for changes · waiting for ${who} to revise it`;
  if (change.status === "approved") return "Change passed review · merging";
  return change.status_text;
}

function voteControl(item, title, votes) {
  const box = element("div", undefined, "row-vote");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", `Vote on ${title}`);
  const up = element("button", "▲", "row-vote-button");
  const down = element("button", "▼", "row-vote-button");
  const score = element("span", String(votes.votes[item] || 0), "row-vote-score");
  const show = (total, mine) => {
    score.textContent = String(total);
    up.setAttribute("aria-pressed", String(mine === 1));
    down.setAttribute("aria-pressed", String(mine === -1));
  };
  show(votes.votes[item] || 0, votes.mine[item] || 0);
  for (const [button, value, words] of [[up, 1, "Upvote"], [down, -1, "Downvote"]]) {
    button.type = "button";
    button.title = words;
    button.setAttribute("aria-label", `${words} ${title}`);
    button.addEventListener("click", async () => {
      if (!state.user) return $("#access-dialog").showModal();
      const next = button.getAttribute("aria-pressed") === "true" ? 0 : value;
      try {
        const result = await api("/api/votes", { item, value: next });
        show(result.votes, result.value);
      } catch (error) {
        notice(error.message);
      }
    });
  }
  box.append(up, score, down);
  return box;
}

// A question's two parts: stated in Lean (Challenge.lean), and answered (Solution.lean).
function questionParts(entry) {
  const files = entry.evidence || {};
  const box = element("span", undefined, "question-parts");
  for (const [done, words] of [[files["Challenge.lean"], "Question stated"], [files["Solution.lean"], "Answer proved"]]) {
    const part = element("span", undefined, `question-part${done ? " done" : ""}`);
    part.append(element("span", done ? "✓" : "○", "question-mark"), document.createTextNode(words));
    part.title = `${words}: ${done ? "yes" : "not yet"}`;
    box.append(part);
  }
  return box;
}

// The goals, each with its changes over the last 30 days, the one in flight, and its status word.
function progressGoals(data) {
  const byGoal = new Map();
  for (const change of data.activity.changes) {
    const key = changeGoal(change);
    if (!key || isHousekeeping(change)) continue;
    if (!byGoal.has(key)) byGoal.set(key, []);
    byGoal.get(key).push(change);
  }
  const recent = Date.now() / 1000 - 30 * DAY;
  const make = (kind, entry, title, byline, text, started) => {
    const item = `${kind}/${entry.id}`;
    const changes = byGoal.get(item) || [];
    const merged = changes.filter((c) => c.status === "merged").sort((a, b) => b.updated - a.updated);
    const live = changes.filter((c) => LIVE.has(c.status)).sort((a, b) => b.updated - a.updated)[0];
    const proposed = Date.parse(/\d{4}-\d{2}-\d{2}/.exec(byline || "")?.[0] || "") / 1000;
    const status = entry.status === "finished" ? "Finished"
      : !started && !changes.some((c) => !isReleasedClaim(c)) && proposed > recent ? "Not started yet" : "Ongoing";
    return { kind, item, entry, title, byline, live, merged, status, latest: Math.max(0, ...changes.map((c) => c.updated)),
             search: [title, byline, text, ...changes.map((c) => `${c.subject} ${c.author || ""}`)].join(" ").toLowerCase() };
  };
  return [
    ...data.directions.map((d) => { const { body, credit } = parts(d.text); return make("direction", d, d.title, creditFacts(credit).join(" · "), body, false); }),
    ...data.questions.map((q) => {
      const { body, credit } = parts(q.text || "");
      return make("question", q, q.title, creditFacts(credit).join(" · "), body, Object.values(q.evidence || {}).some(Boolean));
    }),
    ...data.papers.map((p) => make("paper", p, p.title, paperByline(p), p.abstract || "", Boolean(p.links))),
  ];
}

const KIND_WORDS = { direction: "Direction", question: "Question", paper: "Paper" };
// The tasks any writer can pick up at any time, which aren't for one goal (Writer/tasks.toml).
const GENERAL_TASKS = [
  { task: "clean-up", title: "Clean up", text: "Bring code in the library up to the standard of the Physlib handbook: simpler, shorter, clearer; and tidy questions' evidence." },
  { task: "attribution", title: "Attribution", text: "Find where work is badly attributed to the existing literature, and improve it." },
  { task: "bump", title: "Version bump", text: "Move the library to more recent versions of Physlib, Mathlib and Lean." },
];
let waitingKind = "";
let waitingShown = 8;
const TASK_WORDS = { "clean-up": "Clean-up", attribution: "Attribution", bump: "Version bump" };

// What a change is for, as a small label: the kind of goal, the task, or the Arena's own change.
function kindLabel(change, goal) {
  if (isHousekeeping(change)) return change.kind;
  const kind = (goal || "").split("/")[0];
  return KIND_WORDS[kind] || TASK_WORDS[change.task] || change.kind || "Change";
}

// A change as its number and title, linked to it on the Core.
function changeLink(change, className = "") {
  const node = link("", change.url);
  if (className) node.className = className;
  node.append(element("span", `#${change.number}`, "change-number"), document.createTextNode(` ${change.subject}`));
  return node;
}

// "Work on this": copies the command that runs a writer on one goal or task, and opens it below,
// with what to do next. Pressed again, it closes.
function workCommand(command) {
  const box = element("div", undefined, "work-on");
  const button = element("button", "Work on this", "text-button work-on-button");
  button.type = "button";
  button.setAttribute("aria-expanded", "false");
  const panel = element("div", undefined, "work-on-panel");
  panel.hidden = true;
  const code = element("code", command);
  const note = element("p", "", "work-on-note");
  const setup = element("a", "the two-line setup", "work-on-setup");
  setup.href = "#home";
  setup.dataset.anchor = "run-writer-title";
  panel.append(code, note);
  button.addEventListener("click", async () => {
    const open = panel.hidden;
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    if (!open) return;
    let copied = false;
    try {
      await navigator.clipboard.writeText(command);
      copied = true;
    } catch { /* the command is shown to select and copy */ }
    note.replaceChildren(document.createTextNode(copied ? "Copied. Run it in a terminal on your computer. "
      : "Copy it and run it in a terminal on your computer. "),
      document.createTextNode("Haven't set up a writer yet? See "), setup, document.createTextNode("."));
  });
  box.append(button, panel);
  return box;
}

function kindTag(words) {
  return element("span", words, "kind-tag");
}

// A goal nobody is working on: what it is, how it stands, and its merged work.
function waitingItem(goal, votes) {
  const item = element("article", undefined, "work-item");
  item.dataset.search = goal.search;
  item.dataset.kind = goal.kind;
  const top = element("div", undefined, "work-item-top");
  const title = element("a", goal.title, "work-item-title");
  title.href = `#${goal.item}`;
  top.append(title, voteControl(goal.item, goal.title, votes));
  item.append(kindTag(KIND_WORDS[goal.kind]), top);
  if (goal.kind === "question" && goal.status !== "Not started yet") item.append(questionParts(goal.entry));
  const facts = element("p", undefined, "work-item-meta");
  if (goal.kind === "paper" && goal.entry.links) facts.append(document.createTextNode(`${plural(goal.entry.links, "result")} linked · `));
  if (goal.merged.length) {
    facts.append(document.createTextNode(`${plural(goal.merged.length, "change")} merged in 30 days · last `), when(goal.merged[0].updated));
  } else {
    facts.append(document.createTextNode(goal.status === "Not started yet" ? "Not started yet" : "No changes merged in 30 days"));
  }
  item.append(facts);
  if (goal.status !== "Finished") item.append(workCommand(`physlib-frontier work --${goal.kind} ${goal.entry.id}`));
  return item;
}

// A general task: what it is, and its merged work.
function taskItem(task, merged) {
  const item = element("article", undefined, "work-item");
  item.dataset.kind = "task";
  item.dataset.search = `${task.title} ${task.text}`.toLowerCase();
  item.append(kindTag("General task"), element("span", task.title, "work-item-title"), element("p", task.text, "work-item-text"));
  const facts = element("p", undefined, "work-item-meta");
  if (merged.length) facts.append(document.createTextNode(`${plural(merged.length, "change")} merged in 30 days · last `), when(merged[0].updated));
  else facts.append(document.createTextNode("No changes merged in 30 days"));
  item.append(facts, workCommand(`physlib-frontier work --task ${task.task}`));
  return item;
}

// A change a writer is writing, or revising after review.
function workingItem(change, titles) {
  const goal = changeGoal(change);
  const item = element("article", undefined, "work-item live");
  item.dataset.search = `${change.subject} ${change.author || ""} ${titles[goal] || ""}`.toLowerCase();
  item.append(kindTag(kindLabel(change, goal)));
  const title = goal && titles[goal] ? element("a", titles[goal], "work-item-title") : changeLink(change, "work-item-title");
  if (goal && titles[goal]) title.href = `#${goal}`;
  item.append(title);
  if (change.status === "sent_back") {
    item.append(changeLink(change));
    const why = element("p", undefined, "work-item-now");
    why.append(element("strong", "Revising after review"), document.createTextNode(` · ${sentBackReason(change)}`));
    item.append(why);
    item.append(element("p", isHousekeeping(change) ? "A maintainer decides what happens next." : `${change.author || "A writer"} · sent back ${ago(change.updated)}`, "work-item-meta"));
  } else {
    item.append(element("p", nowNote(change), "work-item-now"));
  }
  return item;
}

// A change being reviewed: its steps, and whose turn it is.
function reviewItem(change, titles) {
  const goal = changeGoal(change);
  const item = element("article", undefined, "work-item live");
  item.dataset.search = `${change.subject} ${change.author || ""} ${titles[goal] || ""}`.toLowerCase();
  item.append(kindTag(kindLabel(change, goal)));
  if (goal && titles[goal]) {
    const to = element("a", titles[goal], "work-item-title");
    to.href = `#${goal}`;
    item.append(to, changeLink(change));
  } else {
    item.append(changeLink(change, "work-item-title"));
  }
  const { at } = changeStep(change);
  const steps = element("ol", undefined, "steps-line");
  steps.setAttribute("aria-label", "Steps of the review");
  STEPS.forEach((name, index) => {
    const state = index < at ? "done" : index > at ? "next" : change.status === "in_review" && !change.progress ? "next" : "now";
    const step = element("li", undefined, `step-${state}`);
    step.append(element("span", state === "done" ? "✓" : "", "step-mark"), document.createTextNode(name));
    if (state === "now") step.setAttribute("aria-current", "step");
    steps.append(step);
  });
  item.append(steps);
  item.append(element("p", change.status === "approved" ? "Passed review · merging"
    : change.progress ? `The reviewer is on ${STEPS[at].toLowerCase()} · ${duration(change.progress.started)}`
    : `Waiting for the reviewer · ${duration(change.updated)}`, "work-item-meta"));
  return item;
}

// A merged change, as the change itself: its number and title, who made it, and when; open it for its steps.
function mergedItem(change) {
  const item = element("article", undefined, "work-item merged");
  item.dataset.search = `${change.number} ${change.subject} ${change.author || ""}`.toLowerCase();
  const row = element("details", undefined, "history-details");
  row.dataset.number = String(change.number);
  const summary = element("summary");
  summary.append(changeLink(change, "work-item-subject"));
  const meta = element("span", undefined, "work-item-meta");
  meta.append(document.createTextNode(`${change.author || "someone"} · `), when(change.updated));
  summary.append(meta);
  const steps = element("ol", undefined, "activity-feed history-steps");
  steps.append(...change.events.map((event) => logEntry(event, false)));
  row.append(summary, steps);
  item.append(row);
  return item;
}

function dayName(seconds) {
  const day = new Date(seconds * 1000);
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((start(new Date()) - start(day)) / (DAY * 1000));
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return day.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
}

function emptyColumn(words) {
  return element("p", words, "work-empty");
}

function filterProgress() {
  const words = $("#progress-search").elements.q.value.toLowerCase().split(/\s+/).filter(Boolean);
  // The search and the kind chips narrow the goals and tasks waiting for work.
  // Of the items that match, the first waitingShown are shown; "Show more" shows the rest.
  let matching = 0;
  for (const node of document.querySelectorAll("#items-waiting .work-item[data-search]")) {
    const matches = (!waitingKind || node.dataset.kind === waitingKind) && words.every((word) => node.dataset.search.includes(word));
    if (matches) matching++;
    node.hidden = !matches || matching > waitingShown;
  }
  const more = $("#waiting-more");
  more.hidden = matching <= waitingShown;
  more.textContent = `Show ${matching - waitingShown} more`;
  const counted = [...document.querySelectorAll("#items-waiting .work-item:not(.proposed)")]
    .filter((node) => (!waitingKind || node.dataset.kind === waitingKind) && words.every((word) => node.dataset.search.includes(word)));
  $("#count-waiting").textContent = String(counted.length);
  for (const chip of document.querySelectorAll("#waiting-filter .filter-chip")) chip.setAttribute("aria-pressed", String(chip.dataset.kind === waitingKind));
}

let mergedShown = 12;

function renderProgress() {
  const data = progressData;
  const goals = progressGoals(data);
  const titles = Object.fromEntries(goals.map((goal) => [goal.item, goal.title]));
  const votes = data.votes;
  const changes = data.activity.changes;
  // The Arena's own changes in flight (a goal being added, edited or removed) aren't writers' work: they
  // show among the goals waiting, as proposed.
  const live = changes.filter((c) => LIVE.has(c.status) && !isHousekeeping(c));
  const arenaLive = changes.filter((c) => LIVE.has(c.status) && isHousekeeping(c));
  const merged = changes.filter((c) => c.status === "merged" && !isHousekeeping(c)).sort((a, b) => b.updated - a.updated);

  $("#ways-approve").hidden = !state.user?.maintainer;

  // The status line, in words.
  const status = $("#progress-status");
  const writers = new Set(live.filter((c) => c.status === "working" || c.status === "sent_back").map((c) => c.author)).size;
  status.replaceChildren(document.createTextNode(`${writers ? `${plural(writers, "writer")} at work` : "No writer at work right now"} · `));
  if (merged[0]) status.append(document.createTextNode("last merged "), when(merged[0].updated), document.createTextNode(" · "));
  status.append(document.createTextNode(`${merged.filter((c) => c.updated > Date.now() / 1000 - 7 * DAY).length} merged in the last 7 days`));

  // Waiting for work: ongoing goals with nothing in flight, the recently active first; goals nobody has
  // started fold into one line at the bottom.
  const order = (a, b) => b.latest - a.latest || (votes.votes[b.item] || 0) - (votes.votes[a.item] || 0)
    || GOAL_KINDS.findIndex((k) => k.kind === a.kind) - GOAL_KINDS.findIndex((k) => k.kind === b.kind);
  const waiting = goals.filter((goal) => goal.status !== "Finished" && !goal.live).sort(order);
  // Goals with work come first, then the general tasks, then goals not started yet; "Show more" shows the rest.
  const taskMerged = (task) => merged.filter((c) => c.task === task);
  const waitingNodes = waiting.filter((goal) => goal.status !== "Not started yet").map((goal) => waitingItem(goal, votes));
  waitingNodes.push(...GENERAL_TASKS.map((task) => taskItem(task, taskMerged(task.task))));
  waitingNodes.push(...waiting.filter((goal) => goal.status === "Not started yet").map((goal) => waitingItem(goal, votes)));
  for (const c of arenaLive) {
    const item = element("article", undefined, "work-item proposed");
    item.dataset.kind = c.task.replace(/^.*-/, "");
    item.dataset.search = c.subject.toLowerCase();
    const title = link(c.subject.replace(/^[A-Z][a-z]+ [a-z]+:\s*/, ""), c.url);
    title.className = "work-item-title";
    const state = c.status === "sent_back" ? `approved, but ${sentBackReason(c).replace(/\.$/, "").toLowerCase()}; a maintainer decides what happens next`
      : "approved, being added";
    item.append(kindTag(c.kind), title, element("p", `${state} · ${ago(c.updated)}`, "work-item-meta"));
    waitingNodes.push(item);
  }
  for (const s of data.activity.submissions.filter((s) => s.status === "pending")) {
    const item = element("article", undefined, "work-item proposed");
    item.dataset.kind = s.kind;
    item.dataset.search = `${s.title || ""} ${s.author}`.toLowerCase();
    const title = state.user?.maintainer ? element("a", s.title || `from @${s.author}`, "work-item-title") : element("span", s.title || `from @${s.author}`, "work-item-title");
    if (state.user?.maintainer) title.href = "#review";
    item.append(kindTag(`Proposed ${(KIND_WORDS[s.kind] || "goal").toLowerCase()}`), title,
                element("p", `by @${s.author} · waiting for a maintainer · ${ago(s.created_at)}`, "work-item-meta"));
    waitingNodes.push(item);
  }
  $("#items-waiting").replaceChildren(...(waitingNodes.length ? waitingNodes : [emptyColumn("Every goal is being worked on.")]));

  // Being worked on: writers writing, or revising after review; and how many writers on each kind of task.
  const working = live.filter((c) => c.status === "working" || c.status === "sent_back").sort((a, b) => b.updated - a.updated);
  $("#count-working").textContent = String(working.length);
  const byKind = {};
  for (const change of working) {
    const words = kindLabel(change, changeGoal(change));
    byKind[words] = (byKind[words] || 0) + 1;
  }
  $("#working-breakdown").textContent = working.length
    ? Object.entries(byKind).map(([words, n]) => (n === 1 ? `1 on a ${words.toLowerCase()}` : `${n} on ${words.toLowerCase()}s`)).join(" · ")
    : "Writers writing or revising a change.";
  $("#items-working").replaceChildren(...(working.length ? working.map((c) => workingItem(c, titles))
    : [emptyColumn("No writer is working right now. When one starts on a goal, it shows here.")]));

  // Under review.
  const reviewing = live.filter((c) => c.status === "in_review" || c.status === "approved").sort((a, b) => b.updated - a.updated);
  $("#count-review").textContent = String(reviewing.length);
  $("#items-review").replaceChildren(...(reviewing.length ? reviewing.map((c) => reviewItem(c, titles))
    : [emptyColumn("Nothing is being reviewed right now.")]));

  // Recently merged: the last 7 days.
  const open = new Set([...document.querySelectorAll("#items-merged details[open]")].map((d) => d.dataset.number));
  const week = merged.filter((c) => c.updated > Date.now() / 1000 - 7 * DAY);
  $("#count-merged").textContent = String(week.length);
  const shown = week.slice(0, mergedShown);
  const mergedNodes = [];
  let day = null;
  for (const change of shown) {
    const name = dayName(change.updated);
    if (name !== day) { mergedNodes.push(element("h3", name, "work-day")); day = name; }
    const node = mergedItem(change);
    node.querySelector("details").open = open.has(String(change.number));
    mergedNodes.push(node);
  }
  $("#items-merged").replaceChildren(...(mergedNodes.length ? mergedNodes : [emptyColumn("Nothing merged in the last 7 days.")]));
  $("#merged-more").hidden = week.length <= mergedShown;

  // Finished goals, folded away below.
  const finished = goals.filter((goal) => goal.status === "Finished");
  $("#goal-finished").hidden = !finished.length;
  $("#goal-finished-summary").textContent = `Finished goals · ${finished.length}`;
  $("#items-finished").replaceChildren(...finished.map((goal) => waitingItem(goal, votes)));

  $("#progress-updated").textContent = `As of ${new Date().toLocaleTimeString()}; it updates every 30 seconds. ${data.activity.error || ""}`;
  filterProgress();
}

async function showProgress() {
  const [activity, questions, directions, papers, votes] = await Promise.all([
    api("/api/activity"), api("/api/questions"), api("/api/directions"), api("/api/papers"), api("/api/votes")]);
  progressData = { activity, questions: questions.questions, directions: directions.directions, papers: papers.papers, votes };
  renderProgress();
  const error = questions.error || directions.error || papers.error;
  if (error) notice(error);
}

$("#progress-search").addEventListener("input", filterProgress);
$("#progress-search").addEventListener("submit", (event) => event.preventDefault());
$("#merged-more").addEventListener("click", () => { mergedShown += 20; renderProgress(); });
$("#waiting-more").addEventListener("click", () => { waitingShown = Infinity; filterProgress(); });
for (const chip of document.querySelectorAll("#waiting-filter .filter-chip")) {
  chip.addEventListener("click", () => { waitingKind = chip.dataset.kind; filterProgress(); });
}

const VIEWS = {
  home: () => {},
  workflow: showProgress,
  // The Goals and Activity pages, and the board and progress pages that tried them out, are now Workflow.
  progress: showProgress,
  board: showProgress,
  activity: showProgress,
  reviewing: showReviewing,
  behaviour: showBehaviour,
  goals: showProgress,
  question: (id) => showEntry("question", id),
  // Links from before questions were renamed: #goal/<id> is now #question/<id>.
  goal: (id) => location.replace(`#question/${id}`),
  direction: (id) => showEntry("direction", id),
  directions: showProgress,
  papers: showProgress,
  paper: (id) => showEntry("paper", id),
  submit: showSubmit,
  mine: showMine,
  review: showReview,
  moderate: showModerate,
  about: () => {},
};

async function route() {
  const [name, ...rest] = (location.hash.slice(1) || "home").split("/");
  const argument = rest.length ? rest.join("/") : undefined;
  const view = VIEWS[name] ? name : "home";
  notice("");
  // Directions and papers are lists on the Goals page, and their own pages belong under it.
  const page = { goals: "workflow", activity: "workflow", board: "workflow", progress: "workflow", directions: "workflow",
                 papers: "workflow", submit: "workflow", question: "entry", direction: "entry", paper: "entry" }[view] || view;
  const area = { entry: "workflow", submit: "workflow", mine: "workflow", review: "workflow", moderate: "workflow" }[page] || page;
  if (view !== "submit" && $("#submit-dialog").open) $("#submit-dialog").close();
  for (const section of document.querySelectorAll("main > section")) {
    section.hidden = section.dataset.view !== page;
  }
  for (const link of document.querySelectorAll(".arena-header-links a")) {
    const target = link.getAttribute("href").slice(1);
    if (!link.dataset.anchor && target === area) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  // A menu is marked current when it holds the current page, and every menu closes on navigation.
  for (const menu of document.querySelectorAll(".nav-menu")) {
    menu.classList.toggle("current", Boolean(menu.querySelector("a[aria-current]")));
    menu.open = false;
  }
  closePhoneNav();
  clearInterval(progressTimer);
  if (page === "workflow" && view !== "submit") {
    progressTimer = setInterval(() => {
      if (!document.hidden) showProgress().catch((error) => notice(error.message));
    }, 30_000);
  }
  try {
    await VIEWS[view](argument);
  } catch (error) {
    notice(error.message);
  }
}

// ------------------------------------------------------------ start

// Header menus, as on physlib.io: pointing at a tab (or clicking it) opens its links in a panel across the
// page, over a blurred backdrop. One is open at a time; Escape, a click elsewhere or leaving the header closes it.
const menus = [...document.querySelectorAll(".nav-menu")];
const scrim = $(".nav-scrim");
const pointer = matchMedia("(hover: hover) and (pointer: fine)");
let menuTimer = null;
function openMenu(menu) {
  clearTimeout(menuTimer);
  for (const other of menus) other.open = other === menu;
}
function closeMenus() {
  clearTimeout(menuTimer);
  for (const menu of menus) menu.open = false;
}
for (const menu of menus) {
  menu.addEventListener("toggle", () => {
    if (menu.open) for (const other of menus) if (other !== menu) other.open = false;
    scrim.hidden = !menus.some((m) => m.open);
  });
  const summary = menu.querySelector("summary");
  summary.addEventListener("mouseenter", () => { if (pointer.matches) openMenu(menu); });
  // With a mouse, the tab opened on pointing at it, so a click keeps it open rather than closing it.
  summary.addEventListener("click", (event) => {
    if (pointer.matches && menu.open) event.preventDefault();
  });
  for (const a of menu.querySelectorAll(".nav-menu-links a")) a.addEventListener("click", closeMenus);
}
for (const a of document.querySelectorAll("#arena-nav > a")) {
  a.addEventListener("mouseenter", () => { if (pointer.matches) closeMenus(); });
}
$(".arena-header").addEventListener("mouseleave", () => { if (pointer.matches) menuTimer = setTimeout(closeMenus, 200); });
$(".arena-header").addEventListener("mouseenter", () => clearTimeout(menuTimer));
scrim.addEventListener("click", closeMenus);

// The phone menu: the header's tabs as a full-screen list, a menu opening in place (built from #arena-nav, so
// the links are kept in one place).
const phoneNav = $("#phone-nav");
const burger = $(".nav-burger");
const CHEVRON = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="m9 6 6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function phoneLink(a) {
  const copy = a.cloneNode(true);
  copy.className = "phone-nav-item";
  return copy;
}
function showPhoneNav(menu) {
  const items = [];
  if (!menu) {
    for (const node of $("#arena-nav").children) {
      if (node.matches("a")) items.push(phoneLink(node));
      else {
        const open = element("button", node.querySelector("summary").textContent, "phone-nav-item");
        open.type = "button";
        open.insertAdjacentHTML("beforeend", CHEVRON);
        open.addEventListener("click", () => showPhoneNav(node));
        items.push(open);
      }
    }
  } else {
    const back = element("button", undefined, "phone-nav-back");
    back.type = "button";
    back.setAttribute("aria-label", "Back");
    back.innerHTML = CHEVRON.replace('d="m9 6 6 6-6 6"', 'd="m15 6-6 6 6 6"');
    back.addEventListener("click", () => showPhoneNav());
    items.push(back, element("p", menu.querySelector("summary").textContent, "phone-nav-label"));
    for (const a of menu.querySelectorAll(".nav-menu-links a")) if (!a.hidden) items.push(phoneLink(a));
  }
  phoneNav.querySelector(".phone-nav-body").replaceChildren(...items);
  phoneNav.querySelector(".phone-nav-body").querySelector("a, button")?.focus();
}
function closePhoneNav() {
  if (phoneNav.hidden) return;
  phoneNav.hidden = true;
  burger.setAttribute("aria-expanded", "false");
  document.body.style.overflow = "";
}
burger.addEventListener("click", () => {
  phoneNav.hidden = false;
  burger.setAttribute("aria-expanded", "true");
  document.body.style.overflow = "hidden";
  showPhoneNav();
});
phoneNav.querySelector(".phone-nav-close").addEventListener("click", () => { closePhoneNav(); burger.focus(); });
phoneNav.addEventListener("click", (event) => { if (event.target.closest("a")) closePhoneNav(); });
document.addEventListener("click", (event) => {
  for (const menu of menus) if (!menu.contains(event.target)) menu.open = false;
  const anchor = event.target.closest("[data-anchor]");
  if (anchor?.dataset.writerTab) showWriterTab(anchor.dataset.writerTab);
  if (anchor) pendingAnchor = anchor.dataset.anchor;   // for a page that is still loading (showBehaviour)
  if (anchor) setTimeout(() => document.getElementById(anchor.dataset.anchor)?.scrollIntoView({ block: "start" }), 50);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  closeMenus();
  if (!phoneNav.hidden) { closePhoneNav(); burger.focus(); }
});

// Copy buttons next to commands.
// "Run a writer": the home page's box shows the steps for what you choose to run it with (its
// heading is the choice). The choice is remembered in this browser.
const WRITER_CHOICE = "arena.writer";
function showWriterTab(name) {
  if (!document.querySelector(`[data-writer-panel="${name}"]`)) name = "claude";
  $("#writer-choice").value = name;
  for (const panel of document.querySelectorAll("[data-writer-panel]")) panel.hidden = panel.dataset.writerPanel !== name;
  try { localStorage.setItem(WRITER_CHOICE, name); } catch { /* not remembered */ }
}
$("#writer-choice").addEventListener("change", (event) => showWriterTab(event.target.value));
try { showWriterTab(localStorage.getItem(WRITER_CHOICE) || "claude"); } catch { showWriterTab("claude"); }

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    const text = button.parentElement.querySelector("code").textContent;
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select and copy";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 2000);
  });
}

// The form asks for an arXiv ID for a paper, and a title otherwise.
function showKindFields() {
  const kind = $("#submit-form").elements.kind.value;
  for (const field of document.querySelectorAll("[data-for-kind]")) {
    const shown = field.dataset.forKind.split(" ").includes(kind);
    field.hidden = !shown;
    field.querySelector("input").disabled = !shown;
  }
  const text = $("#submit-form").elements.text;
  text.required = kind !== "paper";
  $("#text-label").textContent = kind === "paper" ? "Why this paper? (optional)" : "Proposal";
  $("[data-reference]").hidden = kind === "paper";
  $("#kind-help").textContent = $("#submit-form").querySelector("input[name=kind]:checked").closest("label").dataset.help;
}
showKindFields();
// Closing the form (the cross or Escape) goes back to the Goals page.
$("[data-close-submit]").addEventListener("click", () => $("#submit-dialog").close());
$("#submit-dialog").addEventListener("close", () => {
  if (location.hash === "#submit") location.hash = "#workflow";
});
for (const radio of $("#submit-form").elements.kind) radio.addEventListener("change", showKindFields);

$("#submit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = new FormData(form);
  // The subfields and the reference travel in the text, which is what the repository keeps.
  const extra = [];
  if (fields.getAll("folder").length) extra.push(`Physlib folder: ${fields.getAll("folder").join(", ")}`);
  if (fields.get("reference")) extra.push(`Reference: ${fields.get("reference")}`);
  const text = [String(fields.get("text") || "").trim(), extra.join("\n")].filter(Boolean).join("\n\n");
  const data = { kind: fields.get("kind"), text };
  if (fields.get("title") !== null) data.title = fields.get("title");
  if (fields.get("arxiv") !== null) data.arxiv = fields.get("arxiv");
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/submissions", data);
    form.reset();
    showKindFields();
    location.hash = "#mine";
    notice("Thank you. Your submission is waiting for a maintainer.");
  } catch (error) {
    // Shown in the form, which covers the page's own notice.
    const status = $("#submit-status");
    status.textContent = error.message;
    status.hidden = false;
  } finally {
    button.disabled = false;
  }
});

// The landing page's grid ripples under the pointer. Without it the still grid stays.
const ripple = $("[data-landing-ripple]");
if (ripple) {
  import("./landing-ripple.js").then(({ initLandingRipple }) => {
    ripple.hidden = false;
    initLandingRipple(ripple);
  }).catch((error) => {
    ripple.hidden = true;
    console.error("Could not show the landing page's ripple.", error);
  });
}

async function start() {
  try {
    state = await api("/api/state");
  } catch (error) {
    notice(error.message);
  }
  const user = state.user;
  // Links to the Core and the mirror, as this Arena's server knows them.
  for (const node of document.querySelectorAll("[data-link]")) {
    let href = node.dataset.link === "mirror" ? state.mirror_url : state.core_url;
    if (typeof href !== "string" || !/^https?:\/\//.test(href)) continue;
    // The library's files, in the Core's code browser (gitiles).
    if (node.dataset.link === "core-code") href = new URL("plugins/gitiles/PhyslibFrontier/+/refs/heads/main/", href).href;
    node.href = href;
  }
  $("#sign-in").hidden = Boolean(user) || !state.sign_in;
  const start = `/auth/github/start?return=${encodeURIComponent(location.hash || "#goals")}`;
  for (const a of document.querySelectorAll("#sign-in, #github-sign-in, [data-sign-in]")) a.href = start;
  $("#account").hidden = !user;
  $("#add-reviewer-key").hidden = !user && !state.sign_in;   // a read-only Arena has no Profile page
  $("#sign-out").hidden = !state.sign_in;
  $("#sign-out").onclick = async () => {
    try { await api("/auth/github/logout", {}); } catch (error) { notice(error.message); return; }
    location.href = "/";
  };
  $("#profile-login").textContent = user ? `@${user.login}` : "";
  for (const node of document.querySelectorAll("[data-my-login]")) node.textContent = user ? user.login : "you";
  for (const node of document.querySelectorAll("[data-signed-in]")) node.hidden = !user;
  for (const node of document.querySelectorAll("[data-maintainer]")) node.hidden = !user?.maintainer;
  window.addEventListener("hashchange", route);
  await route();
}

start();

// Sign in: say what the GitHub account is for before leaving for GitHub.
for (const opener of document.querySelectorAll("#sign-in, [data-sign-in]")) {
  opener.addEventListener("click", (event) => {
    event.preventDefault();
    if ($("#submit-dialog").open) $("#submit-dialog").close();
    $("#access-dialog").showModal();
  });
}
$("[data-close-access]").addEventListener("click", () => $("#access-dialog").close());

// Home page: "Add a reviewer key" goes to the reviewer keys on the Profile page, which needs signing in
// first; signing in then comes back there.
$("#add-reviewer-key").addEventListener("click", (event) => {
  if (state.user) return;
  event.preventDefault();
  const button = $("#github-sign-in"), usual = button.href;
  button.href = `/auth/github/start?return=${encodeURIComponent("#mine/reviewer-keys")}`;
  $("#access-dialog").addEventListener("close", () => { button.href = usual; }, { once: true });
  $("#access-dialog").showModal();
});

// About: mark the section the reader chose in the list beside the text.
for (const item of document.querySelectorAll(".about-layout .site-sidebar-link")) {
  item.addEventListener("click", () => {
    for (const other of document.querySelectorAll(".about-layout .site-sidebar-link")) other.removeAttribute("aria-current");
    item.setAttribute("aria-current", "location");
  });
}

