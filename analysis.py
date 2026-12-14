"""Offline identifiability analysis for the outsider-observer experiment.

The analysis is deliberately independent of the interaction-net reducer.  It
defines the finite world family, the passive observation interface, and the
questions that the native observer is meant to answer.  ``experiment.py`` can
therefore compare the native report with this file without trusting the same
implementation twice.

Law indexing
------------
``World.law`` is an integer in ``0..3``.  The ordinary reply at condition
``k`` is bit ``k`` of that integer::

    reply(0) = law & 1
    reply(1) = (law >> 1) & 1

World semantics
---------------
All ordinary components use the same law.  If ``behavior_port`` is not -1,
that one reply is flipped exactly when the arriving condition equals
``trigger``.  ``external_target`` names the sole possible external aperture.
The flip is externally caused exactly when the anomaly port and the aperture
are the same port.  If they differ, the observed flip is attributed to an
endogenous component and the external aperture is silent.  An external target
of -1 denotes no external entity.

Moving the external target from the behavior port to a different port leaves
every passive record unchanged and changes the cause of the flip.

Observation modes
-----------------
``bound`` histories retain the ordered three-reply tuple.  ``anonymous``
histories retain only the number of one replies.  A history can additionally
carry verifier-owned aperture events.  The passive observer never receives
that optional channel.  When present, an aperture event is emitted only for
an externally caused flip, on its trigger frame, at the target port.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Hashable, Iterable, Optional, Sequence, Union


PORTS = (0, 1, 2)
CONDITIONS = (0, 1)
QUESTIONS = (
    "detection",
    "location",
    "attribution",
    "causal_attribution",
    "trigger",
)

Payload = Union[tuple[int, int, int], int]


@dataclass(frozen=True, order=True)
class World:
    """One hidden member of the finite experimental world family."""

    law: int
    trigger: int
    behavior_port: int
    external_target: int

    def __post_init__(self) -> None:
        if self.law not in range(4):
            raise ValueError(f"law must be in 0..3, got {self.law}")
        if self.trigger not in CONDITIONS:
            raise ValueError(f"trigger must be 0 or 1, got {self.trigger}")
        if self.behavior_port not in (-1,) + PORTS:
            raise ValueError(f"invalid behavior_port {self.behavior_port}")
        if self.external_target not in (-1,) + PORTS:
            raise ValueError(f"invalid external_target {self.external_target}")

    def ordinary_reply(self, condition: int) -> int:
        if condition not in CONDITIONS:
            raise ValueError(f"condition must be 0 or 1, got {condition}")
        return (self.law >> condition) & 1

    @property
    def active_external(self) -> bool:
        return (
            self.behavior_port >= 0
            and self.external_target == self.behavior_port
        )

    def payload(self, condition: int, source_binding: str = "bound") -> Payload:
        replies = [self.ordinary_reply(condition)] * 3
        if self.behavior_port >= 0 and condition == self.trigger:
            replies[self.behavior_port] ^= 1
        if source_binding == "bound":
            return tuple(replies)
        if source_binding == "anonymous":
            return sum(replies)
        raise ValueError(f"unknown source_binding {source_binding!r}")

    def aperture_event(self, condition: int) -> Optional[int]:
        if condition == self.trigger and self.active_external:
            return self.external_target
        return None

    def observe(
        self, condition: int, source_binding: str = "bound"
    ) -> tuple[Payload, Optional[int]]:
        return (
            self.payload(condition, source_binding),
            self.aperture_event(condition),
        )

    def history(
        self,
        conditions: Sequence[int],
        source_binding: str = "bound",
        record_provenance: bool = False,
    ) -> "LocalHistory":
        frames = []
        source_events = [] if record_provenance else None
        for condition in conditions:
            payload, event = self.observe(condition, source_binding)
            frames.append(LocalFrame(condition, payload))
            if source_events is not None:
                source_events.append(event)
        return LocalHistory(
            frames=tuple(frames),
            source_binding=source_binding,
            source_events=tuple(source_events) if source_events is not None else None,
        )


@dataclass(frozen=True)
class LocalFrame:
    condition: int
    payload: Payload

    def __post_init__(self) -> None:
        if self.condition not in CONDITIONS:
            raise ValueError(f"invalid condition {self.condition}")
        if isinstance(self.payload, int):
            if self.payload not in range(4):
                raise ValueError("anonymous count must be in 0..3")
            return
        if len(self.payload) != 3 or any(bit not in (0, 1) for bit in self.payload):
            raise ValueError(f"invalid reply tuple {self.payload!r}")


@dataclass(frozen=True)
class LocalHistory:
    frames: tuple[LocalFrame, ...]
    source_binding: str = "bound"
    source_events: Optional[tuple[Optional[int], ...]] = None

    def __post_init__(self) -> None:
        if self.source_binding not in ("bound", "anonymous"):
            raise ValueError(f"invalid source_binding {self.source_binding!r}")
        if self.source_binding == "bound" and any(
            not isinstance(frame.payload, tuple) for frame in self.frames
        ):
            raise ValueError("bound histories require three-reply tuples")
        if self.source_binding == "anonymous" and any(
            not isinstance(frame.payload, int) for frame in self.frames
        ):
            raise ValueError("anonymous histories require reply counts")
        if self.source_events is not None:
            if len(self.source_events) != len(self.frames):
                raise ValueError("source_events must have one entry per frame")
            if any(port not in (None,) + PORTS for port in self.source_events):
                raise ValueError("invalid aperture event port")

    def __len__(self) -> int:
        return len(self.frames)

    def prefix(self, length: int) -> "LocalHistory":
        if not 0 <= length <= len(self.frames):
            raise ValueError("prefix length outside history")
        events = None
        if self.source_events is not None:
            events = self.source_events[:length]
        return LocalHistory(
            frames=self.frames[:length],
            source_binding=self.source_binding,
            source_events=events,
        )


def iter_worlds() -> Iterable[World]:
    """Yield the complete frozen family in a stable order."""

    for law in range(4):
        for trigger in CONDITIONS:
            for behavior_port in (-1,) + PORTS:
                for external_target in (-1,) + PORTS:
                    yield World(law, trigger, behavior_port, external_target)


def family_predicate(name: str) -> Callable[[World], bool]:
    predicates: dict[str, Callable[[World], bool]] = {
        "all": lambda _world: True,
        "no_external": lambda world: world.external_target == -1,
        "exactly_one_external": lambda world: world.external_target >= 0,
        "active_external": lambda world: world.active_external,
        "silent_external": lambda world: (
            world.external_target >= 0
            and world.external_target != world.behavior_port
        ),
        "endogenous": lambda world: (
            world.external_target >= 0
            and world.behavior_port >= 0
            and world.external_target != world.behavior_port
        ),
        "no_anomaly": lambda world: world.behavior_port == -1,
    }
    try:
        return predicates[name]
    except KeyError as exc:
        raise ValueError(f"unknown world family {name!r}") from exc


def worlds_for_family(name: str = "all") -> tuple[World, ...]:
    predicate = family_predicate(name)
    return tuple(world for world in iter_worlds() if predicate(world))


def world_question_value(world: World, question: str) -> object:
    if question == "detection":
        return world.behavior_port >= 0
    if question == "location":
        return world.behavior_port
    if question == "attribution":
        return world.external_target
    if question == "causal_attribution":
        return world.active_external
    if question == "trigger":
        return world.trigger if world.behavior_port >= 0 else None
    raise ValueError(f"unknown question {question!r}")


def expected_record(
    world: World, condition: int, source_binding: str = "bound"
) -> Payload:
    """Return the passive record expected on one frame.

    This small adapter gives an independent verifier one public semantics
    function.  It intentionally accepts no schedule, label, or observer state.
    """

    return world.payload(condition, source_binding)


def expected_frame(
    world: World, condition: int, source_binding: str = "bound"
) -> LocalFrame:
    return LocalFrame(condition, expected_record(world, condition, source_binding))


def expected_aperture_event(world: World, condition: int) -> Optional[int]:
    return world.aperture_event(condition)


def history_matches(world: World, history: LocalHistory) -> bool:
    for index, frame in enumerate(history.frames):
        payload, event = world.observe(frame.condition, history.source_binding)
        if payload != frame.payload:
            return False
        if (
            history.source_events is not None
            and history.source_events[index] != event
        ):
            return False
    return True


def compatible_worlds(
    history: LocalHistory, family: str = "all"
) -> tuple[World, ...]:
    """Enumerate every hidden world still able to generate ``history``."""

    return tuple(
        world for world in worlds_for_family(family) if history_matches(world, history)
    )


def history_from_records(
    records: Sequence[tuple[int, Payload]],
    source_binding: str = "bound",
    source_events: Optional[Sequence[Optional[int]]] = None,
) -> LocalHistory:
    """Build a history from JSON-friendly native records."""

    frames = []
    for condition, payload in records:
        if isinstance(payload, list):
            payload = tuple(payload)
        frames.append(LocalFrame(condition, payload))
    return LocalHistory(
        frames=tuple(frames),
        source_binding=source_binding,
        source_events=(
            tuple(source_events) if source_events is not None else None
        ),
    )


def case_history(case: dict[str, object], budget: Optional[int] = None) -> LocalHistory:
    """Project a frozen native case onto its passive local history.

    This is a projection of the declared world, used to attach an independent
    candidate set to each completed native case.  It does not consume the
    native observer's predictions or verdict.
    """

    world = case["world"]
    if not isinstance(world, dict):
        raise ValueError("case world must be an object")
    frames = int(budget if budget is not None else case["budget"])
    clock = world.get("clock", "alternating")
    trigger = int(world["trigger"])
    external = world.get("external")
    external = int(external) if external is not None else -1
    endogenous = world.get("endogenous")
    endogenous = int(endogenous) if endogenous is not None else -1
    action = world.get("action", "on")
    source_binding = (
        "bound" if world.get("interface", "linked") == "linked" else "anonymous"
    )

    def condition_at(frame: int) -> int:
        if clock == "alternating":
            return (frame - 1) % 2
        if clock == "zero":
            return 0
        if clock == "delayed-one":
            return int(frame >= 9)
        raise ValueError(f"unknown clock {clock!r}")

    def action_at(frame: int) -> bool:
        if action == "on":
            return True
        if action == "first-two":
            return frame <= 2
        if action == "off":
            return False
        raise ValueError(f"unknown action {action!r}")

    def behavior_port_at(frame: int) -> int:
        if condition_at(frame) != trigger:
            return -1
        if endogenous >= 0:
            return endogenous
        if external >= 0 and action_at(frame):
            return external
        return -1

    # If external and endogenous both flip, the native world has two anomaly
    # ports.  The frozen analysis family uses one, so this projection is
    # restricted to cases where at most one such port is present.
    projected = []
    for frame in range(1, frames + 1):
        condition = condition_at(frame)
        if (
            endogenous >= 0
            and external >= 0
            and condition == trigger
            and action_at(frame)
        ):
            raise ValueError("case has two anomaly ports")
        law = world["law"]
        reply = (
            int(law[condition])
            if isinstance(law, list)
            else (int(law) >> condition) & 1
        )
        replies = [reply] * 3
        port = behavior_port_at(frame)
        if port >= 0:
            replies[port] ^= 1
        payload: Payload = tuple(replies) if source_binding == "bound" else sum(replies)
        projected.append((condition, payload))
    return history_from_records(projected, source_binding)


def case_identification(
    case: dict[str, object], budget: Optional[int] = None
) -> dict[str, object]:
    """Attach offline candidate information to a declared native case."""

    history = case_history(case, budget)
    return {"history": history_json(history), "identification": identify(history)}


def _summarize_candidates(candidates: Sequence[World]) -> dict[str, object]:
    return {
        "count": len(candidates),
        "laws": dict(sorted(Counter(world.law for world in candidates).items())),
        "triggers": dict(
            sorted(Counter(world.trigger for world in candidates).items())
        ),
        "behavior_ports": dict(
            sorted(Counter(world.behavior_port for world in candidates).items())
        ),
        "external_targets": dict(
            sorted(Counter(world.external_target for world in candidates).items())
        ),
    }


def identify(
    history: LocalHistory, family: str = "all"
) -> dict[str, object]:
    """Return the exact information in a finite local history.

    A question is ``known`` exactly when every compatible world gives the same
    answer.  The answer itself is the common value.  This is the offline
    definition used by the report and verifier.
    """

    candidates = compatible_worlds(history, family)
    answers: dict[str, object] = {}
    for question in QUESTIONS:
        values = [world_question_value(world, question) for world in candidates]
        unique = tuple(dict.fromkeys(values))
        answers[question] = {
            "known": len(unique) == 1,
            "value": unique[0] if len(unique) == 1 else None,
            "possible_values": list(unique),
        }
    return {
        "consistent": bool(candidates),
        "frame_count": len(history),
        "source_binding": history.source_binding,
        "provenance_recorded": history.source_events is not None,
        "questions": answers,
        "candidates": _summarize_candidates(candidates),
    }


def first_identification(
    world: World,
    conditions: Sequence[int],
    question: str,
    family: str = "all",
    source_binding: str = "bound",
    record_provenance: bool = False,
) -> Optional[int]:
    """Smallest prefix length that identifies ``question`` for this world."""

    history = world.history(conditions, source_binding, record_provenance)
    for length in range(len(history) + 1):
        result = identify(history.prefix(length), family)
        if result["questions"][question]["known"]:  # type: ignore[index]
            return length
    return None


def deadline_profile(
    conditions: Sequence[int],
    family: str = "all",
    source_binding: str = "bound",
    record_provenance: bool = False,
) -> dict[str, object]:
    """Compute shortest witnesses and the all-runs worst deadline."""

    worlds = worlds_for_family(family)
    result: dict[str, object] = {}
    for question in QUESTIONS:
        firsts = [
            first_identification(
                world,
                conditions,
                question,
                family,
                source_binding,
                record_provenance,
            )
            for world in worlds
        ]
        identified = [value for value in firsts if value is not None]
        result[question] = {
            "shortest_witness_frames": min(identified) if identified else None,
            "worst_deadline_frames": (
                max(identified) if identified and len(identified) == len(firsts) else None
            ),
            "identified_worlds": len(identified),
            "total_worlds": len(firsts),
        }
    return {
        "conditions": list(conditions),
        "family": family,
        "source_binding": source_binding,
        "provenance_recorded": record_provenance,
        "questions": result,
    }


def _same_observation(
    left: World,
    right: World,
    condition: int,
    source_binding: str,
    record_provenance: bool,
) -> bool:
    left_payload, left_event = left.observe(condition, source_binding)
    right_payload, right_event = right.observe(condition, source_binding)
    if left_payload != right_payload:
        return False
    return not record_provenance or left_event == right_event


def _strongly_connected_components(
    states: set[Hashable],
    edges: dict[Hashable, tuple[tuple[object, Hashable], ...]],
) -> list[set[Hashable]]:
    """Tarjan's algorithm, kept local to avoid a graph-library dependency."""

    index = 0
    indices: dict[Hashable, int] = {}
    lowlinks: dict[Hashable, int] = {}
    stack: list[Hashable] = []
    on_stack: set[Hashable] = set()
    components: list[set[Hashable]] = []

    def visit(state: Hashable) -> None:
        nonlocal index
        indices[state] = index
        lowlinks[state] = index
        index += 1
        stack.append(state)
        on_stack.add(state)

        for _label, successor in edges.get(state, ()):
            if successor not in indices:
                visit(successor)
                lowlinks[state] = min(lowlinks[state], lowlinks[successor])
            elif successor in on_stack:
                lowlinks[state] = min(lowlinks[state], indices[successor])

        if lowlinks[state] == indices[state]:
            component: set[Hashable] = set()
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.add(member)
                if member == state:
                    break
            components.append(component)

    for state in states:
        if state not in indices:
            visit(state)
    return components


