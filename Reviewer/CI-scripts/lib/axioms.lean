import Lean
/-!

# The axioms of the changed library files, and the questions' evidence, checked again by the kernel

Run by `../80-question-evidence`, after the build and after it compiled the questions' files, with the
project's Lean environment: `lake env lean --run axioms.lean [questions.txt]`.

It reads the whole library as the build compiled it, and lists the axioms every declaration in
the files the change adds or modifies depends on. Anything but Lean's three standard axioms
(`propext`, `Classical.choice`, `Quot.sound`) is reported: that catches `sorryAx`, a declared
`axiom`, and `Lean.ofReduceBool` from `native_decide`.

The build ran the change's own code, which could have written to the build's output. So the
library's compiled files aren't trusted as they are: every declaration of `PhyslibFrontier` is
first checked again by Lean's kernel (`Kernel.Environment.replay`, as lean4checker does), on top of the
packages (Mathlib, Physlib and the rest), which CI mounts read-only from the downloaded
dependencies, where no build can write. A compiled file that doesn't match a valid proof fails the
check rather than fooling it, and the axioms are then read from declarations the kernel accepted.

Then each question in `questions.txt` (see `questions`): its compiled `Challenge.olean` and
`Solution.olean` are each added on top of that kernel-checked library through the kernel too, and
compared as a comparator pair (see `checkQuestion`). Reading the change's own compiled files is safe
for the same reason.

Prints one `AXIOM <file> <declaration> depends on <axiom>` line for each problem in the library, or
`KERNEL <message>` if the kernel rejects the library (and stops); otherwise `AXIOMS-OK <declarations
the kernel checked> <declarations in changed files>`. Then, for each question, tab-separated
`COMPARE <question> <Challenge|Solution> <declaration or -> <reason>` lines, or `COMPARATOR-OK
<question>`. Exits with 1 if there is any problem, and with 0 otherwise.
-/
open Lean

/-- The files the change adds or modifies. -/
def changedFiles : IO (Std.HashSet String) := do
  let path := (← IO.getEnv "CI_CHANGED_FILES").getD "/ci-input/changed-files.txt"
  let lines ← IO.FS.lines path
  return Std.HashSet.ofArray (lines.filter (!·.trimAscii.isEmpty))

/-- The file path (as a string e.g. `PhyslibFrontier/Foo/Bar.lean`) of the module `mod`. -/
def moduleToFilePathString (mod : Name) : String :=
  ((System.mkFilePath (mod.toString.splitToList (· == '.'))).addExtension "lean").toString

