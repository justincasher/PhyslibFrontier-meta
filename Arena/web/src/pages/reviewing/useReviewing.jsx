import { api } from "../../lib/api.js";
import { useLoad } from "../../lib/useLoad.js";
import { metaFolder } from "../../site/links.js";
import { ExternalLink } from "../../ui/links.jsx";

// The reviewers' handbooks, checks and instructions: null while they load, or when they can't be
// shown, which `missing` then says.
export function useReviewing() {
  const { data } = useLoad("reviewing", () => api("/api/reviewing"));
  const missing = data && !data.available && (
    <p className="notice">The reviewers' handbooks can't be shown here right now. They are in <ExternalLink href={metaFolder("Reviewer")}>the PhyslibFrontier-meta repository</ExternalLink>.</p>
  );
  return { reviewing: data?.available ? data : null, missing };
}