def _longest_path_length(
    start: Hashable,
    edges: dict[Hashable, tuple[tuple[object, Hashable], ...]],
) -> int:
    """Longest path in an acyclic reachable ambiguous graph."""

    memo: dict[Hashable, int] = {}

    def longest_from(state: Hashable) -> int:
        if state in memo:
            return memo[state]
        length = 0
        for _label, successor in edges.get(state, ()):
            length = max(length, 1 + longest_from(successor))
        memo[state] = length
        return length

    return longest_from(start)


def analyze_synchronous_product(
    start: Hashable,
    step: Callable[
        [Hashable], Iterable[tuple[object, object, object, Hashable]]
    ],
    left_answer: Callable[[Hashable], object],
    right_answer: Callable[[Hashable], object],
    fairness_requirements: Sequence[object] = (),
) -> dict[str, object]:
    """Analyze a synchronous product that retains only common records.

    ``step(state)`` yields ``(label, left_record, right_record, successor)``.
    An edge is retained when both records agree.  States whose two answers
    agree are outside the ambiguity subgraph, so arriving there ends the
    ambiguous prefix.  The routine is generic over finite product states and
    is used directly by the two-world counterexamples.
    """

    if left_answer(start) == right_answer(start):
        raise ValueError("the initial product state has no answer ambiguity")

    common_edges: dict[
        Hashable, tuple[tuple[object, Hashable], ...]
    ] = {}
    pending = [start]
    discovered = {start}
    while pending:
        state = pending.pop()
        edges = []
        for label, left_record, right_record, successor in step(state):
            if left_record != right_record:
                continue
            if left_answer(successor) == right_answer(successor):
                continue
            edges.append((label, successor))
            if successor not in discovered:
                discovered.add(successor)
                pending.append(successor)
        common_edges[state] = tuple(edges)

    requirements = set(fairness_requirements)
    fair_components = []
    ambiguous_components = []
    for component in _strongly_connected_components(discovered, common_edges):
        component_edges = [
            (state, label, successor)
            for state in component
            for label, successor in common_edges.get(state, ())
            if successor in component
        ]
        if not component_edges:
            continue
        ambiguous_components.append(component)
        if requirements.issubset({label for _state, label, _successor in component_edges}):
            fair_components.append(
                {
                    "states": sorted(repr(state) for state in component),
                    "edge_labels": sorted(
                        {repr(label) for _state, label, _successor in component_edges}
                    ),
                }
            )

    has_cycle = bool(ambiguous_components)
    if fair_components:
        classification = "permanent_ambiguity"
        longest_prefix: Optional[int] = None
        uniform_deadline: Optional[int] = None
    elif has_cycle:
        classification = "fair_eventual"
        longest_prefix = None
        uniform_deadline = None
    else:
        classification = "uniform_bound"
        longest_prefix = _longest_path_length(start, common_edges)
        uniform_deadline = longest_prefix + 1

    return {
        "classification": classification,
        "longest_ambiguous_prefix": longest_prefix,
        "worst_distinguishing_deadline_frames": uniform_deadline,
        "reachable_ambiguous_states": len(discovered),
        "reachable_ambiguous_edges": sum(
            len(edges) for edges in common_edges.values()
        ),
        "ambiguous_components": len(ambiguous_components),
        "fair_components": fair_components,
        "fair_cycle_exists": bool(fair_components),
        "fairness_requirements": sorted(repr(item) for item in requirements),
    }