def root : Name := `PhyslibFrontier

def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- The axioms found so far: `shared` for the library and the packages, the same in every environment
here, and `own` for the declarations of the one module (`mine`) whose environment is being read. -/
structure AxiomState where
  shared : NameMap (Array Name) := {}
  own : NameMap (Array Name) := {}

def AxiomState.find? (s : AxiomState) (mine : NameSet) (c : Name) : Option (Array Name) :=
  if mine.contains c then s.own.find? c else s.shared.find? c

def AxiomState.insert (s : AxiomState) (mine : NameSet) (c : Name) (axioms : Array Name) : AxiomState :=
  if mine.contains c then { s with own := s.own.insert c axioms } else { s with shared := s.shared.insert c axioms }

/-- The axioms the constant `c` depends on, in the environment read: what `Lean.collectAxioms` finds (every
constant in a declaration's type and, for a definition, lemma or opaque, its value), but remembered from one
declaration to the next, since one call of `collectAxioms` can walk much of Mathlib. An inductive type, its
constructors and the types defined with it refer to each other, so they are one unit with one answer; any
other constant refers only to constants added before it, so what is remembered is exact. -/
partial def axiomsOfConst (c : Name) : ReaderT (Kernel.Environment × NameSet) (StateM AxiomState) (Array Name) := do
  let (env, mine) ← read
  if let some axioms := (← get).find? mine c then return axioms
  let block : Array Name := match env.find? c with
    | some (.inductInfo v) => v.all.toArray
    | some (.ctorInfo v) => match env.find? v.induct with
      | some (.inductInfo i) => i.all.toArray
      | _ => #[c]
    | _ => #[c]
  let members := block.foldl (init := block) fun names n => match env.find? n with
    | some (.inductInfo v) => names ++ v.ctors.toArray
    | _ => names
  for n in members do modify (·.insert mine n #[])   -- while it is being worked out
  let mut found : NameSet := {}
  for n in members do
    let info? := env.find? n
    if info? matches some (.axiomInfo _) then found := found.insert n
    let exprs : Array Expr := match info? with
      | some (.defnInfo v) => #[v.type, v.value]
      | some (.thmInfo v) => #[v.type, v.value]
      | some (.opaqueInfo v) => #[v.type, v.value]
      | some info => #[info.type]
      | none => #[]
    for e in exprs do
      for used in e.getUsedConstants do
        for axiom_ in ← axiomsOfConst used do
          found := found.insert axiom_
  let result := found.toArray.qsort Name.lt
  for n in members do modify (·.insert mine n result)
  return result

/-- The axioms each of `names` depends on, in `env`, where `mine` are the declarations not in the
library or the packages. `cache` keeps what was found for the library and the packages. -/
def axiomsOf (cache : IO.Ref (NameMap (Array Name))) (env : Kernel.Environment) (mine : NameSet)
    (names : Array Name) : IO (Array (Array Name)) := do
  let (result, state) := ((names.mapM axiomsOfConst).run (env, mine)).run { shared := ← cache.get }
  cache.set state.shared
  return result

/-- The axioms the declarations in `toCheck` depend on, in the kernel-checked library: the problems. -/
def problems (cache : IO.Ref (NameMap (Array Name))) (checked : Kernel.Environment)
    (toCheck : Array (Name × String)) : IO (Array String) := do
  let mut found : Array String := #[]
  for (decl, file) in toCheck, used in ← axiomsOf cache checked {} (toCheck.map (·.1)) do
    for axiom_ in used do
      unless allowed.contains axiom_ do
        found := found.push s!"AXIOM {file} {decl} depends on {axiom_}"
  return found

/-- A compiled module's data with all its declarations: for a file using the module system, its
`.olean.private` part, read on top of the `.olean` and `.olean.server` parts, as Lean itself reads them. -/
def readAll (name : Name) : IO ModuleData := do
  let file ← findOLean name
  let priv := OLeanLevel.private.adjustFileName file
  let parts ← if ← priv.pathExists then
      readModuleDataParts #[file, OLeanLevel.server.adjustFileName file, priv]
    else readModuleDataParts #[file]
  match parts.back? with
  | some (data, _) => return data
  | none => throw <| IO.userError s!"no compiled data for {name}"


/-! ## Questions' evidence: `Challenge.lean` and `Solution.lean`, a comparator pair -/

/-- The same expression, without metadata, which doesn't change what it means. -/
partial def stripMData (e : Expr) : Expr :=
  e.replace fun
    | .mdata _ body => some (stripMData body)
    | _ => none

/-- The same up to metadata and the names and annotations of binders (`==` on expressions ignores those). -/
def same (a b : Expr) : Bool :=
  stripMData a == stripMData b

def kindOf : ConstantInfo → String
  | .axiomInfo _ => "an axiom"
  | .defnInfo _ => "a definition"
  | .thmInfo _ => "a lemma"
  | .opaqueInfo _ => "an opaque definition"
  | .quotInfo _ => "a quotient"
  | .inductInfo _ => "an inductive type"
  | .ctorInfo _ => "a constructor"
  | .recInfo _ => "a recursor"

/-- How `s`, a declaration of `Solution.lean`, differs from the one of the same name in `Challenge.lean`, `c`. -/
def difference (c s : ConstantInfo) : Option String :=
  if kindOf c != kindOf s then
    some s!"is {kindOf s} in Solution.lean but {kindOf c} in Challenge.lean"
  else if c.levelParams != s.levelParams then
    some s!"has the universe parameters {s.levelParams} in Solution.lean but {c.levelParams} in Challenge.lean"
  else if !same c.type s.type then
    some "has a different type in Solution.lean from the one in Challenge.lean"
  else match c, s with
    | .defnInfo c, .defnInfo s =>
      if !same c.value s.value then some "has a different value in Solution.lean from the one in Challenge.lean"
      else if c.safety != s.safety then some "is unsafe or partial in one file and not the other"
      else none
    | .opaqueInfo c, .opaqueInfo s =>
      if !same c.value s.value || c.isUnsafe != s.isUnsafe then
        some "has a different value in Solution.lean from the one in Challenge.lean"
      else none
    | .inductInfo c, .inductInfo s =>
      if c.numParams != s.numParams || c.numIndices != s.numIndices || c.all != s.all || c.ctors != s.ctors
          || c.isRec != s.isRec || c.isUnsafe != s.isUnsafe || c.isReflexive != s.isReflexive
          || c.numNested != s.numNested then
        some "is a different inductive type in Solution.lean from the one in Challenge.lean"
      else none
    | .ctorInfo c, .ctorInfo s =>
      if c.induct != s.induct || c.cidx != s.cidx || c.numParams != s.numParams || c.numFields != s.numFields
          || c.isUnsafe != s.isUnsafe then
        some "is a different constructor in Solution.lean from the one in Challenge.lean"
      else none
    | _, _ => none

/-- The declarations of `Challenge.lean` (those in `mine`) a statement rests on, starting from the constants
`start` it uses: a definition's type and value, a lemma's type only (its proof doesn't change what the
statement means), an inductive type with its constructors, and a constructor's inductive type. A recursor
is generated by the kernel from its inductive type, so the inductive type stands for it. -/
def statementClosure (env : Kernel.Environment) (mine : NameSet) (start : Array Name) : Array Name := Id.run do
  let mut seen : NameSet := {}
  let mut found : Array Name := #[]
  let mut todo := start
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name || !mine.contains name then continue
    seen := seen.insert name
    let some info := env.find? name | continue
    let uses : Array Name := match info with
      | .defnInfo v => v.type.getUsedConstants ++ v.value.getUsedConstants
      | .opaqueInfo v => v.type.getUsedConstants ++ v.value.getUsedConstants
      | .thmInfo v => v.type.getUsedConstants
      | .axiomInfo v => v.type.getUsedConstants
      | .inductInfo v => v.type.getUsedConstants ++ v.all.toArray ++ v.ctors.toArray
      | .ctorInfo v => v.type.getUsedConstants.push v.induct
      | .recInfo v => v.all.toArray
      | .quotInfo _ => #[]
    unless info matches .recInfo _ do found := found.push name
    todo := todo ++ uses
  return found

/-- A question's compiled `Challenge.olean` or `Solution.olean`, added on top of the library through the
kernel, so a compiled file that doesn't match valid declarations fails rather than fooling the check. -/
def loadEvidence (library : Kernel.Environment) (file : System.FilePath) :
    IO (Except String (ModuleData × Kernel.Environment)) := do
  let (data, _) ← readModuleData file
  let imports := data.imports.map (·.module)
  if data.isModule || !imports.contains root || imports.any (fun m => m != root && m != `Init) then
    return .error s!"must import only `{root}`, with the one line `import {root}` (it imports {imports.toList})"
  let constants := data.constants.foldl (fun map c => map.insert c.name c) ({} : Std.HashMap Name ConstantInfo)
  match ← (library.replay constants).toBaseIO with
  | .error e => return .error s!"is rejected by Lean's kernel: {e}"
  | .ok env => return .ok (data, env)

