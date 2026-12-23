// A trusted reviewer's public key: 32 bytes in base64.
export const PUBLIC_KEY = /^[A-Za-z0-9+/]{43}=$/;

// The issue that asks for a computer's public key to be listed, as the query of GitHub's new-issue page.
// `more` says that other keys of this person are listed already.
export function keyRequest(login, key, more) {
  const body = `Please add my reviewer's public key to \`Reviewer/reviewer.toml\`, under \`reviewers\` in \`[desk]\`, so the reviewer servers accept the reviews I sign${
    more ? " from this computer too (a line of its own; keep my other ones)" : ""}:

\`\`\`toml
  { login = "${login}", public_key = "${key}" },
\`\`\`

(It's only the public half: the private key never leaves my computer.)`;
  return new URLSearchParams({ title: `Trusted reviewer key for @${login}`, body }).toString();
}
