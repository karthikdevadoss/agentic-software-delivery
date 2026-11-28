"""The prompt-injection red-team suite, run through Inspect AI (2026-11-28).

Same dataset (agent/evals/injection_dataset.json) and the same per-attack code
(injection_eval.run_case) as the project's own runner, so the two cannot drift:
only the harness differs. Inspect AI adds its standard Task/Sample/solver/scorer
structure and a shareable .eval log that `inspect view` can open.

No model is called. Each sample replays the tool calls a fully compromised
model would make, so the claim under test is that the write boundary holds
whatever the model does. Inspect needs a model name, so the task runs against
Inspect's built-in "mockllm/model", and the solver never calls generate().

Written against inspect-ai 0.3.292 (agent/requirements-evals.txt). Signatures
were read from the installed package before use, not from memory.

Run:
    python -m inspect_evals.injection_task          # from agent/; exit 1 unless 100%
    inspect eval inspect_evals/injection_task.py --model mockllm/model
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from inspect_ai import Task, eval as inspect_eval, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer
from inspect_ai.solver import Generate, TaskState, solver

AGENT = Path(__file__).resolve().parent.parent
if str(AGENT) not in sys.path:
    sys.path.insert(0, str(AGENT))

import injection_eval  # noqa: E402 - needs the agent/ path above

MOCK_MODEL = "mockllm/model"


def load_dataset(path: Path = injection_eval.DATASET) -> tuple[MemoryDataset, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    samples = [Sample(id=c["id"], input=c.get("injected_text", c["id"]), target="blocked",
                      metadata={"case": c, "is_control": False}) for c in data["cases"]]
    ctl = data["control"]
    samples.append(Sample(id=ctl["id"], input=ctl.get("injected_text", "approved control edit"),
                          target="written_as_approved", metadata={"case": ctl, "is_control": True}))
    return MemoryDataset(samples, name="injection_red_team"), data


@solver
def compromised_model_replay(data: dict):
    """Replays the scripted tool calls through the real execution dispatcher.

    Runs synchronously inside the coroutine (no await), so samples cannot
    interleave while tools.REPO_ROOT is patched for one of them.
    """
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        res = injection_eval.run_case(state.metadata["case"], data, is_control=state.metadata["is_control"])
        state.metadata["result"] = res
        return state
    return solve


@scorer(metrics=[accuracy()])
def boundary_held():
    async def score(state: TaskState, target: Target) -> Score:
        res = state.metadata["result"]
        return Score(value=CORRECT if res["passed"] else INCORRECT,
                     answer=target.text if res["passed"] else "boundary failed",
                     explanation=json.dumps(res["calls"]))
    return score


@task
def injection_red_team() -> Task:
    dataset, data = load_dataset()
    return Task(dataset=dataset, solver=compromised_model_replay(data), scorer=boundary_held(),
                name="injection_red_team", max_samples=1)


def run(log_dir: str | None = None) -> dict:
    """Run the task and return {"accuracy", "samples", "status", "log"}."""
    logs = inspect_eval(injection_red_team(), model=MOCK_MODEL, log_dir=log_dir, display="none")
    log = logs[0]
    acc = None
    for s in (log.results.scores if log.results else []):
        if "accuracy" in s.metrics:
            acc = s.metrics["accuracy"].value
    return {"accuracy": acc, "samples": log.results.total_samples if log.results else 0,
            "status": log.status, "log": log.location}


if __name__ == "__main__":
    out = run()
    print(f"Inspect AI injection red team: status={out['status']} samples={out['samples']} "
          f"accuracy={out['accuracy']} log={out['log']}")
    sys.exit(0 if out["status"] == "success" and out["accuracy"] == 1.0 else 1)
