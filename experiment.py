"""Assemble the native observer and plant, then archive complete primitive traces."""

from dataclasses import asdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
from itertools import islice

from archive import PART_SIZE, part_name, write_part
from ic_kernel import graph_spec, reduce_net
from observer import build_observer, connect_inputs, read_observer
from observe_outsider import describe, digest, json_line, load_matrix, write_json
from world import build_inputs


@lru_cache(maxsize=1)
def observer_template():
    net = build_observer()
    return net, digest(graph_spec(net))


def execute(case, observer_digest, limit):
    row = {"case": case, "observer_sha256": observer_digest, "initial": None,
           "terminal": None, "trace": [], "result": None, "resources": None,
           "bindings": [], "aperture": None, "status": "incomplete", "error": None}
    try:
        template, template_digest = observer_template()
        if template_digest != observer_digest:
            raise ValueError("observer construction changed between cases")
        net = template.fork()
        row["bindings"], row["aperture"] = build_inputs(
            net, case["world"], case["budget"], connect_inputs,
        )
        row["initial"] = graph_spec(net)
        row["resources"] = reduce_net(net, case["schedule"], limit=limit)
        row["trace"] = row["resources"].pop("trace")
        row["terminal"] = graph_spec(net)
        if row["resources"]["terminal"]:
            row["result"] = read_observer(net)
            row["status"] = "complete"
        else:
            row["error"] = "interaction limit reached"
    except (AssertionError, KeyError, ValueError, RuntimeError) as error:
        row["error"] = f"{type(error).__name__}: {error}"
    return row


class PrefixArchive:
    """Deduplicate passive candidate enumerations across worlds and schedules."""

    def __init__(self):
        from analysis import worlds_for_family

        worlds = worlds_for_family()
        self.world_ids = {world: index for index, world in enumerate(worlds)}
        self.worlds = [asdict(world) for world in worlds]
        self.histories = {}
        self.cases = {}

    def _record(self, history):
        from analysis import compatible_worlds, history_json, identify

        key = digest(history_json(history))
        if key not in self.histories:
            self.histories[key] = {"history": history_json(history), "answers": identify(history),
                                   "world_ids": [self.world_ids[world] for world in compatible_worlds(history)]}
        return key

    def add(self, row):
        from analysis import history_from_records

        case = row["case"]
        binding = "bound" if case["world"]["interface"] == "linked" else "anonymous"
        frames = row["result"]["frames"]
        records = [(frame["condition"], frame["payload"]) for frame in frames]
        full = history_from_records(records, binding)
        prefixes = [self._record(full.prefix(stop)) for stop in range(len(frames) + 1)]
        start = next((index for index in reversed(range(len(frames))) if frames[index]["clear"]), 0)
        retained = self._record(history_from_records(records[start:], binding))
        self.cases[case["id"]] = {"prefixes": prefixes, "since_last_clear": retained}

    def write(self, path):
        write_json(path, {"format": "observe-outsider-prefixes-v1", "worlds": self.worlds,
                          "histories": self.histories, "cases": self.cases})


def run(output, limit, jobs=1):
    from verify import FORMAT_ARCHIVE, FORMAT_MANIFEST

    output.mkdir(parents=True, exist_ok=True)
    matrix = load_matrix()
    template, observer_digest = observer_template()
    observer = graph_spec(template)
    manifest = {"format": FORMAT_MANIFEST, "archive_format": FORMAT_ARCHIVE,
                "observer": observer, "observer_sha256": observer_digest,
                "matrix_sha256": digest(matrix), "interaction_limit": limit,
                "schedules": matrix["schedules"], "budgets": matrix["budgets"]}
    prefixes = PrefixArchive()
    execute_case = partial(execute, observer_digest=observer_digest, limit=limit)
    parts = [part_name(index) for index, _ in enumerate(range(0, len(matrix["cases"]), PART_SIZE), 1)]
    manifest["parts"] = parts

    def record(rows):
        def archived():
            iterator = iter(rows)
            for name in parts:
                with write_part(output / name) as stream:
                    for row in islice(iterator, PART_SIZE):
                        if row["status"] == "complete":
                            prefixes.add(row)
                        stream.write(json_line(row) + "\n")
                        yield row

        return describe(archived())

    if jobs == 1:
        summary = record(map(execute_case, matrix["cases"]))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as executor:
            def scheduled_rows():
                cases = iter(matrix["cases"])
                while batch := list(islice(cases, 4 * jobs)):
                    yield from executor.map(execute_case, batch)

            summary = record(scheduled_rows())
    manifest["summary"] = summary
    write_json(output / "manifest.json", manifest)
    write_json(output / "summary.json", summary)
    prefixes.write(output / "prefixes.json")
    return summary
