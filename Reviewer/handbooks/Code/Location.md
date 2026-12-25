# Where a file goes

PhyslibFrontier is organized exactly like Physlib, so that each result can be found where a Physlib reader would look for it, and can move into Physlib later without being moved around. This page is PhyslibFrontier's own, part of the Code handbook; how Physlib's folders are organized is on its `Organization.md` page.

## Contents

1. [Put each file where Physlib would put it](#mirror)
2. [Nothing directly in PhyslibFrontier/](#no-top-level)
3. [A new folder only where Physlib has none](#new-folders)

<a id="mirror"></a>

## 1. Put each file where Physlib would put it

A Lean file of the library goes at the path Physlib would give it, with `PhyslibFrontier/` in place of `Physlib/`. Find the Physlib folder for the definition the file is about (see `Organization.md`: every result sits under the most specific definition its statement concerns), and use the same folders under `PhyslibFrontier/`.

For example, the Dirac energy levels of hydrogen build on Physlib's hydrogen atom, `Physlib/QuantumMechanics/Hydrogen/`, so they go in `PhyslibFrontier/QuantumMechanics/Hydrogen/DiracEnergyLevel.lean`, not `PhyslibFrontier/DiracEnergyLevel.lean`. Its module is then `PhyslibFrontier.QuantumMechanics.Hydrogen.DiracEnergyLevel`, imported by `PhyslibFrontier.lean`.

The first folder is always one of Physlib's areas, such as `QuantumMechanics`, `Electromagnetism`, `Relativity`, `Particles`, `StatisticalMechanics` or `Mathematics`. The CI script `45-file-location` checks this part.

A file that moves an existing result to the right place must say so in its commit description, and keep the result's name and statement.

<a id="no-top-level"></a>

## 2. Nothing directly in PhyslibFrontier/

No Lean file sits directly in `PhyslibFrontier/`, apart from the project's placeholder `PhyslibFrontier/Basic.lean`. A file there fails this page, however well it is written.

<a id="new-folders"></a>

## 3. A new folder only where Physlib has none

Make a new folder, under the right area, only when Physlib has none for the definition, and name it after that definition, as `Organization.md` asks (for example `QuantumMechanics/Hydrogen/`, not `QuantumMechanics/HydrogenStuff/`). Don't make a parallel folder for something Physlib already has a folder for, under another name.
