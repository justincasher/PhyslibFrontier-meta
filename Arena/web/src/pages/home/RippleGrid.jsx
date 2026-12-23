import { useEffect, useRef } from "react";
import { startRipple } from "./ripple.js";

// The grid beside the landing page's title, which ripples under the pointer. It fills the
// element it is in, and stays still for touch and reduced motion.
export default function RippleGrid() {
  const canvas = useRef(null);
  useEffect(() => startRipple(canvas.current), []);
  return <canvas className="landing-ripple" ref={canvas} aria-hidden="true" />;
}
