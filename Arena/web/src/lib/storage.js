// Choices remembered in this browser. Everything still works, unremembered, where storage is off.
export function recall(key, fallback = null) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}

export function remember(key, value) {
  try { localStorage.setItem(key, value); } catch { /* not remembered */ }
}
