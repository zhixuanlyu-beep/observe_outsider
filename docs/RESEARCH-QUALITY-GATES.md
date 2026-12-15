# Research quality gates

This document separates what the repository currently establishes from what would be needed for a defensible, externally reviewable scientific contribution.

## Current scope

The project studies identifiability and causal attribution in finite interaction-combinator (IC) observer models. Its strongest recurring methodological pattern is to construct observationally equivalent worlds, then state exactly which additional signal or intervention separates them.

The current repository includes:

- finite-world indistinguishability analyses and explicit counterexamples;
- native IC constructions and frozen experiment matrices;
- independent replay and structural checks for selected experiment families;
- passive, intervention, local-log, bounded-memory, and affine-realization studies;
- archived machine-readable observations and certificates.

These are meaningful computational results. They do **not**, by themselves, establish a general theorem for arbitrary IC networks, empirical validity in physical systems, or independent replication by an unaffiliated laboratory.

## Non-negotiable gates for new claims

### 1. State the model before stating the result

Every theorem or experimental claim must identify:

- the world class and allowed internal mechanisms;
- the observer's information, timing, and intervention powers;
- fairness, synchrony, memory, and clock assumptions;
- the exact identifiability target (detection, localization, attribution, or entry-point identity);
- whether the claim is finite-horizon, eventual, or uniform over all admissible runs.

Do not transfer a result between these model classes without a proof.

### 2. Separate indistinguishability from a failed algorithm

For an impossibility claim, publish two admissible worlds with the same complete observation history (or an infinite fair paired execution when claiming permanent ambiguity) and different answers to the target question.

For a positive identifiability claim, prove that every admissible world consistent with the observation gives the same answer. A successful heuristic on a finite benchmark is not such a proof.

### 3. Make certificates independently checkable

A verifier should not call the generator's inference routine to validate its own conclusion. Prefer a small checker that consumes frozen inputs and explicit witnesses, checks structural invariants, and recomputes the claimed result using a separately implemented semantics.

Record hashes for the exact inputs, model specification, generated artifacts, and verifier version. A changed input must fail closed rather than silently reuse a stale result.

### 4. Keep evidence classes distinct

Label each result as one of:

- **proof**: a mathematical argument with all quantifiers and assumptions stated;
- **exhaustive finite computation**: a complete search over a specified finite model;
- **simulation**: executions of a specified implementation and schedule family;
- **reanalysis**: a new analysis of previously frozen observations;
- **empirical observation**: measurements from an independently described physical or external system.

Overlapping windows are not independent samples. Multiple schedules over one frozen model are not independent replications. A verifier replay is not a second physical experiment.

### 5. Report negative results and resource costs

Publish failed cases, boundary cases, search bounds, omitted model classes, runtime, memory, and IC cell/interaction costs. Distinguish asymptotic claims from measurements on a finite instance. Never describe a bounded search as an unrestricted impossibility result.

### 6. Establish novelty and external scrutiny

Before presenting a result as a major discovery:

1. formulate the exact theorem in a short, standalone statement;
2. compare it against the closest literature, including alternative terminology;
3. identify which part is genuinely new rather than a repackaging or a special case;
4. invite an independent expert to check the proof and a separate implementer to reproduce the computation;
5. publish reviewable artifacts and document disagreements or corrections.

No automated test suite can establish novelty, scientific importance, or a Nobel-level contribution.

## Known limitations to preserve in summaries

- The 108 windows discussed in the assumption-removal study are overlapping windows derived from an existing synchronized archive, not 108 independent experiments.
- Local-log and bounded-memory analyses deliberately discard some global timing information; their conclusions apply to those projected records.
- A finite family of worlds can establish ambiguity within that family, not across every conceivable internal mechanism.
- A successful native reduction and independent replay validate the specified construction and trace, not the physical truth of the model.
- A trusted intervention point or source log is an additional capability. Attribution results must state who can observe or guarantee it.

## Reproduction commands

From the repository root, on Python 3.10 or later:

```sh
python -m unittest discover -v
python -m assumption_audit --verify
python -m assumption_audit.local --verify
python -m assumption_audit.local_memory
python -m run_phase_probe --verify
```

The CI workflow runs these read-only checks on Python 3.10 and 3.12. Large native experiment generation is intentionally not part of the default CI job; consult the experiment catalog and reproduction instructions before launching it.
