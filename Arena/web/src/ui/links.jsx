import { goTo } from "../lib/anchors.js";

// A link that leaves the Arena, in a tab of its own.
export function ExternalLink({ href, children, ...rest }) {
  return <a href={href} target="_blank" rel="noopener" {...rest}>{children}</a>;
}

// A link to a place on one of the Arena's pages: the page's address, and an element's id on it.
export function PlaceLink({ href, place, children, ...rest }) {
  return <a href={href} onClick={() => goTo(place)} {...rest}>{children}</a>;
}
