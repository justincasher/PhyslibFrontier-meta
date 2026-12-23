// The Arena's symbols: one per stage and kind of event, so nothing is told by colour alone.
const PATHS = {
  inbox: ["M4 13h4.5l1.5 2.5h4l1.5-2.5H20", "M6.5 5h11L20 13v6H4v-6z"],
  pencil: ["M4.5 19.5 5.5 15 15.5 5l3.5 3.5-10 10z", "m13.5 7 3.5 3.5"],
  flag: ["M6 21V4", "M6 4.5h11.5l-2.5 4 2.5 4H6"],
  clock: ["M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17", "M12 7.5V12l3 2"],
  search: ["M10.5 4.5a6 6 0 1 0 0 12a6 6 0 1 0 0-12", "m15 15 5 5"],
  return: ["M9 14 4.5 9.5 9 5", "M4.5 9.5H14a5.5 5.5 0 0 1 0 11h-3"],
  check: ["m5 12.5 4.5 4.5L19 7.5"],
  merge: ["M7 3.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4", "M7 16.5a2 2 0 1 0 0 4a2 2 0 1 0 0-4", "M17 10a2 2 0 1 0 0 4a2 2 0 1 0 0-4",
          "M7 7.5v9", "M7 7.5c0 3.5 3 4.5 8 4.5"],
  x: ["M6.5 6.5l11 11M17.5 6.5l-11 11"],
  upload: ["M12 15.5V4.5", "m7.5 9 4.5-4.5L16.5 9", "M5 19.5h14"],
  hourglass: ["M7 3.5h10M7 20.5h10", "M8 3.5c0 4.5 8 5 8 8.5s-8 4-8 8.5M16 3.5c0 4.5-8 5-8 8.5s8 4 8 8.5"],
  plus: ["M12 5v14M5 12h14"],
  dot: ["M12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7"],
  pause: ["M9 6.5v11M15 6.5v11"],
};

// With a label the symbol is announced; without, it is decoration beside words that say the same.
export default function Icon({ name, label }) {
  const spoken = label ? { role: "img", "aria-label": label } : { "aria-hidden": true };
  return (
    <svg className={`icon icon-${name}`} viewBox="0 0 24 24" {...spoken}>
      {PATHS[name].map((d) => <path key={d} d={d} />)}
    </svg>
  );
}

// The line drawings of the header and its menus.
const LINES = {
  out: ["M7 17 17 7M8 7h9v9", 2],
  menu: ["M4 7h16M4 12h16M4 17h16", 1.8],
  close: ["M6 6l12 12M18 6 6 18", 1.8],
  forward: ["m9 6 6 6-6 6", 1.8],
  back: ["m15 6-6 6 6 6", 1.8],
};

export function LineIcon({ name, size, className }) {
  const [d, width] = LINES[name];
  return (
    <svg className={className} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
