# Writing objectives

You do not have to learn a specification language. How well a run answers your question still depends on how you ask it.

## Say what the code should do

An engine compares code with an intent. Theophrastus looks for yours in the objective, the documents and the comments. If it finds none, it infers one and the report says so.

| Instead of | Write |
| --- | --- |
| Check the scheduler. | At most one task holds the lock at any time. |

## State one requirement at a time

Separate requirements get separate verdicts, so you learn exactly which one fails.

| Instead of | Write |
| --- | --- |
| The search works. | The result is an index of the key. The result is -1 if the key is absent. |

## Mention what callers guarantee

Otherwise the first counterexample is likely to be an input that never occurs.

| Instead of | Write |
| --- | --- |
| Verify `find`. | Verify `find`. Callers always pass a sorted array. |

## Start small

Engines answer precise questions about small units faster than broad ones about a whole system.

| Instead of | Write |
| --- | --- |
| Verify the firmware. | Verify `push` and `pop` in `ring_buffer.c`. |

## Attach your documents

Add requirements, protocol descriptions or datasheets. Every property quotes the sentence it is based on, and Theophrastus checks that the sentence really occurs there.

```shell
theophrastus verify ./src "The parser follows the protocol." --document protocol.md
```

## Answer the questions

A run that finds an ambiguity makes an assumption and goes on. Your answer saves the next run from guessing.

```shell
theophrastus answer RUN 1 "Yes, the length may be zero."
theophrastus continue RUN "Verify this again with my answer."
```