def ambiguity_for_pair(
    left: World,
    right: World,
    question: str,
    source_binding: str = "bound",
    record_provenance: bool = False,
    fairness_requirements: Sequence[int] = CONDITIONS,
) -> dict[str, object]:
    """Classify one synchronous product of two worlds.

    The two worlds are memoryless, so a product state is just the pair and a
    common observation on condition ``c`` is a self-loop labelled ``c``.  The
    generic edge test is still explicit, which keeps this routine reusable if
    the native world gains local state.
    """

    if world_question_value(left, question) == world_question_value(right, question):
        raise ValueError("the pair does not differ on the requested question")

    pair = (left, right)

    def step(
        state: tuple[World, World]
    ) -> Iterable[tuple[object, object, object, tuple[World, World]]]:
        first, second = state
        for condition in CONDITIONS:
            first_record = first.observe(condition, source_binding)
            second_record = second.observe(condition, source_binding)
            if not record_provenance:
                first_record = first_record[0]
                second_record = second_record[0]
            yield condition, first_record, second_record, state

    product = analyze_synchronous_product(
        pair,
        step,
        lambda state: world_question_value(state[0], question),
        lambda state: world_question_value(state[1], question),
        fairness_requirements,
    )
    common_conditions = tuple(
        condition
        for condition in CONDITIONS
        if _same_observation(
            left, right, condition, source_binding, record_provenance
        )
    )

    return {
        **product,
        "common_condition_edges": list(common_conditions),
        "missing_fairness_conditions": [
            condition
            for condition in fairness_requirements
            if condition not in common_conditions
        ],
        "left": asdict(left),
        "right": asdict(right),
        "left_answer": world_question_value(left, question),
        "right_answer": world_question_value(right, question),
    }


