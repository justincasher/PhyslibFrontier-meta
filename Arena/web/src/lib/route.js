import { useEffect, useEffectEvent, useState } from "react";

// The address's #fragment names the page: "#question/<id>" is the question page, for that id.
const PAGES = {
  home: "home", workflow: "workflow", about: "about", propose: "propose", writer: "writer", reviewing: "reviewing", handbooks: "handbooks",
  technical: "technical", behaviour: "behaviour",
  question: "entry", direction: "entry", paper: "entry",
  goals: "goals", submit: "workflow", mine: "mine", maintainer: "maintainer", review: "maintainer", moderate: "moderate",
  // Addresses from before the Workflow page brought these together.
  activity: "workflow", board: "workflow", progress: "workflow", directions: "workflow", papers: "workflow",
};
// The page the header marks as current, for the pages it has no link to.
const AREAS = { entry: "workflow", mine: "workflow", moderate: "workflow", behaviour: "technical" };

function decode(text) {
  try { return decodeURIComponent(text); } catch { return text; }
}

export function parseRoute(hash) {
  const [name, ...rest] = (hash.replace(/^#/, "") || "home").split("/");
  const view = Object.hasOwn(PAGES, name) ? name : "home";
  const argument = decode(rest.join("/"));
  // A handbook's page was #reviewing/<handbook>:<page> before the handbooks had a page of their own.
  const page = view === "reviewing" && argument ? "handbooks" : PAGES[view];
  return { view, page, area: AREAS[page] || page, argument };
}

// A goal's page, and the form to propose one, belong to the list the reader came from: Goals or Workflow.
export function withOrigin(route, last = "workflow") {
  const listed = route.view !== "submit" && ["goals", "workflow"].includes(route.page);
  const origin = listed ? route.page : last;
  if (route.view === "submit") return { ...route, origin, page: origin, area: origin };
  return { ...route, origin, area: route.page === "entry" ? origin : route.area };
}

// From before questions were renamed: #goal/<id> is now #question/<id>.
function followOldLink() {
  const old = /^#goal\/(.+)$/.exec(window.location.hash);
  if (old) window.location.replace(`#question/${old[1]}`);
  return Boolean(old);
}

export function useRoute(onChange) {
  const [route, setRoute] = useState(() => withOrigin(parseRoute(window.location.hash)));
  const update = useEffectEvent(() => {
    if (followOldLink()) return;
    onChange();
    const next = withOrigin(parseRoute(window.location.hash), route.origin);
    // Another page, or another goal, starts at its top; places within a page keep the scroll.
    if (next.page !== route.page || (["entry", "handbooks"].includes(next.page) && next.argument !== route.argument)) window.scrollTo(0, 0);
    setRoute(next);
  });
  useEffect(() => {
    followOldLink();
    const onHash = () => update();
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return route;
}
