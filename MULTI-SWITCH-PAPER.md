# Exact adaptive sampling under repeated polarity changes

## 1. Problem and result

A persistent binary vector `a` marks the phases at which a post-law action occurs. It has length `D` and weight at most `s`, with `0 < 2s < D`. In period `p` an observer selects one phase `v[p]` and receives `a[v[p]] XOR b[p]`. The initial calibration bit is arbitrary and its value changes at most `r` times. The observer must recover the full support, including the empty case. As in the [single-sample model](BOUNDED-SWITCH-PAPER.md), the input cut is trusted, the action is invariant under the clamp, passive receipts can all be cancelled and phase addresses are reliable. All bounds concern worst-case periods for deterministic protocols in one group.

**Theorem.** Suppose `r ≥ 2`, set `m = floor(r/2)+1`, and assume `D ≥ 2m+1`. With no substitutions and at most `d` flagged losses, the exact adaptive cost is

`T = mD + r + 2(r mod 2) + d`.

In particular it is independent of the sparsity cap throughout its admissible range. The first `mD+1` surviving samples can follow a fixed schedule. Only the final comparisons need feedback. The proof for `r=3, 5≤D≤9` includes a finite exhaustive check in Section 5.

| Phases | Switch cap | Fixed optimum | Adaptive optimum | Saving |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 2 | 48 | 34 | 14 |
| 16 | 3 | 64 | 37 | 27 |
| 16 | 4 | 80 | 52 | 28 |
| 64 | 5 | 384 | 199 | 185 |

