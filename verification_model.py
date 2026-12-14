"""Independent prediction-table semantics and single-aperture structural checks."""


def verify_prediction_model(result):
    streaks = [[], []]
    first_confirmation = None

    def reference(payload):
        return int((payload if isinstance(payload, int) else sum(payload)) >= 2)

    def differs(payload):
        return payload in (1, 2) if isinstance(payload, int) else len(set(payload)) > 1

    for frame in result["frames"]:
        if frame["clear"]:
            streaks = [[], []]
        condition = frame["condition"]
        payload = frame["payload"]
        samples = streaks[condition]
        conflict = bool(samples and samples[-1] != payload)
        if conflict:
            samples.clear()
        if len(samples) < 4:
            samples.append(payload)
        confirmation = len(samples) == 4 and differs(payload)
        if confirmation and first_confirmation is None:
            first_confirmation = frame["frame"]
        table = []
        for records in streaks:
            prediction = records[0] if len(records) >= 2 else None
            table.append({"streak": len(records), "prediction": prediction,
                          "reference": reference(prediction) if prediction is not None else None,
                          "verified": len(records) == 4})
        if (frame["conflict"] != conflict or frame["confirmation"] != confirmation
                or frame["table"] != table):
            raise ValueError(f"projection of sampled evidence differs at frame {frame['frame']}")

    sources = set()
    ambiguous = False
    pending = False
    verified = False
    for records in streaks:
        if not records:
            continue
        payload = records[-1]
        if len(records) < 4:
            pending |= differs(payload)
            continue
        verified = True
        if isinstance(payload, int):
            ambiguous |= differs(payload)
        else:
            sources.update(i for i, bit in enumerate(payload) if bit != reference(payload))
    if ambiguous or len(sources) > 1:
        verdict, port = "ambiguous-source", None
    elif sources:
        verdict, port = "located", next(iter(sources))
    elif verified and not pending:
        verdict, port = "no-anomaly-witness", None
    else:
        verdict, port = "insufficient", None
    if (result["status"], result["port"], result["first_confirmation_frame"]) != (
        verdict, port, first_confirmation,
    ):
        raise ValueError("verdict differs from the independent prediction model")


def verify_aperture(row):
    world = row["case"]["world"]
    external = row["aperture"]
    if world["external"] is None:
        if external is not None:
            raise ValueError("a closed world contains an external aperture")
        return
    if not isinstance(external, dict):
        raise ValueError("missing single external aperture")
    graph = row["initial"]
    names = graph["ids"]
    host_cells = set(external["host_cells"])
    if len(host_cells) != 4 * row["case"]["budget"] + 1 or host_cells != set(names[-len(host_cells):]):
        raise ValueError("invalid inventory of external driver cells")

    def port(endpoint):
        cell, pin = endpoint
        return ("F" if cell == "F" else names[cell]), pin

    cut = []
    driver = {}
    for left, right in graph["wires"]:
        a, b = port(left), port(right)
        a_host, b_host = a[0] in host_cells, b[0] in host_cells
        if a_host and b_host:
            driver[a] = b
            driver[b] = a
        elif a_host != b_host:
            cut.append((a, b) if a_host else (b, a))
    root = tuple(external["host_port"])
    if cut != [(root, tuple(external["world_port"]))]:
        raise ValueError("external driver must cross exactly one local aperture edge")

    kinds = dict(zip(names, graph["kinds"], strict=True))
    action = world["action"]
    for frame in range(1, row["case"]["budget"] + 1):
        cell, principal = root
        if principal != 0 or kinds[cell] != "g":
            raise ValueError("external driver is not an ordered packet")
        head = driver[cell, 1]
        root = driver[cell, 2]
        actual = selector_bit(driver, kinds, head)
        if actual != (action == "on" or (action == "first-two" and frame <= 2)):
            raise ValueError(f"external driver selection differs at frame {frame}")
    if root[1] != 0 or kinds[root[0]] != "e":
        raise ValueError("external driver packet has no end marker")


def selector_bit(driver, kinds, root):
    first, outer_pin = root
    second, inner_pin = driver[first, 2]
    if outer_pin != 0 or inner_pin != 0 or kinds[first] != "g" or kinds[second] != "g":
        raise ValueError("external driver bit is not a gamma selector")
    source = driver[second, 2]
    if source == (first, 1):
        discard = driver[second, 1]
    elif source == (second, 1):
        discard = driver[first, 1]
    else:
        raise ValueError("external driver bit has no selected branch")
    if discard[1] != 0 or kinds[discard[0]] != "e":
        raise ValueError("external driver bit has no erased branch")
    return source == (second, 1)
