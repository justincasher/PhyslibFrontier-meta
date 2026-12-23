import { useEffect, useState } from "react";
import { api } from "../../lib/api.js";
import { goTo } from "../../lib/anchors.js";
import { useArena } from "../../lib/arena.jsx";
import { date } from "../../lib/format.js";
import { kindName } from "../../lib/goals.js";
import { useLoad } from "../../lib/useLoad.js";
import Item, { EmptyItem } from "../../ui/Item.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import DeleteAccount from "./DeleteAccount.jsx";
import ReviewerKeys from "./ReviewerKeys.jsx";
import TrustedReviewer from "./TrustedReviewer.jsx";

async function loadMine() {
  const [votes, questions, directions, papers, mine] = await Promise.all(
    ["votes", "questions", "directions", "papers", "submissions/mine"].map((name) => api(`/api/${name}`)));
  const titles = new Map([
    ...questions.questions.map(({ id, title }) => [`question/${id}`, title]),
    ...directions.directions.map(({ id, title }) => [`direction/${id}`, title]),
    ...papers.papers.map(({ id, title }) => [`paper/${id}`, title]),
  ]);
  const upvoted = Object.entries(votes.mine).filter(([item, value]) => value > 0 && titles.has(item))
    .map(([item]) => ({ item, title: titles.get(item) }));
  return { upvoted, submissions: mine.submissions };
}

function statusText({ status, decided_by: by }) {
  if (status === "pending") return "Waiting for a maintainer";
  return `${status === "rejected" ? "Rejected" : "Approved"} by @${by}`;
}

function Submission({ submission }) {
  const meta = `${kindName(submission)} · ${date(submission.created_at)} · ${statusText(submission)}`;
  return (
    <Item title={submission.title} meta={meta} text={submission.text}>
      {submission.note && <p className="muted">Maintainer's note: {submission.note}</p>}
      {submission.change_url && <ExternalLink href={submission.change_url}>Its change on the Core server ↗</ExternalLink>}
    </Item>
  );
}

function Mine() {
  const { data } = useLoad("mine", loadMine);
  return (
    <>
      <h2 className="section-title">My goals</h2>
      <ul className="item-list">
        {data?.submissions.map((submission) => <Submission key={submission.id} submission={submission} />)}
        {data?.submissions.length === 0 && <EmptyItem>You haven't submitted anything yet.</EmptyItem>}
      </ul>
      <h2 className="section-title">My upvotes</h2>
      <ul className="item-list">
        {data?.upvoted.map(({ item, title }) => <li key={item}><a href={`#${item}`}>{title}</a></li>)}
        {data?.upvoted.length === 0 && <EmptyItem>You haven't upvoted anything yet.</EmptyItem>}
      </ul>
    </>
  );
}

function SignedOut({ back }) {
  const { state, askToSignIn } = useArena();
  if (!state.sign_in) return <p className="muted">This Arena is read-only, so there is nothing to sign in to.</p>;
  return <p><button type="button" className="text-button" onClick={() => askToSignIn(back)}>Sign in with GitHub</button> to see your goals, votes and reviewer keys.</p>;
}

export default function ProfilePage({ route }) {
  const { state: { user, sign_in: canSignOut }, setNotice } = useArena();
  const [deleting, setDeleting] = useState(false);
  // #mine/reviewer-keys (the home page's "Add a reviewer key"): straight to the reviewer keys.
  useEffect(() => { if (route.argument === "reviewer-keys") goTo("reviewer-keys-title"); }, [route]);
  const signOut = async () => {
    try {
      await api("/auth/github/logout", {});
      window.location.href = "/";
    } catch (error) {
      setNotice(error.message);
    }
  };
  const secondary = "button button--secondary";
  return (
    <section data-view="mine" aria-labelledby="mine-title">
      <div className="arena-intro">
        <div>
          <h1 id="mine-title" className="page-title-editorial">Profile</h1>
          {user ? <p>Signed in with GitHub as <span id="profile-login">@{user.login}</span>.</p> : <SignedOut back={`#mine${route.argument && `/${route.argument}`}`} />}
        </div>
        {user && (
          <div className="profile-actions">
            {canSignOut && <button className={secondary} type="button" onClick={signOut}>Sign out</button>}
            <button className={secondary} type="button" aria-expanded={deleting} aria-controls="delete-account" onClick={() => setDeleting(!deleting)}>Delete account</button>
          </div>
        )}
      </div>
      {user && deleting && <DeleteAccount onCancel={() => setDeleting(false)} />}
      {user && <TrustedReviewer login={user.login} />}
      {user && <ReviewerKeys />}
      {user && <Mine />}
    </section>
  );
}
