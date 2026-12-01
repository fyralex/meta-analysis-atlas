"""Published example datasets (#162): what Casebook lists, and what the validation tests read.

Each example is a folder in `backend/examples/<id>/`:
- `studies.csv`, in the column spec of its table (`data_spec`), read through the same check as an upload, so an
  example can't be something the Workbench would refuse;
- `example.json`: title, description, source, where the data come from, optional labels for the interpretation
  sentence, and the published values with where each is printed.

The pathways an example runs with are not listed by hand: they are the map's runnable pathways whose study table is
the example's. The validation tests read the same files, so Casebook, Proof and the tests can't disagree.

Published values may be for any pathway the plan builder supports and the example fits, runnable or not yet: the
validation tests check them before the map makes the pathway runnable (#198). An example that runs with no runnable
pathway is checked like the others but not listed or served, so Casebook never offers what can't be run.
"""

from functools import cached_property
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from . import csv_import, plans
from .data_spec import SPECS, DataSpec, check_data
from .errors import ApiError
from .interpretation import Labels
from .map_data import TIERS, MapData


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation: str
    url: str


class PathwayChoice(BaseModel):
    """A pathway's last three tiers; the first four are the example table's."""

    model_config = ConfigDict(extra="forbid")

    model: str
    method: str
    metric: str


class PublishedValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: str = Field(description="Where in the answer of /run: summary.<key> or ratio_scale.<key>.")
    value: float
    places: int = Field(description="Decimal places as printed; a match is within half a unit in the last place.")


class Published(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pathway: PathwayChoice
    where: str
    url: str
    level: float = Field(
        plans.DEFAULT_LEVEL, gt=0, lt=100, description="The confidence level the printed intervals use, in percent."
    )
    estimator: plans.Estimator | None = Field(
        None, description="The between-study variance estimator the printed values use, when not the default (REML)."
    )
    values: list[PublishedValue]


class ExampleFile(BaseModel):
    """`example.json` as written."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    summary: str
    description: str
    table: str
    labels: Labels | None = None
    source: Citation
    data_from: Citation
    published: list[Published]


class ExampleSummary(BaseModel):
    id: str
    title: str
    summary: str
    source: Citation
    count: int = Field(description="The number of studies.")
    runs_with: list[plans.PathwayRef] = Field(description="The runnable pathways this example's table fits.")
    published_for: list[PathwayChoice] = Field(description="The pathways it has published values for.")


class Example(ExampleSummary):
    description: str
    data_from: Citation
    labels: Labels | None
    published: list[Published]
    studies: list[dict[str, Any]]


class ExampleList(BaseModel):
    count: int
    examples: list[ExampleSummary]


class Examples:
    """Every example, read and checked once."""

    def __init__(self, folder: Path, data: MapData) -> None:
        self.folder = folder
        self.data = data

    @cached_property
    def by_id(self) -> dict[str, Example]:
        found: dict[str, Example] = {}
        for path in sorted(p for p in self.folder.iterdir() if p.is_dir()):
            example = self._read(path)
            found[example.id] = example
        return found

    def _read(self, path: Path) -> Example:
        meta = ExampleFile.model_validate_json((path / "example.json").read_text(encoding="utf-8"))
        if meta.id != path.name:
            raise ValueError(f"{path}: the id {meta.id!r} must be the folder's name")
        spec = SPECS[meta.table]
        studies, ignored = csv_import.read(csv_import.decode((path / "studies.csv").read_bytes()), spec)
        if ignored:
            raise ValueError(f"{path}: studies.csv has columns its table doesn't use: {ignored}")
        fitting = [
            (p.status, ref)
            for p in self.data.pathways
            if _fits(_table_of(ref := plans.PathwayRef.model_validate(p.model_dump(include=set(TIERS)))), spec, studies)
        ]
        runs_with = [ref for status, ref in fitting if status == "runnable"]
        choices = [PathwayChoice(model=p.model, method=p.method, metric=p.metric) for _, p in fitting]
        for entry in meta.published:
            if entry.pathway not in choices:
                raise ValueError(f"{path}: published values for {entry.pathway}, which this example doesn't run with")
            if entry.estimator is not None and entry.pathway.model != plans.RANDOM:
                raise ValueError(f"{path}: an estimator for {entry.pathway}, which has no between-study variance")
        return Example(
            id=meta.id,
            title=meta.title,
            summary=meta.summary,
            source=meta.source,
            count=len(studies),
            runs_with=runs_with,
            published_for=[entry.pathway for entry in meta.published],
            description=meta.description,
            data_from=meta.data_from,
            labels=meta.labels,
            published=meta.published,
            studies=studies,
        )

    @property
    def served(self) -> dict[str, Example]:
        """The examples Casebook lists: those that run with at least one runnable pathway."""
        return {key: e for key, e in self.by_id.items() if e.runs_with}

    def listing(self) -> ExampleList:
        keep = set(ExampleSummary.model_fields)
        summaries = [ExampleSummary.model_validate(e.model_dump(include=keep)) for e in self.served.values()]
        return ExampleList(count=len(summaries), examples=summaries)

    def get(self, example_id: str) -> Example:
        if example_id not in self.served:
            raise ApiError(404, "unknown_example", f"There is no example {example_id!r}.")
        return self.served[example_id]


def _fits(table: DataSpec | None, spec: DataSpec, studies: list[dict[str, Any]]) -> bool:
    """Whether a pathway can run on the example: it reads the same columns, on the same metric for precomputed
    estimates (#199), and the studies pass its checks too (a ratio of means also needs every mean above 0, #198)."""
    if table is None or [c.name for c in table.columns] != [c.name for c in spec.columns]:
        return False
    if table.metric != spec.metric:
        return False
    try:
        check_data(studies, table)
    except ApiError:
        return False
    return True


def _table_of(pathway: plans.PathwayRef) -> DataSpec | None:
    """The study table a pathway reads, or None for a pathway the plan builder has no plan for."""
    try:
        return plans.data_spec(pathway)
    except ApiError:
        return None
