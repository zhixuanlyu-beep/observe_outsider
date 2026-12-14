"""Stream the machine-readable reduction records in bounded gzip parts."""

from contextlib import contextmanager
import gzip
import io


PART_SIZE = 168


def part_name(index):
    return f"results-{index:02d}.jsonl.gz"


@contextmanager
def write_part(path):
    pending = path.with_suffix(".tmp")
    with pending.open("wb") as target:
        with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=3, mtime=0) as binary:
            with io.TextIOWrapper(binary, encoding="utf-8", newline="\n") as stream:
                yield stream
    pending.replace(path)
