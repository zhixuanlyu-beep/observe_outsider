# Reproducing the passive-state and active-intervention results

This package accompanies [Exact passive state complexity with a supplied clock](AFFINE-REALIZATION-PAPER.md) and [Identifying sparse post-law action through a trusted clocked input cut](PHASE-INTERVENTION-PAPER.md). It contains the theorems and counterexamples, source code, archived native reductions, and machine-checkable certificates. The experiments require Python 3.10 or newer and use the standard library. Run the commands from the directory containing this file.

## Check the included evidence

The [multiple-switch result](MULTI-SWITCH-PAPER.md) has a separate [finite audit](switch-probe-results/walk-audit.json). It checks the candidate lists and adaptive tails against direct enumeration of 39,480 prefix error sets, solves twelve small minimax games and replays four full-length tapes without substitutions and six with mixed noise. The prefix tests independently enumerate substitutions to check the first identifying sample and its predecessor on all ten tapes. The ordered-clock tests cover the separate elapsed-slot claim for stable calibration.

The [bounded-switch follow-up](BOUNDED-SWITCH-PAPER.md) includes [78 native IC traces](switch-probe-results/worlds.jsonl.gz), [per-case readings](switch-probe-results/readings.json) and [exhaustive checks](switch-probe-results/verification.json). The verifier reconstructs the circuits, checks the live four-phase controller against sequential decisions, and requires a specific false positive outside the one-switch model. The unit tests include retries on flagged erasures.

```sh
python -m run_affine_realization --verify
python -m run_visible_realization --verify
python -m run_phase_noise --verify
python -m run_tap_design --verify
python -m run_phase_probe --verify
python -m run_raw_probe --verify
python -m run_drift_probe --verify
python -m run_switch_probe --verify
python -m run_multi_switch --verify
python -m unittest test_switch_probe test_multi_switch test_ordered_clock test_prefix_supports
python -m verify_scale_separation
```

The exact-state check verifies 15 minimum-state certificates and replays 10 native witnesses. The phase-tap command reconstructs four minimum-state witnesses, compares its rank formula to a separate elimination and direct enumeration, and replays four native reductions. The phase-noise command checks joint and input-only distances against enumeration of small affine circuits and replays three native traces with exposed tap inputs. The tap-design command independently enumerates feasible subsets for finite-window and settled weighted budgets, checks the sparse case with a separate knapsack recurrence, and replays six native witnesses. The phase-probe command checks 62 interventions and controls, including ambiguous clamped worlds and active decoding under unknown calibration. The raw-probe command checks live adaptive clamp decisions against integer vote counts and solves 34 small adversarial games. The drift-probe command replays 13 native graphs, evaluates 21,036 cuts, checks 24 noiseless optima through an independent search over partitions, and compares the path decoder against exhaustive calibration on the noisy native designs. The scale-separation command checks 15 frozen-cost certificates and 75 native worlds, independently recomputes cost ledgers and checks arbitrary histories with direct identity wiring.

## Regenerate the evidence

```sh
python -m run_affine_realization --output reproduced-affine
python -m run_affine_realization --verify --output reproduced-affine
python -m run_visible_realization --output reproduced-visible
python -m run_visible_realization --verify --output reproduced-visible
python -m run_phase_noise --output reproduced-noise
python -m run_phase_noise --verify --output reproduced-noise
python -m run_tap_design --output reproduced-design
python -m run_tap_design --verify --output reproduced-design
python -m run_phase_probe --output reproduced-probe
python -m run_phase_probe --verify --output reproduced-probe
python -m run_raw_probe --output reproduced-raw-probe
python -m run_raw_probe --verify --output reproduced-raw-probe
python -m run_drift_probe --output reproduced-drift-probe
python -m run_drift_probe --verify --output reproduced-drift-probe
python -m run_switch_probe --output reproduced-switch-probe
python -m run_switch_probe --verify --output reproduced-switch-probe
python -m run_multi_switch --output reproduced-switch-probe/walk-audit.json
python -m run_multi_switch --verify --output reproduced-switch-probe/walk-audit.json
python -m run_scale_separation --output reproduced-scale
python -m verify_scale_separation --output reproduced-scale
```

The affine archive contains the optimum recurrence and, when the optimum is positive, a list of equations at the preceding order whose XOR gives `0=1`. Equations are enumerated by start frame (zero-based), then by receipt lane. Masks are written as integers with bit zero corresponding to the lowest index. Native graphs store engine cell IDs, kinds, ports and wires, as well as the exact sequence of pairs reduced under FIFO. The `--verify` command reconstructs the witness outputs and checks those reductions.

- [Exact realization data](affine-realization-results/certificates.json) · [Native reductions](affine-realization-results/worlds.jsonl.gz) · [Audit record](affine-realization-results/verification.json)
- [Phase-tap certificates](visible-realization-results/certificates.json) · [Native reductions](visible-realization-results/worlds.jsonl.gz) · [Audit record](visible-realization-results/verification.json)
- [Phase-noise certificates](phase-noise-results/certificates.json) · [Native reductions](phase-noise-results/worlds.jsonl.gz) · [Audit record](phase-noise-results/verification.json)
- [Weighted-design certificates](tap-design-results/certificates.json) · [Native reductions](tap-design-results/worlds.jsonl.gz) · [Audit record](tap-design-results/verification.json)
- [Active phase-probe readings](phase-probe-results/readings.json) · [Native reductions](phase-probe-results/worlds.jsonl.gz) · [Audit record](phase-probe-results/verification.json)
- [Raw-error clamp readings](raw-probe-results/readings.json) · [Native reductions](raw-probe-results/worlds.jsonl.gz) · [Audit record](raw-probe-results/verification.json)
- [Drifting-calibration readings](drift-probe-results/readings.json) · [Native reductions](drift-probe-results/worlds.jsonl.gz) · [Audit record](drift-probe-results/verification.json)
- [Frozen scale comparison](SCALE-SEPARATION-REPORT.md) · [Experiment manifest](scale-separation-results/manifest.json) · [Audit record](scale-separation-results/verification.json)

Rebuild the ZIP from the source directory with `python -m build_affine_reproduction`. The ZIP contains `SHA256SUMS` for its individual files.
