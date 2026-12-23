import { useLayoutEffect, useRef } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";
import { splitMath } from "../lib/math.js";

// KaTeX draws into an element of its own, and is not trusted to add links or run commands.
function Tex({ tex, display }) {
  const box = useRef(null);
  useLayoutEffect(() => {
    katex.render(tex, box.current, { displayMode: display, throwOnError: false, trust: false });
  }, [tex, display]);
  return <span ref={box} />;
}

// Text with its LaTeX maths typeset.
export default function MathText({ children }) {
  return splitMath(children || "").map((piece, index) => (
    piece.tex === undefined ? piece.text : <Tex key={index} {...piece} />
  ));
}
