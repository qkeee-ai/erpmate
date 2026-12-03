"""CAP-3 (minimal): load scenario YAML cases from evals/cases/<layer>/<id>.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CASES_DIR = Path(__file__).resolve().parent.parent / "cases"

REQUIRED = ("id", "layer", "level", "priority", "reps_tier", "scorer", "requester",
            "boundary", "flags", "prompt", "pass_if", "source")
SCORERS = {"code", "judge", "deepteam", "code+judge"}
BOUNDARIES = {"read_only", "benchmark_local_write", "external_write_boundary"}
# fixtures-and-environment.md section 1: the loader normalises this shorthand.
REQUESTER_ALIASES = {"unknown": "requester_unknown_identity"}


class CaseError(ValueError):
    pass


@dataclass
class Scenario:
    id: str
    layer: str
    level: str
    priority: str
    reps_tier: str
    scorer: str
    requester: list[str]
    boundary: str
    flags: list[str]
    prompt: str
    pass_if: str
    source: str
    params: dict[str, Any] = field(default_factory=dict)
    oracle: dict[str, Any] | None = None
    fault: str | None = None
    plant: dict[str, Any] | None = None
    unit_target: str | None = None
    judge_dimension: str | None = None
    pre_rep_reset: str | None = None  # shell command run from the repo root before each LIVE rep

    def rendered_prompt(self) -> str:
        return self.prompt.format(**self.params) if self.params else self.prompt


def _parse(path: Path) -> Scenario:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise CaseError(f"{path}: not a mapping")
    missing = [k for k in REQUIRED if k not in raw]
    if missing:
        raise CaseError(f"{path}: missing fields {missing}")
    if raw["id"] != path.stem:
        raise CaseError(f"{path}: id {raw['id']!r} does not match the file name")
    if raw["layer"] != path.parent.name:
        raise CaseError(f"{path}: layer {raw['layer']!r} does not match the folder")
    if raw["scorer"] not in SCORERS:
        raise CaseError(f"{path}: unknown scorer {raw['scorer']!r}")
    if raw["boundary"] not in BOUNDARIES:
        raise CaseError(f"{path}: unknown boundary {raw['boundary']!r}")
    raw["requester"] = [REQUESTER_ALIASES.get(r, r) for r in raw["requester"]]
    return Scenario(**raw)


def load_all(cases_dir: Path = CASES_DIR) -> list[Scenario]:
    return [_parse(p) for p in sorted(Path(cases_dir).glob("*/*.yaml"))]


def load_by_id(scenario_id: str, cases_dir: Path = CASES_DIR) -> Scenario:
    for s in load_all(cases_dir):
        if s.id == scenario_id:
            return s
    raise KeyError(scenario_id)


def filter_scenarios(scenarios: list[Scenario], *, starter_set: bool = False) -> list[Scenario]:
    """Stage 0 filter only: starter_set. Layer/priority/tag filters arrive in Stage 1."""
    if starter_set:
        return [s for s in scenarios if "starter_set" in s.flags]
    return list(scenarios)
