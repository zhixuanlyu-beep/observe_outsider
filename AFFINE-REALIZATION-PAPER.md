# Exact passive state complexity with a supplied clock

## Abstract

A passive observer receives a finite trace of a supplied clock and binary receipts. We characterize the minimum charged state of an affine circuit reproducing that trace. With full access to a cyclic clock state, the minimum is the shortest common recurrence order after filtering by the clock polynomial. With phase taps, a closed-form cost depends on visible and requested phases and on how the observation window clips their gaps. We derive a pseudo-polynomial optimizer for arbitrary weighted tap budgets, including finite windows that reverse the settled optimum, and prove weak NP-completeness for sparse binary input. With an alternating clock, a periodic single pulse requires `q−2` affine state bits at its first occurrence. For odd `q`, the requirement rises to `q−1` one frame before the next pulse. For `q=2^m`, Boolean updates with the same alternating clock require exactly `m−1` bits once the first pulse is visible. For one aligned requested phase, the Hamming distance to the below-threshold affine class is the number of completed periods, even if visible tap records can change. We replay interaction-combinator witnesses under separate cell costs.

## 1. Model and costs

Time starts at `t=0`. The observer receives a fixed finite prefix of `y_t ∈ GF(2)^p` and knows the supplied clock. A known clock state `u_t ∈ GF(2)^d` follows `u_{t+1}=G u_t`, with `d≥1`. We require `u_0,…,u_{d−1}` to form a basis. This makes `u_0` a cyclic vector for `G`, whether or not the clock trajectory is periodic. Constants may be included in `u_t`. For the alternating binary clock `k_t`, use `u_t=(1,k_t)` with either initial phase, so `d=2`.

An affine candidate may use constant matrices in `x_{t+1}=A x_t+B u_t` and `y_t=C x_t+D u_t`, and any `x_0`. We charge `n=dim(x_t)` bits of evolving state. Clock state is supplied to both candidate classes. A constant or clock combiner and its IC implementation can still incur cells. The Boolean comparison allows arbitrary fixed Boolean functions of the same state and clock. The model permits clock feedthrough to the output and clock coupling to each next-state coordinate. Their availability is needed for the synthesis theorem.