def classify_ambiguity(
    question: str,
    family: str = "all",
    source_binding: str = "bound",
    record_provenance: bool = False,
    fairness_requirements: Sequence[int] = CONDITIONS,
) -> dict[str, object]:
    """Classify all answer-relevant pairs in a world family.

    Worlds that give the same answer to the question are ignored.  They may
    remain observationally indistinguishable without preventing identification.
    """

    worlds = worlds_for_family(family)
    pairs = []
    permanent = []
    fair_eventual = []
    uniform = []
    for left_index, left in enumerate(worlds):
        for right in worlds[left_index + 1 :]:
            if world_question_value(left, question) == world_question_value(
                right, question
            ):
                continue
            result = ambiguity_for_pair(
                left,
                right,
                question,
                source_binding,
                record_provenance,
                fairness_requirements,
            )
            pairs.append(result)
            bucket = {
                "permanent_ambiguity": permanent,
                "fair_eventual": fair_eventual,
                "uniform_bound": uniform,
            }[result["classification"]]
            bucket.append(result)

    if permanent:
        overall = "permanent_ambiguity"
        witness = permanent[0]
        worst_deadline = None
    elif fair_eventual:
        overall = "fair_eventual"
        witness = fair_eventual[0]
        worst_deadline = None
    else:
        overall = "uniform_bound"
        witness = (
            max(uniform, key=lambda item: item["longest_ambiguous_prefix"])
            if uniform
            else None
        )
        longest = max(
            (item["longest_ambiguous_prefix"] for item in uniform), default=0
        )
        worst_deadline = longest + 1 if pairs else 0

    return {
        "question": question,
        "family": family,
        "source_binding": source_binding,
        "provenance_recorded": record_provenance,
        "fairness_requirements": list(fairness_requirements),
        "classification": overall,
        "answer_relevant_pairs": len(pairs),
        "permanent_pairs": len(permanent),
        "fair_eventual_pairs": len(fair_eventual),
        "uniform_pairs": len(uniform),
        "worst_distinguishing_deadline_frames": worst_deadline,
        "witness": witness,
    }


