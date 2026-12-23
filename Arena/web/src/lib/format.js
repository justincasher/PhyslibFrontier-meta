// Dates, times and counts in words. Times are in seconds since 1970, as the backend gives them.
export const DAY = 24 * 60 * 60;

export const now = () => Date.now() / 1000;

export function date(seconds) {
  return new Date(seconds * 1000).toISOString().slice(0, 10);
}

export function clock(seconds) {
  return new Date(seconds * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function plural(n, word) {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

export function ago(seconds) {
  const minutes = Math.round((now() - seconds) / 60);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  return `${plural(Math.round(minutes / 60 / 24), "day")} ago`;
}

export function duration(since) {
  const minutes = Math.max(0, Math.round((now() - since) / 60));
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return plural(Math.round(minutes / 60 / 24), "day");
}

export function dayName(seconds) {
  const day = new Date(seconds * 1000);
  const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((start(new Date()) - start(day)) / (DAY * 1000));
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return day.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
}

// The first few of a long list of authors.
export function authorList(authors) {
  return authors.length > 4 ? `${authors.slice(0, 3).join(", ")} and others` : authors.join(", ");
}
