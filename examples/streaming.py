"""Replay eight samples like an external database worker, with a checkpoint restart."""

import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fy4b_lst.jobs import configure, read_config
from fy4b_lst.pipeline import read_inputs
from fy4b_lst.stream import PixelStream


def main():
    base = Path(__file__).resolve().parents[1]
    path = base / "examples/advanced/history.json"
    output = base / "outputs/stream"
    c = configure(read_config(path), path.parent, output, fit_only=True)
    data = read_inputs(path.parent / c["inputs"])
    rows = data[data.slot_utc >= c["start_utc"]].iloc[30:38].to_dict("records")
    checkpoint = None
    with (output / "rows.jsonl").open("w", encoding="utf8") as f:
        for i, row in enumerate(rows):
            if i in (0, 4):
                worker = PixelStream(path, c["parameters"])
            result, checkpoint = worker.advance(row, checkpoint)
            f.write(json.dumps(result, allow_nan=False) + "\n")
            print(result["slot_utc"], result["lst_q50_k"], result["action"])
    (output / "checkpoint.json").write_text(checkpoint + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
