// Lean 4 source as coloured pieces: comments, strings, keywords, tactics, `sorry`, attributes,
// the names being declared, types and operators.
const words = (text) => new Set(text.split(/\s+/));
const KEYWORDS = words(`theorem lemma def abbrev instance structure class inductive where extends namespace
  section end open variable universe import noncomputable private protected partial unsafe example axiom opaque
  set_option attribute deriving mutual macro syntax macro_rules notation infix infixl infixr prefix postfix local
  scoped export fun λ let have show from by at with match if then else do return for in calc suffices obtain
  using termination_by decreasing_by Type Prop Sort`);
const DECLARES = words("theorem lemma def abbrev instance structure class inductive axiom opaque");
const TACTICS = words(`intro intros exact exacts apply refine rw rwa erw nth_rw nth_rewrite simp simp_all simpa
  dsimp simp_rw ring ring_nf field_simp linarith nlinarith norm_num omega constructor cases rcases rintro induction
  use aesop decide rfl trivial unfold specialize ext funext congr gcongr positivity conv change subst
  contradiction exfalso by_contra push_neg left right haveI letI infer_instance assumption tauto continuity
  measurability fun_prop filter_upwards split_ifs by_cases interval_cases fin_cases bound`);

const IDENT = /[\p{L}_][\p{L}\p{N}_'!?₀-₉ₐ-ₜᵢ-ᵪ]*(?:\.[\p{L}_][\p{L}\p{N}_'!?₀-₉ₐ-ₜᵢ-ᵪ]*)*/uy;
const NUMBER = /\d+(?:\.\d+)?/y;
const OPERATOR = /[:=<>|&+\-*/^∘×→←↔↦∀∃¬∧∨≤≥≠∈∉⊆⊂⊇⊃∩∪∑∏∫⟨⟩⟪⟫‖•·√∞⁻¹≃≅⊗⊕†∂∇]+/uy;
// A type: a capitalised name (one capital letter alone is usually a variable), or ℝ, ℂ, ℕ, ℤ, ℚ.
const TYPE = /^(\p{Lu}[\p{L}\p{N}_']|[ℝℂℕℤℚ])/u;

function matchAt(pattern, text, at) {
  pattern.lastIndex = at;
  return pattern.exec(text)?.[0];
}

// Where the block comment that starts at `at` ends. They nest.
function blockCommentEnd(text, at) {
  let depth = 0;
  let i = at;
  while (i < text.length) {
    if (text.startsWith("/-", i)) { depth += 1; i += 2; }
    else if (text.startsWith("-/", i)) { depth -= 1; i += 2; if (!depth) break; }
    else i += 1;
  }
  return i;
}

function stringEnd(text, at) {
  let i = at + 1;
  while (i < text.length && text[i] !== '"' && text[i] !== "\n") i += text[i] === "\\" ? 2 : 1;
  return i + 1;
}

// A comment, string or attribute at `at`: a piece that runs to its own end, whatever is in it.
function enclosed(text, at) {
  const upTo = (end, kind) => ({ text: text.slice(at, end), kind });
  const find = (mark, after) => {
    const end = text.indexOf(mark, at);
    return end < 0 ? text.length : end + after;
  };
  if (text.startsWith("/-", at)) {
    // /-- and /-! are documentation.
    return upTo(blockCommentEnd(text, at), /[-!]/.test(text[at + 2] || "") ? "doc" : "comment");
  }
  if (text.startsWith("--", at)) return upTo(find("\n", 0), "comment");
  if (text[at] === '"') return upTo(stringEnd(text, at), "string");
  if (text.startsWith("@[", at)) return upTo(find("]", 1), "attribute");
  return null;
}

function wordKind(word, declaring) {
  if (word === "sorry" || word === "admit") return "sorry";
  if (KEYWORDS.has(word)) return "keyword";
  if (declaring) return "declaration";
  if (TACTICS.has(word)) return "tactic";
  return TYPE.test(word.split(".").pop()) ? "type" : null;
}

// The source as pieces { text, kind }, where plain text has no kind.
export function highlightLean(text) {
  const out = [];
  const push = (piece) => {
    const last = out[out.length - 1];
    if (!piece.kind && last && !last.kind) last.text += piece.text;
    else out.push(piece);
    return piece.text.length;
  };
  let declaring = false;
  let i = 0;
  while (i < text.length) {
    const whole = enclosed(text, i);
    const word = whole ? null : matchAt(IDENT, text, i);
    if (whole) {
      i += push(whole);
    } else if (word) {
      i += push({ text: word, kind: wordKind(word, declaring) });
      declaring = DECLARES.has(word);
    } else {
      const number = /[\p{L}\p{N}_]/u.test(text[i - 1] || "") ? null : matchAt(NUMBER, text, i);
      const operator = number ? null : matchAt(OPERATOR, text, i);
      if (!number && !operator && !/\s/.test(text[i])) declaring = false;
      i += push({ text: number || operator || text[i], kind: number ? "number" : operator ? "operator" : null });
    }
  }
  return out;
}
