# Verify in CI

A proof is about the code as it was. `theophrastus ci` repeats the checks that passed, so that a later change cannot break them unnoticed. It needs neither a server nor a model.

## Add the manifest

Download the evidence of a run and copy `theophrastus.toml` and the `verification` directory into the directory you verified. The paths in the manifest are relative to it. For a GitHub repository, that is its root.

```toml
[[property]]
title = "The result lies between the readings"
engine = "cbmc"
file = "average.c"
symbol = "average"
specification = "verification/average.c"
expect = "proven"
```

You can also write entries yourself. Leave out `specification` if the sources already contain it. With `expect = "bounded_pass"`, a proof is accepted as well. `concern = "concurrency"` makes ESBMC examine threads.

A Verus contract repeats its function, so update it whenever you change the function.

## Run it

One command repeats every check and can write a JUnit report:

```shell
theophrastus ci --junit results.xml
```

The command reads `theophrastus.toml` in the current directory. Name the manifest if it is elsewhere, as in `theophrastus ci src/theophrastus.toml`. It prints every property and exits with 1 if one of them no longer meets its expected verdict.

## GitHub Actions

This job runs the checks on GitHub:

```yaml
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10.4.2
      - run: uv tool install theophrastus --index https://theophrastus.fun/simple/
      - run: theophrastus engines build cbmc
      - run: theophrastus ci --junit results.xml
```

Build only the engines your manifest names.
