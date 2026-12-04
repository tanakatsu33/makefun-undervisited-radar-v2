"""Run and score the public snapshots without external dependencies."""

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path


KIT = Path("/home/hatch/workspace/makefun/batch-20261204-1235/radar-kit/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4-kit")


def score_answer(picks, breakouts, snapshot):
    eligible = {g["id"] for g in snapshot["games"] if g["visits"] < 25000}
    if (not isinstance(picks, list) or len(picks) > 10
            or any(not isinstance(pick, str) for pick in picks)
            or len(set(picks)) != len(picks)
            or any(pick not in eligible for pick in picks)):
        return 0.0
    if not breakouts:
        return float(not picks)
    targets = set(breakouts)
    earned = sum(1 / math.log2(i + 1)
                 for i, pick in enumerate(picks, 1) if pick in targets)
    count = max(len(picks), min(len(breakouts), 10))
    return earned / sum(1 / math.log2(i + 1) for i in range(1, count + 1))


def main():
    kit = Path(sys.argv[1]) if len(sys.argv) > 1 else KIT
    inputs = kit / "examples/input"
    references = kit / "examples/reference"
    scores = []
    passes = 0
    with tempfile.TemporaryDirectory(prefix="radar-validation-") as directory:
        subprocess.run([sys.executable, str(Path(__file__).with_name("main.py")),
                        str(inputs), directory], check=True)
        for source in sorted(inputs.glob("*.in")):
            snapshot = json.loads(source.read_text())
            reference = json.loads((references / (source.stem + ".out")).read_text())
            # The original example supplies ranked, rather than breakouts.
            breakouts = reference.get("breakouts", reference.get("ranked", []))
            try:
                answer = json.loads((Path(directory) / (source.stem + ".out")).read_text())
                picks = answer.get("ranked") if isinstance(answer, dict) else answer
                score = score_answer(picks, breakouts, snapshot)
            except (OSError, ValueError, TypeError):
                score = 0.0
            passed = score == 1.0 if source.stem == "ex1" else score >= 0.4
            scores.append(score)
            passes += passed
            print(f"{source.stem}: {score:.6f} {'PASS' if passed else 'FAIL'}")
    print(f"Mean score: {sum(scores) / len(scores):.6f}")
    print(f"Total passes: {passes}/{len(scores)}")


if __name__ == "__main__":
    main()