/-- Why the axiom `used`, which the declaration `decl` depends on, isn't allowed. -/
def axiomProblem (file : String) (decl used : Name) : String :=
  if decl == used then "is an axiom; only propext, Classical.choice and Quot.sound are allowed"
  else if used == ``sorryAx then
    if file == "Challenge" then "depends on `sorry`: in Challenge.lean only the proofs of its lemmas may use `sorry`"
    else "depends on `sorry`"
  else s!"depends on the axiom `{used}`; only propext, Classical.choice and Quot.sound are allowed"

/-- The problems with one question's evidence, as `COMPARE` lines, or a `COMPARATOR-OK` line.

`Challenge.lean` states the question as lemmas proved by `sorry`, its targets. `Solution.lean` proves each
target under the same name with the same statement (equal as elaborated expressions, not as text), and
repeats exactly every declaration of `Challenge.lean` those statements rest on, so the statements mean the
same in both files. Only the targets' proofs in `Challenge.lean` may use `sorry`, and nothing in
`Solution.lean` may depend on an axiom beyond the three standard ones.

The old format, until every question uses the new one: a `Challenge.lean` with no such lemma but a
`def challenge : Prop`, and a `Solution.lean` that repeats it exactly and proves `lemma solution : challenge`. -/
def checkQuestion (cache : IO.Ref (NameMap (Array Name))) (library : Kernel.Environment) (question : String)
    (challenge : System.FilePath)
    (solution? : Option System.FilePath) : IO (Array String) := do
  let line (file : String) (decl : Name) (reason : String) :=
    s!"COMPARE\t{question}\t{file}\t{if decl.isAnonymous then "-" else decl.toString}\t{reason}"
  let (cdata, cenv) ← match ← loadEvidence library challenge with
    | .error e => return #[line "Challenge" .anonymous e]
    | .ok loaded => pure loaded
  let mut found : Array String := #[]
  for name in cdata.constNames do
    if let some user := privateToUserName? name then
      found := found.push (line "Challenge" user
        "is private: a private name depends on the file, so Solution.lean couldn't repeat it; remove `private`")
  -- The declarations a person wrote (not the ones Lean generates with internal names). The targets are its
  -- lemmas proved with `sorry`; nothing else may use `sorry`.
  let mine : NameSet := cdata.constNames.foldl NameSet.insert {}
  let visible := cdata.constNames.filter (!·.isInternalDetail)
  let mut targets : Array Name := #[]
  let mut checked : NameSet := {}
  for name in visible, used in ← axiomsOf cache cenv mine visible do
    checked := checked.insert name
    let target := (cenv.find? name matches some (.thmInfo _)) && used.contains ``sorryAx
    if target then targets := targets.push name
    for axiom_ in used do
      unless allowed.contains axiom_ || (target && axiom_ == ``sorryAx) do
        found := found.push (line "Challenge" name (axiomProblem "Challenge" name axiom_))
  -- What each statement rests on, with the first target whose statement needs it.
  let mut needs : Array (Name × Name) := #[]
  let mut needed : NameSet := {}
  if targets.isEmpty then
    match cenv.find? `challenge with
    | some (.defnInfo v) =>
      if !v.levelParams.isEmpty || !same v.type (.sort 0) then
        return found.push (line "Challenge" `challenge "must be `def challenge : Prop`, or the file must state lemmas proved by `sorry`")
      for decl in statementClosure cenv mine #[`challenge] do
        needs := needs.push (decl, `solution); needed := needed.insert decl
    | _ => return found.push (line "Challenge" .anonymous
        "states nothing to prove: it must state the question as one or more lemmas proved by `sorry`")
  for target in targets do
    let some info := cenv.find? target | continue
    if info.type.getUsedConstants.contains ``sorryAx then
      found := found.push (line "Challenge" target "uses `sorry` in its statement")
    for decl in statementClosure cenv mine info.type.getUsedConstants do
      unless needed.contains decl do
        needs := needs.push (decl, target); needed := needed.insert decl
  -- Generated declarations a statement rests on (a `match` in it, say) mustn't use `sorry` either.
  let internal := needs.filterMap fun (decl, _) =>
    if checked.contains decl || targets.contains decl then none else some decl
  for decl in internal, used in ← axiomsOf cache cenv mine internal do
    for axiom_ in used do
      unless allowed.contains axiom_ do
        found := found.push (line "Challenge" decl (axiomProblem "Challenge" decl axiom_))
  let some solution := solution? | return if found.isEmpty then #[s!"COMPARATOR-OK\t{question}"] else found
  unless found.isEmpty do return found
  let (sdata, senv) ← match ← loadEvidence library solution with
    | .error e => return #[line "Solution" .anonymous e]
    | .ok loaded => pure loaded
  let mut repeated : Array (Name × String) := #[]
  for (decl, target) in needs do
    let some c := cenv.find? decl | continue
    let why := s!"the statement of `{target}` uses it, so it must be exactly as in Challenge.lean"
    match senv.find? decl with
    | none => repeated := repeated.push (decl, s!"is missing: {why}")
    | some s => if let some what := difference c s then repeated := repeated.push (decl, s!"{what}: {why}")
  -- What Lean generates (`triple._proof_1`, say) differs whenever what it came from does: name only that.
  let named := repeated.filter (!·.1.isInternalDetail)
  for (decl, what) in if named.isEmpty then repeated else named do
    found := found.push (line "Solution" decl what)
  let goals : Array (Name × Expr × List Name) :=
    if targets.isEmpty then #[(`solution, .const `challenge [], [])]
    else targets.filterMap fun t => (cenv.find? t).map fun c => (t, c.type, c.levelParams)
  for (target, type, levels) in goals do
    let what := if targets.isEmpty then "`lemma solution : challenge`" else "the same statement as in Challenge.lean"
    match senv.find? target with
    | some (.thmInfo s) =>
      if s.levelParams != levels then
        found := found.push (line "Solution" target s!"has the universe parameters {s.levelParams}, not {levels} as in Challenge.lean")
      else if !same s.type type then
        found := found.push (line "Solution" target s!"doesn't prove {what}: its statement is different")
    | some s => found := found.push (line "Solution" target s!"is {kindOf s}; it must be a lemma proving {what}")
    | none => found := found.push (line "Solution" target s!"isn't proved: Solution.lean must prove it under this name, with {what}")
  let shown := sdata.constNames.filter (!·.isInternalDetail)
  for name in shown, used in ← axiomsOf cache senv (sdata.constNames.foldl NameSet.insert {}) shown do
    for axiom_ in used do
      unless allowed.contains axiom_ do
        found := found.push (line "Solution" name (axiomProblem "Solution" name axiom_))
  return if found.isEmpty then #[s!"COMPARATOR-OK\t{question}"] else found

/-- The questions to check, from the file named on the command line: one per line, its id, its compiled
`Challenge.olean` and, if it has a `Solution.lean` that compiled, its `Solution.olean`, separated by tabs. -/
def questions (args : List String) : IO (Array (String × System.FilePath × Option System.FilePath)) := do
  let [path] := args | return #[]
  let lines ← IO.FS.lines path
  return lines.filterMap fun l =>
    match l.splitOn "\t" with
    | [q, c] => some (q, c, none)
    | [q, c, s] => some (q, c, if s.isEmpty then none else some s)
    | _ => none

unsafe def main (args : List String) : IO UInt32 := do
  initSearchPath (← findSysroot)
  let changed ← changedFiles
  let questions ← questions args
  -- The library as the build compiled it, read straight from its compiled files (not imported, so the
  -- packages are loaded only once, below): which modules are the project's, what they import from the
  -- packages, and the declarations each holds.
  let mut seen : NameSet := {}
  let mut queue : Array Name := #[root]
  let mut external : Array Import := #[]
  let mut constants : Std.HashMap Name ConstantInfo := {}
  let mut toCheck : Array (Name × String) := #[]
  while !queue.isEmpty do
    let name := queue.back!
    queue := queue.pop
    if seen.contains name then continue
    seen := seen.insert name
    let data ← readAll name
    for imp in data.imports do
      if imp.module.getRoot == root then
        queue := queue.push imp.module
      else if !external.any (·.module == imp.module) then
        external := external.push imp
    let file := moduleToFilePathString name
    for c in data.constants do
      constants := constants.insert c.name c
      if changed.contains file then toCheck := toCheck.push (c.name, file)
  -- The packages alone, then every declaration of the library added again through the kernel.
  let base ← importModules external {} (loadExts := false)
  match (← (base.toKernelEnv.replay constants).toBaseIO) with
  | .error e =>
    IO.println s!"KERNEL {e}"
    return 1
  | .ok kernel =>
    let cache ← IO.mkRef {}
    let found ← problems cache kernel toCheck
    for line in found do IO.println line
    if found.isEmpty then
      IO.println s!"AXIOMS-OK {constants.size} {toCheck.size}"
    let mut failed := !found.isEmpty
    -- Each question's two files on top of the kernel-checked library.
    for (question, challenge, solution) in questions do
      let lines ← try checkQuestion cache kernel question challenge solution
        catch e => pure #[s!"COMPARE\t{question}\tChallenge\t-\tcouldn't be checked: {e}"]
      for line in lines do IO.println line
      failed := failed || lines.any (·.startsWith "COMPARE")
    return if failed then 1 else 0