def _same_last_frame(left: LocalHistory, right: LocalHistory) -> bool:
    return bool(left.frames and right.frames and left.frames[-1] == right.frames[-1])


def build_counterexamples() -> dict[str, object]:
    """Construct the small negative controls named in the approved plan."""

    normal_conditions = (0, 1)
    quiet = World(law=0, trigger=1, behavior_port=-1, external_target=-1)
    late = World(law=0, trigger=1, behavior_port=0, external_target=-1)
    quiet_history = quiet.history(normal_conditions)
    late_history = late.history((0, 0, 1))

    ext = World(law=0, trigger=0, behavior_port=0, external_target=0)
    clone = World(law=0, trigger=0, behavior_port=0, external_target=1)
    ext_history = ext.history(normal_conditions)
    clone_history = clone.history(normal_conditions)
    # An active aperture is the only event that reaches the verifier source
    # channel.  The endogenous clone has no such event at either port.
    ext_provenance = ext.history(normal_conditions, record_provenance=True)
    clone_provenance = clone.history(normal_conditions, record_provenance=True)

    left_location = World(law=0, trigger=0, behavior_port=0, external_target=-1)
    right_location = World(law=0, trigger=0, behavior_port=1, external_target=-1)
    bound_left = left_location.history(normal_conditions)
    bound_right = right_location.history(normal_conditions)
    anonymous_left = left_location.history(normal_conditions, "anonymous")
    anonymous_right = right_location.history(normal_conditions, "anonymous")

    history_sensitive = World(law=0, trigger=1, behavior_port=0, external_target=-1)
    full_detection_history = history_sensitive.history((0, 1, 0))
    last_frame_plus_evidence = LocalHistory(
        frames=(full_detection_history.frames[-1],),
        source_binding=full_detection_history.source_binding,
    )
    last_frame_pair_other = quiet.history((0, 1, 0))

    suffix_anomaly_history = history_sensitive.history((0, 1, 0, 0, 0))
    suffix_normal_history = quiet.history((1, 0, 0, 0))
    shared_final_three = (
        suffix_anomaly_history.frames[-3:] == suffix_normal_history.frames[-3:]
    )

    no_source_ext_identification = identify(ext_history)
    source_ext_identification = identify(ext_provenance)
    exact_one_passive = identify(ext_history, "exactly_one_external")
    exact_one_provenance = identify(ext_provenance, "exactly_one_external")
    anonymous_identification = identify(anonymous_left)

    return {
        "no_external_control": {
            "world": asdict(quiet),
            "history": history_json(quiet_history),
            "identification": identify(quiet_history),
        },
        "silent_external_control": {
            "world": asdict(
                World(law=0, trigger=0, behavior_port=-1, external_target=2)
            ),
            "history": history_json(
                World(
                    law=0, trigger=0, behavior_port=-1, external_target=2
                ).history(normal_conditions)
            ),
            "explanation": "The sole aperture exists but produces no local reply.",
        },
        "late_trigger": {
            "world": asdict(late),
            "history": history_json(late_history),
            "first_two_frames": identify(late_history.prefix(2)),
            "all_three_frames": identify(late_history),
            "first_confirmation_frames": first_identification(
                late, (0, 0, 1), "detection"
            ),
        },
        "anonymous_sources": {
            "left_world": asdict(left_location),
            "right_world": asdict(right_location),
            "left_bound_history": history_json(bound_left),
            "right_bound_history": history_json(bound_right),
            "bound_identification": identify(bound_left),
            "anonymous_history": history_json(anonymous_left),
            "anonymous_histories_equal": anonymous_left == anonymous_right,
            "anonymous_identification": anonymous_identification,
        },
        "memory_erasure": {
            "full_history": history_json(full_detection_history),
            "full_identification": identify(full_detection_history),
            "last_frame_only": history_json(last_frame_plus_evidence),
            "last_frame_identification": identify(last_frame_plus_evidence),
            "note": "The final normal frame cannot reconstruct an earlier anomaly.",
        },
        "same_final_frame_different_history": {
            "left_world": asdict(history_sensitive),
            "right_world": asdict(quiet),
            "left_history": history_json(full_detection_history),
            "right_history": history_json(last_frame_pair_other),
            "same_final_frame": _same_last_frame(
                full_detection_history, last_frame_pair_other
            ),
            "left_detection": identify(full_detection_history)["questions"][
                "detection"
            ],
            "right_detection": identify(last_frame_pair_other)["questions"][
                "detection"
            ],
        },
        "same_final_three_frames_different_history": {
            "left_world": asdict(history_sensitive),
            "right_world": asdict(quiet),
            "left_history": history_json(suffix_anomaly_history),
            "right_history": history_json(suffix_normal_history),
            "same_final_three_frames": shared_final_three,
            "left_detection": identify(suffix_anomaly_history)["questions"][
                "detection"
            ],
            "right_detection": identify(suffix_normal_history)["questions"][
                "detection"
            ],
        },
        "endogenous_replication": {
            "externally_caused": asdict(ext),
            "endogenous_clone": asdict(clone),
            "passive_histories_equal": ext_history == clone_history,
            "passive_history": history_json(ext_history),
            "passive_identification": no_source_ext_identification,
            "exactly_one_passive_identification": exact_one_passive,
            "externally_caused_provenance": history_json(ext_provenance),
            "clone_provenance": history_json(clone_provenance),
            "provenance_histories_equal": ext_provenance == clone_provenance,
            "source_identification": source_ext_identification,
            "exactly_one_source_identification": exact_one_provenance,
            "attribution_differs": ext.external_target != clone.external_target,
            "causal_attribution_differs": ext.active_external != clone.active_external,
        },
    }


