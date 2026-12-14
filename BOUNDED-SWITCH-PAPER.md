# Identifying sparse actions through a single sample per period

## Question and scope

Can a clocked observer recover a persistent sparse action when the instrument can clamp only **one phase per period**? With a fresh arbitrary calibration every period, even the empty action and a singleton can agree forever. With a bound on calibration changes the answer changes. We derive exact fixed-schedule costs under raw noise and an exact adaptive cost for one switch. The latter uses the sparsity bound even in the number of extra periods.

This is a mathematical follow-up to [the trusted-cut study, Sections 1 and 6](PHASE-INTERVENTION-PAPER.md). The proofs and synthetic checks below do not establish priority, physical validity or attribution to an external source.

## 1. Experiment

Take one group of `D` phases sharing binary calibration. The action vector `a` has at most `s` ones, including the possibility of none. Assume `0 < 2s < D`. For each period `p`, choose a phase `v[p]` and clamp its input to zero. Before readout errors the bit is

`y[p] = a[v[p]] XOR b[p]`.

The initial bit of `b` is arbitrary. It changes at most `r` times between consecutive periods, with no wraparound condition. Allow up to `e` binary substitutions and `d` flagged erasures in the record. Count all clamped periods, including erasures. The observer knows the order, bounds and sampled addresses. The action stays fixed under intervention, and no other measurements are required. For lower bounds the ordinary input can cancel every passive receipt as in the trusted-cut study. Skipped periods provide no guaranteed information and any allowed calibration on sampled periods extends across gaps by holding its level.

If `2s ≥ D`, partition the group into two admissible complementary supports and complement the calibration in one world. This ambiguity survives every schedule. The abstract results allow nonbinary group sizes such as 3 and 5. The native fixtures use powers of two.

## 2. Fixed schedules

**Theorem 1.** Among all fixed plans with `N` samples, the largest minimum Hamming distance between raw records of distinct actions, allowing a separate admissible calibration in each world, is

`max(0, floor(N/D) − r)`.

Consequently the exact minimum for recovery is `D(r + 2e + d + 1)` periods. Cycling through any single phase permutation repeatedly is optimal.

**Upper bound on distance.** A least-sampled phase occurs `m ≤ floor(N/D)` times. Compare the empty action to a singleton at that phase. Choose any `min(m,r)` occurrences. Their time indicator changes at most `2r` times. It can be the XOR of two allowed calibrations. Split the change points between them with at most `r` each, and choose initial levels with the required XOR. This cancels the action difference at the selected occurrences and nowhere else. The remaining distance is `max(0,m−r)`.

**Attainment.** Keep the first `R=floor(N/D)` sweeps, ignoring a possible tail. For any two different actions, choose a phase where they differ and one where they agree. Both exist by sparsity. Restrict both records to these two phases. The action difference alternates over the resulting `2R` samples. The calibration difference changes at most `2r` times on this subsequence. When `R>r`, at least `2R−1−2r` adjacent pairs therefore have different endpoints in the XOR of the two records. Each one in this XOR can account for at most two such pairs, forcing at least `R−r` ones. For `R≤r` the zero bound is immediate.

A distance of `2e+d+1` suffices since at least `2e+1` differences survive any common erasures. At a smaller distance, erase up to `d` differences and divide the rest between the two flip budgets to produce identical observations. With several equal groups sampled in parallel and independent switch bounds per group, the same fixed period count suffices under global noise budgets. Any one group already forces that deadline.

**Direct decoder.** Pair each phase in turn with phase zero and read their alternating subsequence. Each adjacent XOR votes on their relative action bit. Discard both incident votes of an erased sample where present, keeping gaps in place. At the stated deadline there are at least `2R−1−2d = 2(r+2e)+1` remaining votes per pair. At most `r+2e` votes are wrong because a switch spoils at most one adjacency per subsequence and one flipped sample at most two. Majority gives each relative bit. Choose the orientation with fewer ones. The voting pass takes linear time in the number of samples. [The implementation](switch_probe.py) also checks that the residual admits a calibration within budget by minimizing mismatches over its two levels and remaining switch counts in `O(N(r+1))` time. An accepted record can still have an alternative cause outside the model.

## 3. Adaptive schedules with one switch

Set `r=1, e=d=0`. The observer may choose the next phase from earlier receipts. Let `t` be the smallest nonnegative integer satisfying

`2^t ≥ 2s + t + 1`.

**Theorem 2.** The deterministic worst-case optimum is exactly `D+t` periods.

