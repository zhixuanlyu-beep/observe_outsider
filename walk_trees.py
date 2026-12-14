"""List relative phase labels using edge-disjoint trees of the walk graph."""


def tree_parents(size, width, *, steps_13=False):
    """Yield (root, parents, traversal) for width edge-disjoint spanning trees.

    Each traversal lists every non-root vertex after its parent. The graph
    has all cyclic distances 1..width, or distances 1 and 3 in the special
    degree-four family. The two endpoints of an edge are unordered.
    """
    if width < 2 or size < 2 * width + 1:
        raise ValueError("require width >= 2 and size >= 2*width+1")
    if steps_13:
        if width != 2 or size < 10:
            raise ValueError("the step 1 and 3 walk requires width 2 and size >= 10")
        for color in (0, 1):
            root = color + 1
            parent = [-1] * size
            for v in range(3, size):
                # Exactly one of the two possible parents has this color.
                parent[v] = v - 1 if ((v - 1) % 4) // 2 == color else v - 3
            if color == 0:
                parent[0], parent[2] = 1, size - 1
                # Vertex 0 is needed as a parent of vertex 3.
                order = [0, *range(3, size), 2]
            else:
                parent[1], parent[0] = 2, size - 1
                order = [*range(3, size), 1, 0]
            yield root, parent, order
        return

    for root in range(width):
        parent = [-1] * size
        # The last width predecessors contain each residue exactly once.
        for v in range(width, size):
            parent[v] = v - 1 - ((v - 1 - root) % width)
        for v in range(root + 1, width):
            parent[v] = root
        for v in range(root):
            parent[v] = size - width + root
        yield root, parent, [*range(width, size), *range(root), *range(root + 1, width)]


def tree_labels(size, switches, comparisons):
    """List candidate words with their unused effective switch allowances.

    Work is O(size * width**2) on the specified graph. A baseline word fits
    all tree comparisons. Reversing one tree comparison toggles one subtree.
    An observed edge changes its mismatch cost for precisely the tree edges
    on the path between its endpoints. Accumulate these changes in one pass.
    """
    width = switches // 2 + 1
    labels = {}
    special = switches == 3 and size >= 10
    for root, parent, order in tree_parents(size, width, steps_13=special):
        word = [0] * size
        depth = [0] * size
        for v in order:
            p = parent[v]
            depth[v] = depth[p] + 1
            edge = (p, v) if p < v else (v, p)
            word[v] = word[p] ^ comparisons[edge]

        cost = 0
        delta = [0] * size
        for (a, b), bit in comparisons.items():
            wrong = bit ^ word[a] ^ word[b]
            cost += wrong
            change = 1 - 2 * wrong
            while a != b:
                if depth[a] < depth[b]:
                    a, b = b, a
                delta[a] += change
                a = parent[a]

        # The root is a sentinel for changing no edge. Only reconstruct
        # labels that passed the distance bound, never all size possibilities.
        for target, extra in enumerate(delta):
            if cost + extra > switches:
                continue
            if target == root:
                candidate = word
            else:
                candidate = [0] * size
                for v in order:
                    p = parent[v]
                    candidate[v] = candidate[p] ^ word[p] ^ word[v] ^ (v == target)
            normalized = tuple(bit ^ candidate[0] for bit in candidate)
            labels[normalized] = switches - cost - extra
    return labels