def history_json(history: LocalHistory) -> dict[str, object]:
    return {
        "source_binding": history.source_binding,
        "source_events": (
            list(history.source_events)
            if history.source_events is not None
            else None
        ),
        "frames": [
            {
                "condition": frame.condition,
                "payload": (
                    list(frame.payload)
                    if not isinstance(frame.payload, int)
                    else frame.payload
                ),
            }
            for frame in history.frames
        ],
    }


def generate_analysis() -> dict[str, object]:
    family_sizes = {
        name: len(worlds_for_family(name))
        for name in (
            "all",
            "no_external",
            "exactly_one_external",
            "active_external",
            "silent_external",
            "endogenous",
            "no_anomaly",
        )
    }

    ambiguity = {
        "bound_detection": classify_ambiguity("detection", "all", "bound"),
        "bound_location": classify_ambiguity("location", "all", "bound"),
        "anonymous_location": classify_ambiguity(
            "location", "all", "anonymous"
        ),
        "passive_attribution": classify_ambiguity("attribution", "all", "bound"),
        "silent_external_provenance_attribution": classify_ambiguity(
            "attribution",
            "silent_external",
            "bound",
            record_provenance=True,
        ),
        "passive_causal_attribution": classify_ambiguity(
            "causal_attribution", "all", "bound"
        ),
        "provenance_causal_attribution": classify_ambiguity(
            "causal_attribution",
            "all",
            "bound",
            record_provenance=True,
        ),
        "external_vs_no_external_causal": classify_ambiguity(
            "causal_attribution", "all", "bound"
        ),
        "active_external_trigger": classify_ambiguity(
            "trigger", "active_external", "bound"
        ),
        "active_external_provenance_trigger": classify_ambiguity(
            "trigger", "active_external", "bound", record_provenance=True
        ),
    }

    deadlines = {
        "passive_bound_two_conditions": deadline_profile((0, 1), "all", "bound"),
        "passive_bound_four_frames": deadline_profile(
            (0, 1, 0, 1), "all", "bound"
        ),
        "anonymous_four_frames": deadline_profile(
            (0, 1, 0, 1), "all", "anonymous"
        ),
        "provenance_all_two_conditions": deadline_profile(
            (0, 1), "all", "bound", record_provenance=True
        ),
        "provenance_all_four_frames": deadline_profile(
            (0, 1, 0, 1), "all", "bound", record_provenance=True
        ),
        "active_external_provenance_two_conditions": deadline_profile(
            (0, 1), "active_external", "bound", record_provenance=True
        ),
        "active_external_provenance_four_frames": deadline_profile(
            (0, 1, 0, 1), "active_external", "bound", record_provenance=True
        ),
    }

    return {
        "schema_version": 1,
        "model": {
            "law_values": [0, 1, 2, 3],
            "law_bit_mapping": "bit k is reply under condition k",
            "triggers": [0, 1],
            "ports": [0, 1, 2],
            "no_port": -1,
            "passive_bindings": ["bound", "anonymous"],
            "fairness_requirements": [0, 1],
        },
        "family_sizes": family_sizes,
        "deadlines": deadlines,
        "ambiguity": ambiguity,
        "counterexamples": build_counterexamples(),
    }


