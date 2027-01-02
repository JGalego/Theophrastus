# Reading a report

A report starts with the answer. A table lists every property with its verdict. Violations come first with the values that cause them and any suggested fix. The technical details are folded away at the end.

If a run was stopped or failed, the report says so at the top. A property it had not settled has no verdict.

## Verdicts

| Verdict | What it means |
| --- | --- |
| 🟢 **PROVEN** | Established by the engine within the stated model and assumptions. |
| 🔵 **BOUNDED PASS** | No violation exists within the stated bounds. Beyond them, unknown. |
| 🔴 **COUNTEREXAMPLE** | The engine found a concrete violation. |
| 🟡 **INCONCLUSIVE** | The engine could neither establish nor refute the property. |
| ⚪ **UNSUPPORTED** | The code or property is outside what the engine can analyse. |
| 🟣 **ERROR** | Verification did not complete because of a technical failure. |

A bounded pass is not a proof. The report names the bound, for example a number of loop iterations or an array size.

An engine that passes without reaching a check has shown nothing. Theophrastus tests for that and calls the result inconclusive.

## Assumptions

| Kind | Example |
| --- | --- |
| Callers must ensure | The array is sorted. Two accounts are different objects. |
| Search limited to | At most eight elements. |
| Replaced code | A library function whose source is missing. |
| Engine model | Linux with a 32-bit `int`. |

Read them first. They are where a true proof can mislead you.

## A pass after a counterexample

Sometimes an engine refutes a specification, the model judges that the specification was the mistake, and a later one passes. No engine decided that the first was wrong. The report therefore marks the verdict as reached after a counterexample and shows the violation, the restrictions that the later specification added and the earlier specification. Compare the two before you rely on the result.

## Where a property comes from

A property was requested by you, added by Theophrastus, already in the sources, or narrowed from one that could not be decided. Each shows the sentence that states the intent. If there is none, the intent was inferred and you should confirm it.

## Corrections

After a counterexample, Theophrastus may propose a change as a patch. It only appears if the same specification passes with it and whatever had already passed for that file still does. If no correction passes, check that the specification asks for what you meant, because the mistake can also be there.

## The evidence

`theophrastus download RUN` saves a zip archive with everything needed to repeat the run:

| Path | Content |
| --- | --- |
| `report.md`, `report.json` | The report for people and for programs |
| `evidence/` | Commands, inputs, logs, waveforms and reproducers of every attempt |
| `verification/`, `theophrastus.toml` | What passed, ready for [your pipeline](ci.md). Left out if nothing passed |
| `fixes/` | Proposed corrections as patches |
| `sources/` | The code exactly as it was verified |
| `junit.xml` | The results as test cases |
