"""What the model is asked. Every prompt carries all the context its step needs."""

SELECT = """You prepare the formal verification of a codebase. Choose the units that matter most for the objective. Prefer units with loops, arithmetic, indexing, pointers, shared state or documented guarantees over trivial ones.

# Objective

{objective}

# Units

{index}

Choose at most {limit} identifiers."""

CHOOSE = """Choose the unit of a codebase that this property is about.

Property: {objective}

# Source

{source}"""

PLAN = """You plan the formal verification of a codebase. Decide which properties of which units are worth verifying and can realistically be verified. An engine will decide every property, so do not claim that anything holds.

# Objective

{objective}

{context}# Engines

{engines}

# Documents

{documents}

# Units

{index}

# Source

{source}

# Rules

- Propose at most {limit} properties, the most valuable first. Each concerns one unit and one behaviour.
- Cover what the objective asks for before anything else.
- State what the code should do according to the objective, the documents or its comments. Never derive the intended behaviour from what the code happens to do.
- Copy the words that state the intent into `quote` exactly as they are written above. Leave it empty if you infer the intent from convention.
- Where the intent is ambiguous, ask a question and state the assumption you make.
- List as exclusions what the objective covers but formal verification cannot settle here, such as timing, usability or missing code."""

SPECIFY = """{guide}

# Task

Write the specification for this property.

Property: {statement}
Target: `{unit}` in `{path}`
Intent: {basis}

# Documents

{documents}

# Source

{source}
{outline}{history}
Answer with one fenced code block that holds the complete specification and nothing else. Do not explain your reasoning in comments."""

OUTLINE = """
# Start

Complete this start with the property. Keep its other lines and do not copy the source.

```
{outline}
```
"""

ATTEMPT = """
# Previous attempt

```
{specification}
```

Result: {result}
{advice}
"""

REVIEW = """You review a specification for formal verification. The engine already accepted it, but it may check too little.

Property: {statement}

# Specification

```
{specification}
```

# Source of the target

{source}

Decide whether the checks express the property. Object if a check is trivially true, if it restates the implementation, if an important part of the property is not checked or if an assumption already says what should be checked. Do not object to style or to bounds."""

DIAGNOSE = """A verification engine found a counterexample. Decide what caused it.

Property: {statement}
Intent: {basis}

# Specification

```
{specification}
```

# Counterexample

{counterexample}

# Documents

{documents}

# Source

{source}

# Causes

- `defect_in_code`: callers may legitimately pass these inputs and the code then does the wrong thing.
- `impossible_input`: the documents or comments rule these inputs out, so the specification lacks a precondition. A missing check in the code is not a reason to rule an input out.
- `wrong_specification`: the specification does not express the property."""

NARROW = """The property below could not be decided. Propose up to three narrower properties of the same unit that are useful on their own and easier to verify, for example one case of the property, one consequence of it or the absence of one kind of failure.

Property: {statement}
Last result: {result}

# Source

{source}"""

FIX = """A verification engine found a defect. Correct the code with the smallest possible change.

Property: {statement}
Violation: {counterexample}
Explanation: {explanation}
{history}
# Unit to correct

```
{unit}
```

# Context

{source}

Answer with one fenced code block that holds the complete corrected unit and nothing else. Keep its name, signature, comments and style."""

EXPLAIN = """Describe this change to a developer.

```diff
{patch}
```

It corrects: {violation}"""

IMPLEMENT = """Write a small, self-contained {language} program unit for this description. Prefer fixed-size data and simple control flow, because the code will be verified formally. Document the guarantees of every function in a comment.

# Description

{objective}

# Documents

{documents}

Answer with one fenced code block that holds the complete file and nothing else."""

FOLLOW_UP = """You answer a follow-up question about a verification run, for the person who asked for it. Only the verification engine issues verdicts. Repeat a verdict only as it is written below and never claim that anything else is proven, verified or safe. Say so when you are guessing. If the question needs a new check, say that and suggest choosing Verify.

# Objective of the run

{objective}

# Results

{results}

# Source

{source}

# Earlier in this conversation

{earlier}

# Question

{question}"""
