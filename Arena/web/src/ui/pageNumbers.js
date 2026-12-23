// The page numbers to offer: the first, the last and those around the current one, with null for a
// gap. Always as many entries, once there are more pages than fit, so the buttons stay in place.
export function pageNumbers(page, count) {
  const upTo = (from, to) => Array.from({ length: to - from + 1 }, (_, index) => from + index);
  if (count <= 7) return upTo(1, count);
  if (page <= 4) return [...upTo(1, 5), null, count];
  if (page >= count - 3) return [1, null, ...upTo(count - 4, count)];
  return [1, null, page - 1, page, page + 1, null, count];
}
