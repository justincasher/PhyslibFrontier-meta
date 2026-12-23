import { useState } from "react";
import { api } from "../../lib/api.js";
import { useArena } from "../../lib/arena.jsx";
import { date, plural } from "../../lib/format.js";
import { useLoad } from "../../lib/useLoad.js";
import { ExternalLink } from "../../ui/links.jsx";
import MathText from "../../ui/MathText.jsx";
import Panel from "./Panel.jsx";

function Comment({ comment, onRemove }) {
  const { state: { user } } = useArena();
  const mayRemove = user && (user.login === comment.author || user.maintainer);
  return (
    <li className="direction-row">
      <div className="direction-comment">
        <div className="comment-byline">
          <ExternalLink className="arena-profile site-tag" href={`https://github.com/${encodeURIComponent(comment.author)}`}>{comment.author}</ExternalLink>
          <span className="comment-time-reaction"><time>{date(comment.created_at)}</time></span>
        </div>
        <p className="direction-text"><MathText>{comment.text}</MathText></p>
      </div>
      {mayRemove && (
        <button type="button" className="text-button direction-delete" aria-label="Remove comment" title="Remove comment" onClick={onRemove}>✕</button>
      )}
    </li>
  );
}

function Compose({ onPost }) {
  const { state: { user }, askToSignIn } = useArena();
  const [text, setText] = useState("");
  const submit = async (event) => {
    event.preventDefault();
    if (await onPost(text)) setText("");
  };
  return (
    <form className="direction-compose" onSubmit={submit}>
      <textarea rows={3} maxLength={2000} required placeholder="Add a comment…" aria-label="Add a comment" disabled={!user}
        value={text} onChange={(event) => setText(event.target.value)} />
      {user ? <button className="button button--blue-dark" type="submit">Comment</button>
        : <p className="sign-in-note"><button type="button" className="text-button" onClick={() => askToSignIn()}>Sign in with GitHub</button> to comment.</p>}
    </form>
  );
}

// What people say about a goal. Comments are kept on the Arena only: writers never read them.
// `onChanged` hears when a comment is added or removed.
export default function Discussion({ item, onChanged }) {
  const { setNotice } = useArena();
  const { data, reload } = useLoad(`comments/${item}`, () => api(`/api/comments?item=${encodeURIComponent(item)}`));
  const comments = data?.comments || [];
  const change = async (path, body) => {
    try {
      await api(path, body);
      await reload();
      onChanged?.();
      return true;
    } catch (error) {
      setNotice(error.message);
      return false;
    }
  };
  const title = <>Discussion <span className="muted small">{comments.length > 0 && plural(comments.length, "comment")}</span></>;
  return (
    <Panel title={title} titleId="goal-discussion-title" className="goal-discussion">
      <div className="goal-panel-body">
        <ul className="direction-list">
          {comments.map((comment) => (
            <Comment key={comment.id} comment={comment} onRemove={() => change("/api/comments/delete", { id: comment.id })} />
          ))}
        </ul>
        <Compose onPost={(text) => change("/api/comments", { item, text })} />
      </div>
    </Panel>
  );
}
