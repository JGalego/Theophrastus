# Architecture

![Theophrastus reads the code, asks a model you host for a specification, runs an engine in a sandbox, decides the verdict from its output, refines and reports.](architecture.svg)

1. **Ask.** Send code, an objective in plain English and any requirements from the command line, a coding agent or the REST API.
2. **Read.** Theophrastus parses the code and maps its functions and modules. No model is involved.
3. **Propose.** The model states properties and writes a specification for each. An audit rejects any specification that would change the code.
4. **Run.** An engine checks the specification in a container without network access.
5. **Decide.** The verdict is computed from the engine's output. A counterexample is replayed against the compiled code or the simulated design where that is possible.
6. **Refine.** The model explains what went wrong. It then repairs the specification, narrows the property, tries another engine or corrects a copy of the code.
7. **Report.** The report and all evidence are stored. Your pipeline can repeat the checks that passed without a model.