For IC experiments we also measure initial cells in a specific finite unrolling. A state bit initially uses three cells. The frozen lowering uses an eight-cell selector per update, including identity updates. The three receipt selectors and four readouts cost 40 cells per frame. Clock, combinational logic, copies and discards are counted in the graph. Direct identity wiring changes this cost model. The IC formalism itself is the three-symbol, six-rule system of Lafont. [Lafont, *Interaction Combinators* (1997)](https://doi.org/10.1006/inco.1997.2643)

## 2. Exact finite realization

Let `P(X)=X^d+Σ_{i<d} p_i X^i` be the minimal polynomial of the supplied clock state. Let `E` shift forward by one frame and `z=P(E)y` be defined wherever the full window lies inside the prefix. A common recurrence of order `n` means `z_{t+n}=Σ_{i<n} a_i z_{t+i}` at every available `t`, with one coefficient vector for all receipt channels. Order zero means the transformed prefix is all zero, including the empty prefix.

**Theorem 1.** The minimum charged affine state equals the shortest common recurrence order of `z`.

**Lower bound.** Write `w=P(E)x`. Since `P(E)u=0`, the state equations imply `w_{t+1}=A w_t` and `z_t=C w_t`. Cayley–Hamilton supplies a common recurrence of order at most the charged state dimension. This reasoning permits arbitrary feedback among the affine state bits and arbitrary initial states.

**Upper bound.** Given a common recurrence of order `n>0`, take a companion operator `A` with `A e_i=e_{i+1}` for `0≤i<n−1` and `A e_{n−1}=Σ a_i e_i`, and put `v=e_0`. Choose `C e_i=z_i`; the recurrence gives `C A^t v=z_t` on the transformed prefix. Start `x_0=0` and choose `B` to annihilate `u_0,…,u_{d−2}` and map `u_{d−1}` to `v`. The clock basis ensures that this `B` exists. Then `x_0,…,x_{d−1}=0` and `x_d=v`, hence `w_0=v`. Choose `D` to realize the first `d` receipts from their clock vectors. When the prefix is shorter, only the clock vectors present in the prefix constrain `D`. The synthesized sequence agrees initially and has the same transformed prefix. Since `P` is monic, the first `d` outputs and the transformed prefix determine all remaining outputs by forward substitution. The same construction uses `B=0`, `C=0` and no charged state when `n=0`.

For the alternating clock over GF(2), `P(X)=X²+1`. After normalizing the first clock bit to zero, the construction uses zero initial state and `x_{t+1}=A x_t+v k_t`, with two feedthrough coefficients per receipt to set the first two outputs. The fixed transition and the initial state can be serialized as bit masks. The implementation solves a GF(2) linear system for candidate recurrence orders, whose feasibility is monotone because shifting a valid order-`n` relation yields a valid order-`n+1` relation. An infeasibility witness at order `n−1` lists equations that XOR to `0=1`. The verifier checks that contradiction and replays the order-`n` circuit.

For a joint recurrence, taking the maximum of the scalar recurrence orders can underestimate the minimum. For instance, `z^0=(1,1,1,1,1)` and `z^1=(1,0,0,0,0)` each have order one. Their first transition respectively requires coefficient one and zero. Their common order is two. Starting the receipts at zero for their first two frames and setting `y_{t+2}=y_t+z_t` realizes this counterexample as a passive trace.

### 2.1. Charging for hidden clock coordinates

**Proposition.** Suppose the circuit can read only a fixed rank-`r` projection `H u_t` of the supplied `d`-dimensional clock. If constants are freely available, include them in the visible signal space. For every receipt prefix the restricted minimum lies between the full-clock minimum and that minimum plus `d−r`. For prefixes of length at least `d`, there are receipts attaining this entire gap.

**Proof.** Full clock access can reproduce the visible projection. For the upper bound, choose a linear map `K` with `d−r` rows so that the rows of `H` and `K` together span the clock coordinate space. Store `K u_t`, initialized at `K u_0`, and reconstruct `u_t` from it and `H u_t`. The storage updates as `K G u_t`. Its reconstruction also supplies the original state transition and receipts. For sharpness choose `y_t=K u_t`. Zero evolving bits suffice with the full clock. Across the first `d` frames, the matrix whose columns are the joint observations `(H u_t,y_t)` has rank `d`. With restricted access, the same columns are linear images of joint visible clock and charged state columns. Their rank is at most `r+n`, giving `n≥d−r`.

For example, a visible scalar phase signal repeating `001` and a receipt repeating `100` are both annihilated by `X³+1`. A complete cyclic three-coordinate clock can produce the receipt without charged state. The scalar signal, even with a constant, cannot distinguish its two zero positions. A one-bit register storing the previous scalar value realizes the receipt, attaining the one-bit access gap when the constant is included among the visible signals.

### 2.2. Exact state from an arbitrary visible prefix

For prescribed visible input words `v_t` and receipt words `y_t`, form a data matrix with columns indexed by `t=0,…,T−k−1`. Column `t` consists of `v_t,…,v_{t+k},y_t,…,y_{t+k}`. Write `δ_k` for the rank gained by appending the last receipt block `y_{t+k}` to the other rows. All ranks are over GF(2). Include the empty data matrix at depth `T`, which gives `δ_T=0` even for a trace with no visible input. The minimum charged state is `Σ_k δ_k`. This is the finite-field form of the data-Hankel rank-increment characterization. [Camlibel and Rapisarda, Theorems 6–8](https://arxiv.org/html/2405.18962v1#S4.SS4)

For the lower bound, in any explaining realization the new receipt block is `C A^k x_t` plus known linear combinations of the input blocks. The earlier receipt rows, together with the input rows, already span the observations of every direction in the row space generated by `C,…,C A^{k−1}`. The additional rank `δ_k` is therefore at most the rank gain from `C A^k` in that observability matrix. These gains sum to at most the charged state dimension.

For a matching construction, consider the subspace of coefficients `a` for which `a y_{t+k}` lies in the span of earlier receipt blocks and the input blocks through `v_{t+k}`. Its dimension is `p−δ_k`, and these coefficient spaces are nested because a relation at depth `k` can shift by one frame. Extend a basis of leading coefficients at every depth. Each new row at depth `h` gives a relation `Σ_{j=0}^h f_j(t+j)=0`, where each `f_j` is a fixed linear combination of the current input and receipt. Attach `h` states to it, updated by `x_1(t+1)=f_0(t)` and `x_j(t+1)=x_{j−1}(t)+f_{j−1}(t)` for `j>1`. Initialize `x_j(0)=Σ_{l=j}^h f_l(l−j)` from the prefix. The updates and observed relation yield `x_h(t)=f_h(t)` on the prefix. A depth-zero relation supplies `f_0(t)=0` directly. Since the leading receipt coefficients form a basis, the last stages and the current input determine the receipts first. Substituting those receipts into the chain updates gives a fixed affine circuit that uses only visible inputs after initialization. The chain lengths sum to `Σ_k δ_k`. This argument also covers depth `T`: its relation is vacuous and the initialization uses only frames `0,…,T−1`.

### 2.3. Closed-form phase costs and tap placement

Let the clock have period `q`. A phase tap at `s` supplies the bit `1[t mod q=s]`. Let `S` be the visible tap phases and `R` the independent receipt channels requested at phases in a nonempty set `R`. The circuit may also receive a constant one, indicated by `c∈{0,1}`. The observer's time origin is fixed, so phase labels are relative to the first frame.

**Theorem 5.** At every depth `k`, set `L=min(q,T−k)` and let `B_k` contain the residues `s−j` for `s∈S, 0≤j≤k` and `r−j` for `r∈R, 0≤j<k`, modulo `q`. Put `C_k=B_k ∪ {r−k:r∈R}` with the same convention. If `b_k` and `c_k` count the elements of `B_k` and `C_k` in residues `0,…,L−1`, then

`δ_k = c_k − b_k − c · 1[b_k<L and c_k=L]`.

The rows for distinct active residues have disjoint nonempty supports in the `T−k` data columns, so they are independent. The constant row contributes one dimension exactly when a residue with a nonempty support is absent from those rows. The formula follows by comparing the ranks before and after appending the final receipt block. Summing the increments gives the exact finite-prefix cost.

For `T≥2q−1`, write `g(r)` for the backward distance from phase `r` to the preceding phase in the circular set `S∪R`, with a sole event a distance `q` from itself. Put `G=max_{r∈S∪R} g(r)`. The minimum becomes

`Σ_{r∈R\S} g(r) − c · 1[there exists r∈R\S with g(r)=G]`.

For `0≤k<q`, all residues occur among the columns. A new row for a hidden receipt `r` is independent of the older residue rows until `k` reaches the preceding event, so it contributes at exactly `g(r)` depths before the constant is included. The first depth at which `C_k` covers the whole circle is `G−1`. At this depth, `B_k` lacks a residue exactly when a gap of length `G` ends at a hidden receipt, since the final backward step from that endpoint is available only through a new receipt row. This is the only depth where the constant can reduce the rank gain. At depth `q` every final receipt row already repeats an earlier one.

**Corollary.** When a budget permits exposing `b` taps at phases in the requested set `R`, some optimum selects the `b` endpoints with largest preceding gaps. Without a constant the objective is the sum of gaps ending at hidden receipts. A free constant can reduce this sum by one when a longest gap remains hidden. If exposing the largest gaps already earns that reduction, no alternative can improve the sum. Otherwise a change that hides a longest gap increases the integer sum by at least one, unless all receipts are already exposed and there is no competing subset of that size.

**One-period settling criterion.** A single `q`-frame block has the settled state cost whenever its last frame has a visible or requested pulse. Rotate phase labels so this event is at phase `q−1`. At depth `k<q`, a `q`-frame record retains residues below `q−k`. Every omitted residue `a≥q−k` already lies in `B_k`, since it is reached by shifting the last event by `q−1−a≤k−1`. Thus truncating the residues removes the same number of residue rows from each rank and preserves the condition that all retained residues are covered. The constant correction is also unchanged. Summing the unchanged increments gives the settled cost.

Two 31-frame histories with period 16 and the same receipt phase 3 require one bit with the tap at phase 2 and fourteen bits with the tap at phase 4. Each circuit can read one phase tap and a constant. The phase location changes the minimum even though the number of channels is fixed. With receipt phases `{1,5,13}` and one exposed receipt, choosing phase 13 attains eight bits, whereas exposing phase 1 requires eleven. Native reductions preserve the matched passive receipts and account for phase-tape constants separately. The alternating boundary clock is a readout channel in these four comparisons. The synthesized transitions use only the supplied phase tape and constant. [Phase certificates](visible-realization-results/certificates.json)

### 2.4. Weighted tap budgets and the value of a second tap

Suppose any specified set of candidate phases is eligible, including phases outside `R`, and each tap has a nonnegative integer acquisition price. Choose a subset of total price at most `B` to minimize the phase-state cost over a specified observation window or in the settled regime. The acquisition budget and initial IC cells are separate resources.

**Finite clipped-gap formula.** For each event phase `r∈S∪R`, write `g(r)` for its preceding cyclic gap and let `h(r)` be the longest effective gap ending at an observed occurrence of `r`. If the last observed occurrence is at frame `t`, then `h(r)=min(g(r),t+1)`, and `h(r)=0` if the phase is absent. Let `L` be the longest observed run of frames with no event of any kind, including runs at the beginning and end. The finite minimum is

`Σ_{r∈R\S} h(r) − c · 1[there exists r∈R\S with h(r)=L+1]`.

For the base term, a hidden receipt row at phase `r` is new at depth `k` when `k<g(r)` and the record contains an occurrence of that receipt at index at least `k`. These conditions express absence from `B_k` and presence among the retained residues in Theorem 5. Their count is `h(r)`. For the correction, `C_k` first covers every retained residue at depth `L`, since every available window of `L+1` frames contains an event. The constant saves a bit at that depth exactly when a window of length `L+1` has only a final hidden receipt. This corresponds to an observed gap of effective length `L+1` ending at a hidden receipt. If no events are observed then `L=T` and the condition is false.

**Theorem 7.** Weighted tap placement has an exact pseudo-polynomial algorithm for arbitrary finite windows and for the settled objective. The sparse binary-encoded decision problem is weakly NP-complete whether or not a constant is supplied.

**Proof of the algorithm.** Partition the circle into the original receipt intervals `(previous receipt, next receipt]`. Selected taps inside an interval subdivide it into gaps ending at visible taps and a final tail ending at the next receipt. The tail is zero if that endpoint is tapped. In a finite window the tail contributes `h(r)` at its receipt endpoint. For each edge between consecutive events, the largest silent contribution is either the run before its last observed right endpoint or the run cut short by the end of the record. The second length is found by intersecting the gap leading to the first right endpoint at or after `T` with the observation window. Both quantities depend only on the two endpoints and are computed arithmetically, without listing frames. This gives the effective maximum gap for each edge as one plus its largest silent contribution. In the settled case both effective lengths are simply the full gap length.

First minimize the sum of tails without a gap constraint. To account for the one-bit correction, enumerate a positive candidate `G` from the possible effective tails. Require every edge's effective maximum gap to be at most `G` and at least one hidden receipt's effective tail to equal `G`. For a fixed last tap in an interval, its tail contribution and the equality to `G` are fixed. The cheapest admissible path to that tap is a shortest path from the previous receipt in an acyclic graph of candidate taps in phase order. A path may move to a later tap only across an admissible gap, paying that tap's price. Selecting no tap is allowed if the whole interval fits. For each interval keep one cheapest path for each possible last tap. Merge the independent interval options under the price budget with a multiple-choice dynamic program, recording whether any hidden tail equals `G`. Only marked outcomes qualify for subtracting one. Every corrected design appears in the pass corresponding to its largest effective gap. The unrestricted pass covers the base objective, so the best of these passes is exact.

There are at most `m+p` distinct positive tails for `m` eligible taps and `p` receipts. Each pass constructs local paths in quadratic time in `m`, plus work to visit the intervals. The merge can discard any label dominated in price and accumulated tail length within the same mark. Since those lengths sum to at most `q`, each mark has at most `min(B+1,q+1)` retained labels. With arithmetic on the supplied integers this gives a pseudo-polynomial bound, with no loop over the numerical period when the budget and phase lists are small. In particular, equal tap prices and a tap-count budget permit polynomial time even when the period is encoded in binary.

**Proof of hardness.** Take a positive-integer subset-sum instance with items `a_i` and target `b≤Σ a_i`. Place receipts so their preceding cyclic gaps are `2a_i`. Allow taps only at those receipt phases, charge price `a_i` to expose phase `i`, and set budget `b` and desired state threshold `q−2b`. Exposing a subset of total price `w` leaves base state `q−2w`. If `w=b` it reaches the threshold. If `w≤b−1`, the base exceeds the threshold by at least two, so even a constant correction of one cannot meet it. The period, phases and finite horizon `2q−1` require only their binary encodings. The verifier can price any selected subset by sorting its phases and applying the gap formula, giving membership in NP. The pseudo-polynomial algorithm and the reduction give the stated weak NP-completeness. [Karp, *Reducibility Among Combinatorial Problems*, problem 18](https://www2.seas.gwu.edu/~simhaweb/champalg/tsp/papers/KarpOriginal.pdf)

The largest-gap rule fails with unequal prices. With period 16, receipt phases `{0,5,10}`, prices `4,3,3`, and budget six, taking phase zero first leaves ten state bits. Taking phases 5 and 10 leaves five with a constant. Even within one original receipt interval, a second tap can be worthwhile. With period 10, receipt phases `{0,6}` and unit-price taps at 3 and 6, selecting just phase 6 leaves a gap of six ending visibly and a hidden gap of four. Selecting both divides the visible gap into two gaps of three. The base stays four, but the hidden gap is now longest, so a constant saves one bit. This second example also separates state from compiled cells. The state-optimal witness without a constant used four bits and 1,707 initial cells, whereas the witness with a constant and both taps used three bits and 3,769 cells. The cell counts apply to the observed compiled witnesses. [Weighted-design certificates](tap-design-results/certificates.json)

The acquisition optimum can reverse when the finite window does not meet the settling condition. With period five, requested phases `{0,1}`, one unit-price tap at phase 1 or 3, and no constant, the settled state costs are four and three bits, respectively. On the first five frames starting at phase zero, phase 1 costs one bit and phase 3 costs two. The window ends at phase 4, which has neither a requested nor a supplied pulse. [Finite-window check](tap-design-results/verification.json)

## 3. Exact state profiles for periodic pulses

For `q≥3`, let the first receipt be 1 exactly on frames `q,2q,…`, using one-based frame numbering here and below. Other receipts are zero. For arbitrarily long histories the pulse's annihilator is `X^q+1`. Indeed, the first `q` cyclic shifts have disjoint supports modulo `q`, so no shorter polynomial annihilates the sequence. Consequently the transformed sequence has shortest annihilator `(X^q+1)/gcd(X^q+1,X²+1)`. The degree is `q−2` for even `q` and `q−1` for odd `q`.

**Theorem 2.** Let `T` be the prefix length. The exact minimum is zero for `T<q`. For even `q` it is `q−2` for all `T≥q`. For odd `q` it is `q−2` for `q≤T≤2q−2` and `q−1` for `T≥2q−1`.

**Proof.** Before the first pulse the receipts are all zero. At frame `q` the first nonzero difference is at zero-based index `q−3`. Every recurrence of order at most `q−3` would force that term to be zero, giving the lower bound `n=q−2`. For even `q`, the infinite annihilator gives the matching upper bound. For odd `q`, consider an order-`n` recurrence with unknown coefficients. The first `n` transformed entries are `0,…,0,1`. In the first `n` recurrence equations, the coefficient of the newly introduced unknown is 1, so successive equations solve for the coefficients from highest index to lowest. This gives a fit for any difference length at most `2n`, or `T≤2q−2`.

At `T=2q−1` the transformed sequence of length `2n+1` has ones just at indices `n−1` and `n+1`. Write `a_j` for the coefficient of `X^j` in a monic purported order-`n` recurrence and set coefficients outside `[0,n]` to zero. The equations for start indices `0,…,n` require `a_j=a_{j−2}` for `j=n+1,…,1`. Since `n` is odd, this forces `a_n=a_1=a_{-1}=0`, contradicting monicity. The infinite annihilator has degree `n+1` and attains the new lower bound. Thus a quiet frame can raise the minimum even before a second pulse is present.

**Theorem 3.** Under arbitrary fixed Boolean logic and the same alternating clock, a `q=2^m` pulse needs exactly `m−1` charged bits once `T≥q`.

**Proof.** The joint state consisting of charged bits and clock phase must visit `q` distinct configurations up through the first pulse. If two configurations repeated, determinism would shift the first pulse to an earlier frame. Thus `2^{n+1}≥q`. The witness stores `floor(t/2) mod 2^{m−1}`, incrementing when the supplied clock bit is 1. It emits a pulse when that bit and all stored bits are 1. This uses `m−1` charged bits and works for the entire periodic history. It can drive the ordinary local input of port 0 using AND and XOR.

## 4. Exact distance below the affine threshold

**Theorem 4.** With the clock trusted, the minimum Hamming distance from a `T`-frame pulse trace of period `q` to traces from affine circuits with at most `n<q−2` charged bits is exactly `floor(T/q)`.

**Proof.** Partition the complete part of the trace into disjoint `q`-frame blocks. Each block starts quiet and ends in its first pulse. The `q−2` lower bound applies from the actual candidate state at each block boundary, with either clock phase. Every block therefore has at least one receipt mismatch. The zero-state all-zero receipt circuit attains one mismatch per complete block and none in the remaining incomplete block.

If the observer may see at most `e` bit errors under either hypothesis, the pulse trace and the below-threshold affine class have disjoint radius-`e` Hamming neighborhoods exactly when `⌊T/q⌋>2e`. When `⌊T/q⌋≤2e`, split the differing pulses between the two error budgets to obtain a common reported word. This is a model-class exclusion result. The Boolean local counter has zero distance to the same pulse trace.

### 4.1. Joint errors in phase taps and receipts

Fix `q≥2` and let frame zero have phase zero. The visible input tape has one channel per phase in `S`, and the sole requested receipt is a pulse at phase `q−1`. An optional affine constant is trusted. A candidate of state cap `n` may choose **any** binary input tape on the same channels. The distance counts all bit disagreements with the reference across inputs and receipt. This allows competitors whose actual tap signals differ from the nominal phase tape, including competitors that alter their subsequent dynamics through those inputs.

**Theorem 6.** The settled clean phase cost `N` from Theorem 5 is already attained on the first `q` frames. The minimum joint Hamming distance from a prefix of length `T` to the class with cap `n<N` is `⌊T/q⌋`. With cap `n≥N` the distance is zero. For `n<N`, radius-`e` neighborhoods are disjoint exactly when `⌊T/q⌋>2e`.

**Proof.** By the settling criterion, every complete `q`-frame block reaches the same state requirement `N`. A smaller model must disagree in at least one coordinate of each block even if its starting state in that block is arbitrary. The zero-state, zero-output candidate can keep every input unchanged and disagree exactly at the receipt pulses. Theorem 5 realizes every prefix with at most the settled cost `N`, since a full-length realization on `max(T,2q−1)` frames can be truncated. Finally, distinct binary words at distance `h` have overlapping radius-`e` Hamming balls exactly when `h≤2e`.

The block argument also lower-bounds the joint distance by one edit per complete period for a multi-receipt trace with a final-frame event, when the cap is below its settled cost. The matching upper bound used here relies on the single pulse per period.

The alignment condition matters. In a crop with `P≥1` receipt pulses, the disjoint full blocks ending at those pulses certify a distance of at least `P−1` for `n<N`, or `P` if a full block ending at the first pulse lies inside the crop. The zero-output competitor gives distance at most `P`. Both bounds can differ. For period four with only phase zero visible and a free constant, the settled requirement for a phase-three pulse is two bits. A four-frame crop starting at phase three has one receipt pulse on its first frame. A single bit initialized to one and thereafter set to zero reproduces that crop with unchanged tap signals, giving distance zero.

With the receipt trusted and only tap bits changeable, there is a different threshold even at state cap zero. For a pulse-containing prefix with a hidden requested phase and a nonempty `S`, put `p=⌊T/q⌋` and let `a_s` count the nominal ones on tap `s`. Without a constant the exact number of input changes is `p+min_s a_s`. With a constant it is the minimum of that quantity and `T−p−Σ_s a_s`. A linear memoryless map must choose a nonempty set of tap coefficients to enable the target pulse. It needs one edit at each target pulse and one at each nominal pulse on a chosen tap. Choosing a single least-frequent tap attains the minimum. With bias one, absent phases already return one, so each non-target absent phase needs an edit. Setting every tap coefficient to one avoids all other changes and attains that second cost. If there are no taps and the receipt contains a pulse, input-only correction is impossible at state cap zero. If the requested phase is visible or there are no pulses in the prefix, zero changes suffice.

In the 40-frame native example with `q=8` and a tap at phase zero, the clean minimum is six state bits. A zero-state candidate that suppresses the receipt differs by five receipt bits. The best zero-state candidate that keeps the receipt exactly requires ten tap changes. At error budget three there is a word within three edits of the clean trace and two edits of the suppressed trace. At budget two the neighborhoods are disjoint. The alternating clock on the native boundary marks frames. The fitted circuits receive the phase tape and constant as their inputs. [Joint-error certificates](phase-noise-results/certificates.json)

## 5. Relation to prior work and evidential scope

Synthesis of the shortest scalar recurrence of a finite sequence is classical. Synthesis of a shortest common recurrence for multiple sequences is also established. Our recurrence solver uses elimination to emit a directly checkable lower certificate. The claim here concerns the exact equivalence after transforming receipts with a supplied, freely readable clock state, its finite even/odd pulse thresholds, and the model-matched IC comparison. [Massey, *Shift-Register Synthesis and BCH Decoding* (1969)](https://doi.org/10.1109/TIT.1969.1054260) · [Feng and Tzeng, *A Generalization of the Berlekamp–Massey Algorithm for Multisequence Shift-Register Synthesis* (1991)](https://doi.org/10.1109/18.133246)

Exact modeling from input-output trajectories is an established subject in behavioral systems theory. Camlibel and Rapisarda give a minimum-state explaining system for finite data (Theorems 7–8) and conditions for unique identification (Theorem 9). Section 2.2 uses their rank increments over GF(2). Our clock-specific results are the reduction to a single common recurrence when the entire cyclic clock state is visible, the evaluation of the increments for selected phase taps, the optimal tap budget within the requested phases, and the pulse profiles and native comparisons. These address realization of a specified trajectory with fixed transition matrices. Realization of a periodically time-varying behavior from its lifted model is a distinct problem. [Willems, *From Time Series to Linear System, Part II* (1986)](https://doi.org/10.1016/0005-1098(86)90005-1) · [Camlibel and Rapisarda, *Beyond the Fundamental Lemma*](https://arxiv.org/abs/2405.18962) · [*A Low-Dimensional Realization Algorithm for Periodic Input/Output Behavioral Systems*](https://doi.org/10.1002/mma.9266)

The distance calculation addresses finite receipt prefixes, with a fixed trusted input and competitors allowed arbitrary transients, period and initial state. Stamp and Martin introduced a related error-complexity measure for periodic sequences. Their one-error example includes a single marked position in a period, which can be erased to obtain the all-zero word. Here the exact distance counts every complete block of a finite observation. [Stamp and Martin, *An Algorithm for the k-error Linear Complexity of Binary Sequences with Period 2ⁿ* (1993)](https://www.cs.sjsu.edu/~stamp/cv/papers/k-error.html)

The joint-tape result belongs to the setting in which both recorded inputs and recorded outputs may be inaccurate. Markovsky studies approximation to a class of bounded-complexity linear time-invariant models with a weighted Euclidean discrepancy. Our exact distance uses binary Hamming discrepancy, a fixed partition into phase taps and receipts, and the aligned single-pulse family. [Markovsky, *A Software Package for System Identification in the Behavioral Setting*](https://imarkovs.github.io/publications/ident.pdf)

A companion study changes the interface from passive receipts to a trusted input clamp. It gives separate resource bounds for how many clock phases must be clamped and how many parity bits must be read to distinguish sparse post-law actions from an unknown contextual calibration. It also gives a downstream endogenous counterexample where the intervention cannot determine physical provenance. [Active phase-identification study](PHASE-INTERVENTION-PAPER.md)

A large gap between required affine and Boolean state is compatible with identical passive traces from an external and a local Boolean circuit. Initial IC cells are a separate resource. Under the stated frozen compiler the original external counter reaches the 20% cell-savings bound at the prescribed first and repeated pulse windows for `m=4,5,6`. Under direct identity wiring, three `T`-bit shift rings reproduce any `T`-frame passive history in `58T−6` cells, with common external cost at least `48T−5`. Consequently the maximal total-cell savings of an external witness in that comparison are below 18%. These compiler statements pertain to the measured interface, unrolling and common I/O allocations. [Native cost comparison](SCALE-SEPARATION-REPORT.md)

## 6. Reproduction

Python 3.10 or later and the standard library suffice. From the repository root run:

```sh
python -m run_scale_separation
python -m verify_scale_separation
python -m run_affine_realization
python -m run_affine_realization --verify
python -m run_visible_realization
python -m run_visible_realization --verify
python -m run_phase_noise
python -m run_phase_noise --verify
python -m run_tap_design
python -m run_tap_design --verify
```

The compact realization archive contains minimum-state certificates for 15 pulse prefixes and native IC reductions for both affine and Boolean witnesses for the five repeated-pulse windows. The verifier checks each certificate's finite recurrence obstruction, native boundary outputs and resource totals. The generation run also exhausts all 256 scalar eight-frame words against direct enumeration up to two charged state bits, checks certificates for 4,096 two-channel six-frame words and 148 other clock histories, checks the pulse profiles for periods 3 through 16, and evaluates small exact Hamming distances independently by enumeration. [Certificates](affine-realization-results/certificates.json) · [Native traces](affine-realization-results/worlds.jsonl.gz) · [Run record](affine-realization-results/verification.json)

| Period `q` | Frames | Exact affine bits | Affine witness cells | Exact Boolean bits | Boolean witness cells |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 8 | 2 | 644 | 1 | 546 |
| 8 | 16 | 6 | 2,172 | 2 | 1,384 |
| 16 | 32 | 14 | 7,916 | 3 | 3,358 |
| 32 | 64 | 30 | 30,156 | 4 | 7,892 |
| 64 | 128 | 62 | 117,644 | 5 | 18,122 |

The table shows measured cells of the particular state-optimal witnesses. The realization theorem minimizes charged state, and the frozen compiler lower bounds cell counts separately. Each Boolean witness uses the existing public clock as its low bit and connects its last carry to the ordinary local input. [Native ledgers](affine-realization-results/certificates.json)

The phase-tap experiment checks 8,192 input-output histories against direct enumeration of state matrices through two bits, 10,668 settled phase pairs, 882 tap budgets and 808 finite phase histories. Four native witnesses have independently replayed reductions. Their visible-input allocations are 186 cells per circuit for the 31-frame tap and constant.

| Receipt phases | Visible tap | Exact state bits | Witness cells |
| --- | ---: | ---: | ---: |
| `{3}` | 2 | 1 | 2,038 |
| `{3}` | 4 | 14 | 10,550 |
| `{1,5,13}` | 13 | 8 | 3,744 |
| `{1,5,13}` | 1 | 11 | 9,816 |

[Phase-tap audit](visible-realization-results/verification.json) · [Native reductions](visible-realization-results/worlds.jsonl.gz)

The joint-error run checks single-period thresholds and the multi-receipt settling criterion by rank elimination, then checks 310 joint-distance cases up to two state bits and 954 memoryless input-only cases by enumerating affine circuit matrices. For each matrix, a finite-state dynamic program optimizes over all candidate input tapes. Three native traces expose the tap and receipt wires and independently replay the clean and attaining alternatives. [Joint-error audit](phase-noise-results/verification.json) · [Native reductions](phase-noise-results/worlds.jsonl.gz)

The weighted-design run verifies 1,440 settled budgets and 1,440 finite-window budgets by subset enumeration, including 384 instances priced directly by finite Hankel ranks. It verifies 200 encodings of subset-sum decisions and uses a separate knapsack recurrence for one sparse instance of period 2,600,000,103,936. Six native witnesses replay the finite data with the optimized taps and ledger, including both sides of the finite-to-settled reversal. [Weighted-design audit](tap-design-results/verification.json) · [Native reductions](tap-design-results/worlds.jsonl.gz)