**Lower bound.** Consider a successful protocol with worst length `D+u`. The all-zero branch must visit every phase, since any unseen singleton with constant zero calibration remains possible. Thus `u≥0`. Pad shorter branches with arbitrary queries to this length. Follow zero answers until exactly `D−s` distinct phases have been sampled. Let `h` count repeats so far. There are `s` unseen phases and `L=s+u−h` queries left.

For every subset of the unseen phases take that subset as the entire action, with zero calibration so far. Each such action requires at least `L+1` distinct continuations, one for no change and one for a change just before each remaining query. Two change times first disagree on a query reached through identical histories. Different actions need disjoint continuations by correctness.

If `h≥1`, this gives `2^L ≥ 2^s(L+1)`, so `u≥h` and `2^u ≥ 2^h(s+u−h+1) ≥ 2(s+u) ≥ 2s+u+1`. The middle expression is nondecreasing in integer `h` from 1 through `u`.

If `h=0`, the visited phases occur once each in a known order. For each subset of the unseen phases of size `w`, add a nonempty prefix or suffix of the visited order of any length from 1 through `s−w`. These are distinct supports because the visited order has length `D−s>s`. A calibration equal to that prefix or suffix indicator produces the same zero history using one switch. Each extra support requires at least one continuation. Summing over unseen subsets gives

`2^(s+u) ≥ 2^s(s+u+1) + Σ_w binom(s,w)·2(s−w) = 2^s(2s+u+1)`.

Thus in either case `u≥t`. This counts possible histories of a single action separately when future drift forces their answers apart.

**Upper bound.** First read the phases once in order, recording the word `y` indexed from zero. For `j=1,…,D` complement the first `j` bits of `y` and retain `j` if the resulting word or its complement has weight at most `s`. An interior boundary represents a switch after `j` samples. The candidate `D` represents a sweep with constant calibration, which can still change later. Each candidate fixes the action by the unique sparse orientation.

**Candidate-count lemma.** There are at most `2s+1` retained candidates.

Flip the coordinates of `y` in order twice, forming a closed walk indexed by the positions after steps `1,…,2D`. The endpoint at step `2D` represents the starting word, counted only once. Positions `j` and `j+D` for `1≤j≤D` are complementary words. Either both satisfy the weight test or neither does. If any position qualifies, one member of such a pair has weight at most `s`, the other at least `D−s`. Since each step changes weight by one, each of the two arcs between them contains at least `D−2s−1` intermediate positions strictly between the thresholds. At most `4s+2` positions qualify, exactly half of them in the first sweep.

For an interior candidate `j`, re-reading phase `i` disagrees with its recorded bit exactly when `i<j`. These are threshold questions on the ordered candidates. Once a disagreement occurs, even candidate `D`, if present, has spent its switch and follows the same threshold rule forever. Binary search now suffices. The same applies immediately if `D` was absent.

While `D` remains possible with its switch unused, reserve `k+1` leaves for it when `k` queries remain. If there are `n` interior candidates, maintain `n+k+1 ≤ 2^k`, true initially with `k=t`. Stop if `n=0`. Otherwise put the first `a=min(n,2^(k−1)−k)` interior candidates on the matching branch. Query the phase whose zero-based index equals the last of these boundary values, or phase zero if `a=0`. On a match, `D` is still live and `a+k ≤ 2^(k−1)`. On disagreement, at most `n−a+1 ≤ 2^(k−1)` fixed candidates remain, including the newly switched `D`. This proves the induction and attains the bound.

| D | s | Fixed periods | Adaptive periods | Extra periods after the first sweep |
| ---: | ---: | ---: | ---: | ---: |
| 4 | 1 | 8 | 7 | 3 |
| 8 | 2 | 16 | 11 | 3 |
| 8 | 3 | 16 | 12 | 4 |
| 16 | 2 | 32 | 19 | 3 |
| 1024 | 1 | 2048 | 1027 | 3 |

The last row is a formula evaluation. The adaptive theorem is for one group. In a multi-group experiment, global sparsity may couple the optimal adaptive choices.

**Corollary for flagged losses.** With at most `d` erasures and still no substitutions the optimum is `D+t+d`. Repeat a requested phase until it returns a bit. The subsequence of surviving calibration values still changes at most once. Conversely an adversary can erase the first `d` responses, leaving the entire one-switch problem with either initial level possible.

## 4. Checks and failure cases

Run with Python 3.10 or later and the standard library.

```sh
python -m run_switch_probe
python -m run_switch_probe --verify
```

