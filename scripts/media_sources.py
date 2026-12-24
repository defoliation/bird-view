"""Package the upstream media sources next to the application binaries."""

import argparse
import hashlib
import json
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

MANIFEST = Path(__file__).with_name("media-sources.json")


def build(output, cache):
    sources = json.loads(MANIFEST.read_text("utf8"))
    values = {}
    for name, record in sources.items():
        if Path(name).name != name or not record["url"].startswith("https://"):
            raise ValueError("Invalid source entry")
        if cache:
            data = (cache / name).read_bytes()
        else:
            for attempt in range(3):
                try:
                    with urlopen(record["url"], timeout=120) as response:
                        data = response.read()
                    break
                except (URLError, TimeoutError):
                    if attempt == 2:
                        raise
                    sleep(2**attempt)
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            raise ValueError(f"Upstream digest mismatch: {name}")
        values[name] = data
    with ZipFile(output, "x") as archive:
        archive.write(MANIFEST, MANIFEST.name)
        for name, data in values.items():
            archive.writestr(name, data)
    print("Upstream archives verified:", len(values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, help="Use a local folder instead of the network.")
    args = parser.parse_args()
    build(args.output, args.cache)