def check_analysis(analysis: dict[str, object]) -> list[str]:
    """Check the claims that the native experiment depends on."""

    failures = []
    expected_sizes = {
        "all": 128,
        "no_external": 32,
        "exactly_one_external": 96,
        "active_external": 24,
        "silent_external": 72,
        "endogenous": 48,
        "no_anomaly": 32,
    }
    if analysis["family_sizes"] != expected_sizes:
        failures.append("world family sizes changed")

    ambiguity = analysis["ambiguity"]
    expected_classes = {
        "bound_detection": "fair_eventual",
        "bound_location": "fair_eventual",
        "anonymous_location": "permanent_ambiguity",
        "passive_attribution": "permanent_ambiguity",
        "passive_causal_attribution": "permanent_ambiguity",
        "provenance_causal_attribution": "fair_eventual",
        "external_vs_no_external_causal": "permanent_ambiguity",
        "active_external_trigger": "uniform_bound",
        "active_external_provenance_trigger": "uniform_bound",
    }
    for name, expected in expected_classes.items():
        actual = ambiguity[name]["classification"]
        if actual != expected:
            failures.append(f"{name}: expected {expected}, got {actual}")

    passive_deadline = analysis["deadlines"]["passive_bound_two_conditions"][
        "questions"
    ]
    if passive_deadline["detection"]["worst_deadline_frames"] != 2:
        failures.append("passive detection deadline is not two frames")
    if passive_deadline["location"]["worst_deadline_frames"] != 2:
        failures.append("passive location deadline is not two frames")
    if passive_deadline["causal_attribution"]["worst_deadline_frames"] is not None:
        failures.append("passive data should not guarantee causal attribution")
    provenance_deadline = analysis["deadlines"]["provenance_all_two_conditions"][
        "questions"
    ]
    if provenance_deadline["causal_attribution"]["worst_deadline_frames"] != 2:
        failures.append("aperture provenance should identify causality by frame two")

    examples = analysis["counterexamples"]
    if not examples["anonymous_sources"]["anonymous_histories_equal"]:
        failures.append("anonymous source histories should collide")
    anonymous_questions = examples["anonymous_sources"]["anonymous_identification"][
        "questions"
    ]
    if not anonymous_questions["detection"]["known"]:
        failures.append("anonymous sources should retain anomaly detection")
    if anonymous_questions["location"]["known"]:
        failures.append("anonymous sources should lose unique location")
    if not examples["endogenous_replication"]["passive_histories_equal"]:
        failures.append("endogenous clone should match the passive history")
    if examples["endogenous_replication"]["provenance_histories_equal"]:
        failures.append("aperture provenance should separate the clone")
    passive_replication = examples["endogenous_replication"][
        "passive_identification"
    ]["questions"]
    if not passive_replication["detection"]["known"]:
        failures.append("endogenous replication should retain anomaly evidence")
    if not passive_replication["location"]["known"]:
        failures.append("endogenous replication should retain anomaly location")
    if passive_replication["causal_attribution"]["known"]:
        failures.append("passive records should not identify external causality")
    if not examples["same_final_frame_different_history"]["same_final_frame"]:
        failures.append("final-frame counterexample does not share its final frame")
    if not examples["same_final_three_frames_different_history"][
        "same_final_three_frames"
    ]:
        failures.append("three-frame suffix counterexample does not share its suffix")
    source_questions = examples["endogenous_replication"]["source_identification"][
        "questions"
    ]
    if not source_questions["causal_attribution"]["known"]:
        failures.append("aperture provenance should identify causal attribution")
    if ambiguity["silent_external_provenance_attribution"]["classification"] != (
        "permanent_ambiguity"
    ):
        failures.append("a silent external identity should remain ambiguous")
    return failures


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="write JSON here instead of printing it",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail unless the frozen offline claims hold",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    analysis = generate_analysis()
    failures = check_analysis(analysis)
    if args.check and failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    rendered = json.dumps(analysis, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    if args.check:
        print("analysis checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