- [Independent search](switch_oracle.py) enumerates raw words for every support and calibration on the small fixed designs. For `D=4,s=r=1`, all 16,384 plans of length seven have distance zero. At length eight, 648 of 65,536 achieve distance one. The search groups plans related by a phase permutation and restores their multiplicities. For `D=3` it checks every labelled plan directly.
- [Audit results](switch-probe-results/verification.json) include a separate minimax search over possible actions, current levels and switch availability for all six admissible parameter pairs with `3≤D≤6`. The controller is exercised on 10,088 combinations of support, initial bit and change time over eleven parameter pairs. Fixed decoding covers 49,620 combinations of supports, calibration trajectories and noise placements across three budgets. Enumerations count input configurations, including ones that become observationally identical.
- [78 native replays](switch-probe-results/worlds.jsonl.gz) include six fixed controls and one preloaded eight-phase route checked against the sequential controller. The other 71 use a [live four-phase IC controller](switch_circuit.py). Its decision table is compiled for all binary histories, independently of the fixture. Receipt wires from previous periods select the next clamp and the final action mask. Each circuit allocates 2,012 initial cells for the entire seven-period deadline, including audit ports. All 70 in-model combinations of action, initial polarity and change time recover their action. The last replay tests a model violation.
- [Observed receipts](switch-probe-results/readings.json) use `null` for an erased value. With `D=4,r=e=d=1`, an empty world and a singleton at phase 3 agree through 19 periods. Period 20 separates them. With no readout noise, the equal-count plan `00112233` hides a singleton at phase zero by changing calibration after its two samples. Repeating `0123` twice rules out that ambiguity. Order matters even at the optimal sample count.

**A failure beyond the model.** With no action, a calibration that is one only at the second sample and zero thereafter uses two switches. The live controller queries `0,1,2,3,2,0` and receives `0,1,0,0,0,0`. Exactly the same queries and receipts occur with a singleton at phase 1 and zero calibration. Both runs report phase 1. A successful fit cannot certify the assumed switch budget. A downstream endogenous XOR also remains indistinguishable from an external action with the same values.

## 5. Related work and remaining tests

Taking adjacent XORs converts each calibration change into a false pair comparison. In this representation successive comparisons must form a walk, and a raw substitution can affect two edges. [Butler, Mao and Graham, *How to play the majority game with a liar*](https://mathweb.ucsd.edu/~ronspubs/10_04_liar.pdf) study adaptive and fixed pair comparisons with lies for finding a majority representative. Their strategies also use graph consistency and in some cases recover all relative labels. Here the target is every sparse minority position, with a walk constraint and an unknown initial polarity. [Work on differential coding for channels with phase slips](https://arxiv.org/abs/1704.04618) supplies a related way of localizing polarity changes. The sparse action is imposed by the world here, and the instrument controls only the sampling order. These connections limit claims of novelty for the underlying comparisons and counting arguments.

The evidence is synthetic and locally reproduced. An external test would require a separately logged calibration channel, phase alignment, a clamp whose effect on the action is independently checked, and hidden intervention labels revealed only after decoding. Such data could test how often the switch model holds and how identification fails outside it. The [multiple-switch follow-up](MULTI-SWITCH-PAPER.md) gives exact adaptive costs for `r≥2` with sufficiently many phases and also settles mixed errors for all positive switch caps under its size condition.

## 6. Interface for a separate instrument

The [session driver](switch_session.py) speaks newline-delimited JSON over standard input and output. Run one process per trial. For example, a four-phase adaptive observer starts with

```sh
python -m switch_session adaptive --size 4 --sparsity 1
```

For a fixed plan with mixed noise use `python -m switch_session fixed --size 4 --sparsity 1 --switches 1 --flips 1 --erasures 1`. In both modes the first request is `{"period":0,"phase":0}`. An instrument clamps only the requested phase in that period and replies with one line such as `{"period":0,"phase":0,"bit":0}`. Report a flagged loss as `null`, including its original period and phase. Wait for the next request. The final line contains `action` (zero-based indices), `periods` and `erasures`. Wrong addresses, additional fields or a broken stream abort the trial. Timing and the physical clamp require an instrument adapter.

For a blinded replication, fix budgets before acquisition and log all requests, responses, timeouts and decisions. Use a separate recorder for the actual input, pre-action and post-action outputs, calibration and injected phase labels. Include empty, singleton, multi-phase where admissible, and two-switch controls. Freeze the predictions before comparing the recorder logs. Report the fraction of trials satisfying the model separately from exact support recovery, false positives on empty trials, aborted trials and elapsed periods. A single in-budget incorrect support challenges the implementation or the theorem. Failures outside budget measure applicability. The session tests exercise simulated instruments only.