These rows have no losses. The fixed costs use [the fixed-schedule distance theorem](BOUNDED-SWITCH-PAPER.md#2-fixed-schedules). The [audit](switch-probe-results/walk-audit.json) contains explicit input tapes attaining the adaptive deadlines for all four rows.

**Scope matters.** At `D=3,s=1,r=2` the formula would give eight. An unrestricted finite game instead gives nine, the fixed cost. The same game gives twelve at `r=3`, one above the extrapolation. The size hypothesis cannot simply be dropped.

## 2. Comparisons and a lower bound for every policy

First set `d=0`. The first sample has arbitrary polarity. XOR each later sample with its predecessor. This gives the relative action bit on the edge between successive phases, inverted exactly when calibration changes. A comparison history is a walk with up to `r` false answers. Conversely every such history is realizable. For a proposed action the first receipt sets the initial polarity and the erroneous comparisons specify all changes. This equivalence holds along adaptive branches since earlier receipts determine the next phase. A comparison of a phase to itself provides no action information.

Follow the branch with first bit zero and all comparison answers zero. Count each traversal between distinct phases toward the degree of both endpoints. The empty action and a singleton at any vertex of degree at most `r` are both feasible. Let `P` be the number of samples through the first time all degrees reach at least `r+1`. Such a time must exist before termination.

**Last traversal.** Change its answer to one. A vertex just reaching degree `r+1` had degree `r` before this traversal. Its singleton now has no lies left and the empty action has used one. Answer the next `r−1` comparisons truthfully for this singleton. Both actions remain possible, so at least `r` further samples are necessary. This gives `T ≥ P+r`.

For even `r=2m−2`, every phase at time `P` has been sampled at least `m` times, since a sample contributes at most two to its degree. Thus `P ≥ mD`, proving the required lower bound.

For odd `r=2m−1` the degree sum forces `P≥mD+1`. If strict, the last-traversal bound suffices. At equality every vertex has degree exactly `2m` and the closing edge joins two distinct vertices. Changing its answer to one leaves **both** endpoint singletons feasible with no lies left. The empty action can still spend `r−1` lies. In another `r` comparisons every answer string except the all-ones string remains possible under the empty action, whatever phases are chosen. Only one leaf can therefore remain for two distinct singleton actions. Padding an early stop to the same depth changes nothing. At least `r+1` more samples are necessary. This proves the extra period in the odd case.

## 3. A fixed prefix with few alternative explanations

On residues modulo `D`, join each vertex to its translates by `±1,…,±m`. For `r=3` and `D≥10` use `±1,±3` instead. Each graph is simple, connected and regular of degree `2m`. Follow an Euler circuit from phase zero to read each of its `mD` edges once. This uses `mD+1` samples. For the received comparison word keep all vertex labellings modulo global complement that disagree on at most `r` edges. We may ignore sparsity until the final orientation.

Two labellings differ on the cut of their vertex disagreement set. Their comparison distance is therefore the number of edges in that cut. Write `b(x)` for a labelling's number of mismatches with the received edge word. Two surviving labellings must have distance at most `b(x)+b(y)≤2r`.

**Cut lemma.** The singleton cut has size `2m`. Every other nontrivial cut has at least `4m−2` edges, counting a singleton complement as a singleton. For `m≥3` and for the graph with steps 1 and 3, equality requires two adjacent vertices on one side.

*Consecutive steps.* If the smaller side has size `2≤u≤2m−1`, there are at most `u(u−1)/2` internal edges. The cut has size at least `u(2m−u+1) ≥ 4m−2`. Equality requires a clique and `u=2` or `u=2m−1`. The latter case with `m≥3` would have `D≥4m−2>3m`. A clique then lies in a cyclic interval of length at most `m` edges. Indeed, relative to any member its farthest neighbours in the two directions must have distances summing to at most `m`, since the arc the other way exceeds `m`. Thus it has at most `m+1` vertices.

If both sides have at least `2m` vertices and neither side has a run of `m` consecutive vertices, every vertex has an opposite neighbour in each direction. The cut has at least `4m` edges. Otherwise break the cycle within a run of at least `m` vertices of one side. The other side, of size `u`, has at most `Σ_{j=1}^m(u−j)` internal edges, by ordering its vertices along the line and counting forward neighbours. No edge can cross the omitted run. Its cut has at least `m(m+1)` edges, at least `4m−2` for `m≥2` and strictly greater for `m≥3`.

*Steps 1 and 3.* Let `z_i` indicate a crossing on the unit edge from `i` to `i+1`. The crossing indicators for step 3 are `w_i=z_i XOR z_(i+1) XOR z_(i+2)`. Both weights are even. For a cut of size at most six only three cases arise.

- If `wt(z)=2`, the two sides are intervals. When both lengths are at least three, six step-3 edges cross. A smaller cut therefore isolates one vertex or two consecutive vertices.
- If `wt(z)=6`, then `w=0`, forcing membership to be invariant under step 3. A nonconstant pattern of period three has at least `2D/3>6` unit crossings for `D≥10`.
- If `wt(z)=4`, there are two consecutive zero positions since `D≥10`. Cut there to view the four ones on a line. The sliding triple parity has a one at each outer end, so weight at most two forces every interior triple parity to vanish. Starting with the first one, cancellation successively forces the pattern `110110` followed by zeros. Equivalently the nonzero span is `11011`. The two isolated vertices are three steps apart, hence adjacent in the chosen graph.

This proves the lemma. In particular the degree and cut requirements hold on a doubled cycle of size `2D` with the same steps as well.

## 4. Adaptive resolution of the remaining candidates

From the current phase one can always choose a next phase that splits distinct candidates. If all relative bits from that phase agreed, the candidates would be identical modulo complement. After each answer charge one additional mismatch to every disagreeing candidate and discard any whose total exceeds `r`.

With two candidates a separating query consumes one of their remaining lies or removes a candidate. At most `2r−b(x)−b(y)+1` queries suffice. For even `r`, the cut lemma excludes all differences except singletons since `4m−2>2r`. Three distinct labels cannot all be single flips of one another for `D≥5`. Thus at most two remain and the tail is at most `2r−2m+1=r−1` queries.

Now take odd `r`, excluding the five finite sizes in Section 5. Every difference is a singleton or an adjacent pair, modulo complement. A pair difference costs exactly `2r`, forcing both labellings to have used all `r` lies. Call such labellings exhausted.

**List bound.** At most four labellings survive. Translate one candidate to the empty set by XOR and represent differences by sets of size at most two. Since `D≥7`, a symmetric difference of size three or four cannot have a complement of size at most two. Thus the pairs are intersecting and every singleton belongs to every pair. Intersecting pairs form a star or a triangle. The triangle case gives at most four labels including the empty set. With only one pair there are at most two singletons. In the remaining cases the family lies in a radius-one ball around some centre, possibly absent from the list.

For leaves obtained by flipping distinct vertices `i,j` of a common centre, the pair difference forces adjacency and exhaustion. Also the observed word agrees with both leaves off their mutual cut, since the two mismatch counts sum exactly to their distance. In particular on edge `ij` the observed word disagrees with the centre. Four leaves are impossible. On the edge joining two of them, the other two would force agreement with the centre by the same argument. Three leaves force at least three centre mismatches. This proves the bound.

If all candidates are exhausted, three comparisons suffice. If only two remain, their distance is at least `2m=r+1`, so at most `r` more comparisons suffice. Otherwise let a nonexhausted centre have cost `b<r`. All other candidates differ from it by one vertex. There are `p=2` or `3` such leaves, all exhausted, with `b≥1` or `b≥3` respectively. Each splitting comparison removes a leaf or consumes a remaining centre lie until the centre drops out, after which only exhausted leaves remain. At most `p+r−b≤r+1` comparisons suffice. Added to the circuit prefix, these bounds match Section 2.

The last labelling has a unique orientation of weight at most `s` for in-model data. For flagged losses, retry a requested phase until a bit arrives. Taking a subsequence cannot increase calibration changes. Erasing the first `d` queries proves the matching additive lower bound, since the initial polarity of the surviving sequence is still arbitrary.

## 5. Finite cases and independent verification

For `r=3` and `5≤D≤9` use the squared cycle. Six-edge cuts can now separate long intervals. The implemented rule picks a query minimizing the absolute difference between the two prediction counts, breaking ties by lowest phase index. An exact finite check suffices for these sizes.

For each subset of at most three erroneous edges take the observed edge vector to be its indicator. Enumerate all `2^(D−1)` relative labellings with phase zero fixed and calculate their Hamming distances directly. Keep distances at most three. Recursively examine **both** answers to each chosen query, charging mismatches as above. This checks every possible true labelling. Translating all candidates by the true relative labelling simply complements some prediction columns, so query choices and worst depths are invariant. The first raw bit is irrelevant. Every legal tail answer branch is included.

| D | Error sets | Maximum list | Maximum extra comparisons |
| ---: | ---: | ---: | ---: |
| 5 | 176 | 5 | 4 |
| 6 | 299 | 6 | 4 |
| 7 | 470 | 7 | 4 |
| 8 | 697 | 8 | 4 |
| 9 | 988 | 9 | 4 |

The [executable check](run_multi_switch.py) also compares every computed list with the implementation and checks the chosen query and budget updates. The [record](switch-probe-results/walk-audit.json) includes 39,480 error sets over nine parameter pairs and twelve [independent minimax games](multi_switch_oracle.py). The latter enumerate feasible worlds directly and allow every next phase. They include the small-size exceptions and provide a check of the lower bound where computationally feasible. A [separate unit test](test_multi_switch.py) checks the cut inequalities on 1,660,158 nontrivial partitions across all eligible size and switch-cap pairs through 17 phases, counting complementary sides once per design.

## 6. Decoding, an implementation trap and raw substitutions

### 6.1. Decoding with edge-disjoint trees

The [session decoder](multi_switch.py) uses [a packing of spanning trees](walk_trees.py). Here the switch budget is `r<2m`, or the effective budget in Section 7. Pack `m` edge-disjoint spanning trees into the prefix graph. Every feasible labelling disagrees on at most one edge of at least one tree, since two disagreements per tree would require at least `2m` changes. Thus it suffices to integrate the observed parities down each tree, considering either no correction or one corrected tree edge. Score each proposal against **all** edges, normalize the first vertex to zero, and keep every distinct proposal within budget. The 39,480 prefix checks compare this list against both direct enumeration and Section 6.2.

For consecutive steps, use roots `c=0,…,m−1`. Each vertex `v≥m` has as parent the unique vertex congruent to `c` modulo `m` among its previous `m` vertices in linear order. Following parents reaches the root. Among the first `m` vertices, attach those above `c` to the root and those below it to `D−m+c` across the wrap. These edges have cyclic distance at most `m`. The predecessor edges have distinct parents across trees for each child, the initial edges have distinct smaller endpoints, and the wrap edges have distinct larger endpoints. The three classes are disjoint.

For the steps 1 and 3 graph, colour indices with repeating colours `0011`. For each colour, give every vertex `v≥3` its unique parent of that colour among `v−1,v−3`. In tree zero attach 0 to root 1 and 2 to `D−1`. In tree one attach 1 to root 2 and 0 to `D−1`. The late attachments cannot form cycles because 2 in tree zero and 0 in tree one are never selected as parents. The four added edges are distinct and unused by the predecessor rule.

**Scoring cost.** Correcting the edge above a vertex toggles its subtree. An observed edge changes mismatch cost by +1 if currently correct and −1 otherwise, precisely for corrections on the tree path joining its endpoints. Add that signed change along the path to accumulate all possible single corrections simultaneously. For consecutive steps the vertices congruent to the root form a path with spacing `m`. Outside the first `2m` positions each vertex is on that path or attached to it by one edge. A nonwrapping graph edge there has bounded tree distance. The `O(m²)` remaining edges have distance `O(D/m)`, so the aggregate path cost is `O(mD)` per tree. For steps 1 and 3 the selected colour forms a path with alternating gaps one and three, with the remaining interior vertices one edge away. Only constantly many boundary edges can cost linear time. The list bounds in Sections 4 and 5 limit the number of accepted reconstructions per tree by a constant. Thus the tree decoder uses `O(m²D)` operations and `O(mD)` working storage including the graph. This bound covers label recovery, excluding the optional early-stop monitor.

### 6.2. Independent cycle decoder

The [reference decoder](multi_switch.py) uses short cycles to avoid enumerating all vertex words. For steps `1,…,m`, check each step `j≥2` against steps 1 and `j−1`. With steps 1 and 3 check each triple of unit edges against its step-3 edge. An odd parity requires a correction on that cycle. Branch on every as-yet uncorrected edge of it up to the mismatch budget. A branch consistent with any feasible explanation is retained at every step.

When the local checks pass, the unit edges determine all longer edges. If the unit-cycle parity is even, integrate along the cycle to recover a relative labelling. No other labelling can be reached within the remaining budget, since a nontrivial cut costs at least `2m>r`.

If the unit-cycle parity is odd, integration instead gives a labelling on the doubled cycle with opposite bits at antipodal positions. XOR it with two copies of any proposed ordinary labelling. The result is still antipodally opposite and has a cut exactly twice the proposed mismatch count. The cut lemma makes this greater than `2r` for even `r` and for odd `r` in the nonexceptional designs, since neither side has size two. Thus this branch can be discarded there.

**Counterexample found by enumeration.** For the small squared cycles at `r=3` this last inequality can fail. On five phases invert comparisons on edges `01,02,14`. Every local triangle check passes but the unit cycle has odd parity. Five feasible relative labellings remain, each costing three. The first implementation returned an empty list. The corrected decoder includes the entire unit cycle as an additional branching check in these five sizes. [Regression test](test_multi_switch.py)

The search has a linear scan per node and at most four children outside the five finite cases. This gives a conservative `O(4^r mD)` bound for fixed-size edge operations outside those cases, with exponential dependence on the switch cap. Period optimality is separate from computational cost.

## 7. When raw substitutions and calibration changes coexist

Let `r≥1` be the number of allowed switches, `e≥1` the substitution budget and `d≥0` the erasure budget. Put `R=r+2e`, `m=floor(R/2)+1` and assume `D≥2m+1`. Each substituted bit can be absorbed into an effective calibration at the cost of at most two changes. Using the preceding theorem with cap `R` gives an upper bound. The enlarged model allows patterns that substitutions cannot produce. The implementation also checks the recovered residual against the original budgets by dynamic programming.

**Mixed-error theorem.** With `B=mD+R+d`, the optimal adaptive length is

- exactly `B` for positive even `r`,
- exactly `B+1` for `r=1`,
- exactly `B+2` for odd `r≥3`.

For every `r≥2` the optimum agrees with the pure-switch formula at `R=r+2e`, even though the sets of admissible records differ. The stable case `r=0` has different lower bounds and is excluded. As before, initial erasures give an additive lower bound, and retries give the matching overhead. The rest of this section sets `d=0`.

**Continuation lemma.** Start with the empty action, current calibration zero, and the full remaining budgets. Changes are counted from this fixed level, including a change immediately before the first new sample. For `r≥1`, every word of length `R` is possible. Match the first `r−1` bits by changing calibration as necessary. Set the level for the last `2e+1` to their majority, using at most one more switch and at most `e` substitutions. The statement also holds from level one by complementing all bits. Phase choices are immaterial for the empty action.

**Unique exception at length `R+1`.** For `r≥2` the only impossible word from level zero is `1010…` of that length. This alternating word has `R+1` transitions when the preceding zero is included. Substituting one bit can add at most two transitions, so at most `R` are possible. For the converse, induct on `e` with `r` fixed. At `e=0` every other word has at most `r` transitions. For `e>0` consider two cases.

1. The initial pair is `00`, `01` or `11`. Match it with at most one switch and no substitutions. The remaining length is `R−1=(r−1)+2e`. Apply the continuation lemma from the resulting level with `r−1≥1`.
2. The initial pair is `10`. Keep the calibration at zero for **both** positions and substitute the first bit. This uses no switches. The remaining length is `R−1=r+2(e−1)+1`, starting again at zero. The induction hypothesis excludes only the alternating continuation, which would make the entire word alternating.

For `r=1,e=1`, both `1010` and `1100` are impossible from zero. This is where the extra switch matters.

Follow zeros until every phase has occurred at least `m` times. Before its `m`th visit, a singleton can be hidden at all its occurrences by substituting at most `e` of them and setting calibration one only at the remaining at most `floor(r/2)` occurrences. Thus the protocol cannot stop earlier. Let the last phase to reach this count do so at period `P≥mD`, counting from one. For even `r`, take the corresponding singleton, hide its earlier appearances as just described, and use level zero from `P` on. The empty action can imitate the next `R` answers starting at `P`. A further answer is necessary, giving at least `P+R` periods. For odd `r`, spend the spare switch to set level one from `P` on, so the singleton is hidden through `P`. The same argument starting at `P+1` forces at least `P+R+1` periods. This proves both lower bounds and settles positive even `r`.

**The last period for odd `r≥3`.** Write `r=2k+1`, so `m=k+e+1`. If `P>mD`, the preceding bound suffices. At equality every phase occurs exactly `m` times in the all-zero history. Let `x` and `y` be the phases queried first and last on that history. This argument concerns an arbitrary policy before any choice of graph or decoder.

- For the singleton at `x`, set calibration one on its first occurrence and any `k` other occurrences, all before the final period of the prefix. Set calibration zero everywhere else, including after the prefix. This is possible even if `x=y`, since `e≥1` leaves room to omit the last occurrence. Substitute the other `e` occurrences of `x`. The initial one costs at most one switch to leave, and the other selected positions cost at most two each.
- For the singleton at `y`, set calibration one on its last occurrence and any `k` earlier occurrences excluding the first period. Continue at one forever. Set calibration zero elsewhere and substitute the other `e` occurrences of `y`. The last run costs at most one switch to enter. Again the switch cost is at most `2k+1`.

Both constructions give the same first `P` raw zeros as the empty action with constant zero calibration and no errors. They are fixed tapes once the policy's zero branch is known. Future receipts at a requested phase `v` are respectively `[v=x]` and `1 XOR [v=y]`.

Suppose a deadline of `P+R+1` sufficed. Pad any shorter branch to this depth with arbitrary further queries, retaining its decision. Each of the two singleton constructions determines a length-`R+1` raw continuation along its own adaptive branch. If `x≠y`, these words must differ by correctness, since identical words induce the same future requests and terminal decision. If `x=y`, they differ already on the very next request, which is common to both. In either case **two distinct continuations require a nonempty decision**. The empty action has spent no budget and can realize all but one such word by the unique-exception lemma. It can therefore reproduce at least one of those two transcripts, a contradiction. This proves the lower bound `mD+R+2` and matches the effective-switch upper bound. No assumption about exhaustion of an intermediate candidate list is used.

**Saving one period when `r=1`.** Here `R=2e+1`. After the Euler prefix of `mD+1` samples we need a tail of length at most `R`. Section 4 already suffices except when a centre has exactly one mismatch and there are two exhausted leaves. Indeed with three leaves the centre cost is at least three, and two candidates alone need at most `R` comparisons. For `R=3, 5≤D≤9`, the finite check in Section 5 additionally tests this assertion for all prefix error sets of weight at most two and all triples containing consecutive tour edges. This covers every possible prefix, since one substitution must invert consecutive comparisons to attain weight three with one calibration change. The `mixed_check` counts in the audit distinguish the exceptional list shape from the remaining cases.

Let the centre's comparison mismatch be edge `ij`. Its two exhausted leaves are the single-vertex flips at `i` and `j`, up to complement. To see this, each leaf differs from the centre by a singleton cut since their combined cost is only `R+1`. Both cuts must contain the mismatch to attain that distance. Each exhausted leaf has spent the entire effective budget `R` in the prefix, so it predicts every future bit without uncertainty.

Subtract the centre's label at each queried phase, and normalize the last prefix bit to zero by a common complement. The resulting prefix is `1^h 0^g` for positive run lengths `h,g`. Binary strings below denote concatenation, and a power repeats a string. A leaf for vertex `i` predicts the normalized future bit `[v=i] XOR [end=i]`, where `end` is the final prefix phase. Either bit can therefore be requested from a specified leaf by choice of the next phase.

Force the two leaves, if true, to produce different prescribed tails of length `R`.

- For `h≥2` use `(10)^e 1` and `011 (01)^(e−1)`. Ask any query that separates the two predictions on their first bit, assigning the patterns accordingly. Once one leaf is eliminated, select each subsequent phase to make the remaining leaf predict the next required bit.
- For `h=1` use `(10)^e 1` and `110 (01)^(e−1)`. The mismatch was the first edge and the tour ends where it started. Asking its other endpoint gives prediction one from both leaves. Separate them at the second bit and continue as above. Here `g≥2`.

Any departure from both patterns leaves only the centre. Conversely a complete prescribed tail rules out the centre. For a word let `F` be the running count of ones minus zeros, including the initial zero. Over prefix plus tail, its maximum is at most `h` and its minimum at least `1−g`. Indeed the tail alone has running difference in `[0,1]`, `[−1,1]` or `[0,2]` respectively, starting from the prefix's final difference `h−g`. There are `h+e+1` ones and `g+e` zeros. The minimum disagreements with a one-then-zero step are `h+e+1−max F`. With a zero-then-one step they are `g+e+min F`. Both are at least `e+1`, including constant fits. Hence the matching leaf is correct. This attains the lower bound.

In the [replayed examples](switch-probe-results/walk-audit.json), 16 phases with one change and one substitution take 36 periods on a worst-case branch. Two changes, one substitution and two flagged losses take 54. The test suite includes all placements of at most one change and one substitution through the deadline for a selected two-phase action at each size from five to ten. A separate raw-response minimax search for empty and singleton actions with one substitution checks deadlines 14, 16 and 18 for one switch at sizes 5, 6 and 7, and 25 and 28 for two and three switches respectively at size 7. Each game checks that one sample less is insufficient.

## 8. Relation to existing work and reproduction

[Butler, Mao and Graham](https://mathweb.ucsd.edu/~ronspubs/10_04_liar.pdf) use comparison graphs, adversarial lies, degree arguments and cycle checks for majority queries. The present problem asks for the entire sparse support, requires successive edges to form a walk and charges the first sample. The degree parity and final ambiguous comparison are central to the exact constants. [Restricted edge connectivity](https://www.sciencedirect.com/science/article/pii/S0012365X04003735) studies cuts excluding isolated vertices. We prove the needed bounds directly because these designs have short cycles. The mismatch objective is related to the [frustration index of signed networks](https://onlinelibrary.wiley.com/doi/full/10.1002/net.21907). These connections do not establish priority for the theorem.

```sh
python -m run_multi_switch --verify
python -m unittest test_multi_switch
python -m run_multi_switch --output reproduced-walk.json
python -m run_multi_switch --verify --output reproduced-walk.json
```

For a separate process, `python -m switch_session adaptive --size 16 --sparsity 2 --switches 3` uses the [instrument protocol](BOUNDED-SWITCH-PAPER.md#6-interface-for-a-separate-instrument). This study uses synthetic Python experiments. No independent physical calibration trace or native IC implementation of the multi-switch controller has been validated. Recovering the residual still cannot distinguish two downstream causes that implement the same action.

## 9. First identifying prefix

The deadline is a worst-case guarantee. A particular run may identify the action sooner. Use `python -m switch_session adaptive --size 16 --sparsity 3 --switches 4 --early-stop` with the instrument protocol. The optional [monitor](prefix_supports.py) tracks sets of supports for each combination of current calibration bit, changes used and substitutions used. Initially both levels are possible for all supports. On each surviving receipt, try keeping or changing the level, then charge a substitution if the predicted bit disagrees. Merge equal states by set union. Erased samples consume the shared erasure allowance and need no level update, since a trajectory on surviving periods extends through gaps by holding its level. Induction gives exactly the feasible supports at each prefix. An empty union rejects the history. A singleton determines the answer. Two remaining supports can each produce a valid completion, so an earlier exact decision on that history is impossible.

The monitor enumerates all supports and defaults to a limit of 100,000. It is disabled unless requested. For a fixed-order session the option makes the stopping time adaptive even though the query order stays fixed. A premature stop can hide later violations of the model. Retain full acquisition for model audits.

In [archive order](switch-probe-results/walk-audit.json), the ten full lengths are `34, 37, 52, 199, 54, 36, 28, 28, 91, 91`. The earliest identifying lengths are `22, 37, 33, 194, 35, 35, 28, 28, 91, 91`. These are selected synthetic fixtures. The last four form two pairs with identical histories until the last receipt. The [independent check](test_prefix_supports.py) enumerates supports and substitution positions directly, then counts calibration changes on the resulting residual. It verifies ambiguity one sample earlier and uniqueness at each stated stop. Run `python -m unittest test_prefix_supports`.
