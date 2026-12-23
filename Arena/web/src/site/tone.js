import { useEffect, useState } from "react";

// "dark" or "light": the tone of whatever part of the page is behind `element`, from the nearest
// [data-tone] around it. (physlib.io's site/tone.js, Apache-2.0.)
function toneBehind(element) {
  const box = element.getBoundingClientRect();
  const under = document.elementsFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  const behind = under.find((other) => !element.contains(other));
  return behind?.closest("[data-tone]")?.dataset.tone || "light";
}

// The tone behind the element, kept up to date as the page scrolls, changes size or changes.
export function useTone(ref, page) {
  const [tone, setTone] = useState("light");
  useEffect(() => {
    let frame = 0;
    const update = () => {
      frame = 0;
      setTone(toneBehind(ref.current));
    };
    const schedule = () => { frame ||= requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    const size = new ResizeObserver(schedule);
    size.observe(document.body);
    return () => {
      window.removeEventListener("scroll", schedule);
      size.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [ref, page]);
  return tone;
}
