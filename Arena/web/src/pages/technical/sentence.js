// Splits a text of Markdown after its first sentence, leaving `code` whole. A bold label that
// starts the text ("**Before the build.** …") stays with the sentence after it.
export function firstSentence(text) {
  const label = /^\*\*[^*]+\*\*\s+/.exec(text)?.[0] || "";
  const rest = text.slice(label.length);
  const found = /^(?:`[^`]*`|[^`])*?[.:](?=\s+[A-Z`*[])/.exec(rest);
  if (!found) return [text, ""];
  const end = label.length + found[0].length;
  return [text.slice(0, end).replace(/:$/, "."), text.slice(end).trim()];
}
