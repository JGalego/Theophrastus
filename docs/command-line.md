# Command line

Commands that start or read runs talk to the server, which `theophrastus serve` starts. Use `--server` before the command if it is not on this machine's port 8080. `check`, `ci` and `engines` work without a server or a model.

## Start a run

```shell
theophrastus verify ./ring-buffer "Prove that no element is lost." --document requirements.md
theophrastus verify https://github.com/OWNER/NAME "Prove that every function is memory safe."
```

The path can be a file, a directory or a public GitHub repository, optionally with `/tree/REF`. In a Git repository, ignored files are left out. Credentials, dependencies and binary files are always left out. Add `--document` for every file of requirements. Add `--detach` if you do not want to wait.

## Follow and read it

```shell
theophrastus list
theophrastus wait RUN
theophrastus show RUN --report
theophrastus download RUN
```

`show` prints the verdicts, `--report` the full report and `--json` everything. `download` saves the evidence as a zip archive.

## Answer and continue

When your intent is unclear, a run states what it assumed and asks. Answer by number and continue. The next run knows your answers and the earlier results.

```shell
theophrastus answer RUN 1 "Yes, it may round towards zero."
theophrastus continue RUN "Verify this again with my answer."
```

Add `--path` to submit the code again after you changed it.

## Check your own specification

`check` runs one engine on a specification you wrote. `guide` explains the notation.

```shell
theophrastus engines guide cbmc
theophrastus check cbmc average.c average average.spec.c
```

Leave out the specification if the sources already contain it, for example a Kani harness or a Lean file.

## Manage projects

```shell
theophrastus rename PROJECT "Ring buffer"
theophrastus cancel RUN
theophrastus delete PROJECT
```

`delete` removes a project with its sources, runs and evidence for good.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Everything passed. |
| 1 | Something did not pass. |
| 2 | The run failed. |
