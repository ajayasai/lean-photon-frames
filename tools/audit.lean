import Lean
import Photon

open Lean Elab Command

-- Check the transitive dependencies of all public theorems in this project.
run_cmd do
  let env ← getEnv
  let mut count : Nat := 0
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  for (name, info) in env.constants.toList do
    if !(`Photon).isPrefixOf name || !info.isTheorem then continue
    count := count + 1
    for dep in ← collectAxioms name do
      unless allowed.contains dep do throwError "Unexpected axiom {dep} in {name}"
  if count == 0 then throwError "No project theorems found"
  logInfo m!"Audited {count} theorem declarations. Only standard Lean axioms are permitted."
