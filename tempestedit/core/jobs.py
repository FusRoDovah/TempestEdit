"""The job engine: runs operations in the background, several files at a time."""

from __future__ import annotations

import logging
import shutil
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from tempestedit import operations
from tempestedit.core import paths
from tempestedit.core.detect import detect
from tempestedit.core.errors import Cancelled, ProcessingError, describe
from tempestedit.core.history import History
from tempestedit.core.settings import SettingsStore

log = logging.getLogger(__name__)

QUEUED, RUNNING, DONE, FAILED, CANCELLED = "queued", "running", "done", "failed", "cancelled"
ACTIVE = (QUEUED, RUNNING)


@dataclass
class Item:
    source: Path
    state: str = QUEUED
    progress: float = 0.0
    output: Path | None = None
    before: int = 0
    after: int | None = None
    error: str = ""
    stop: bool = False


@dataclass
class Job:
    operation: str
    options: dict[str, Any]
    items: list[Item]
    folder: Path | None  # None: next to each original
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def state(self) -> str:
        states = {item.state for item in self.items}
        if RUNNING in states or (QUEUED in states and len(states) > 1):
            return RUNNING
        return next((state for state in (QUEUED, FAILED, CANCELLED) if state in states), DONE)

    def view(self) -> dict[str, Any]:
        operation = operations.find(self.operation)
        finished = [item for item in self.items if item.state == DONE]
        return {
            "id": self.id,
            "title": operation.title,
            "summary": operation.summary(self.options),
            "state": self.state,
            "reusable": operation.reusable,
            "progress": sum(item.progress if item.state in ACTIVE else 1.0
                            for item in self.items) / len(self.items),
            "done": len(finished),
            "failed": sum(item.state == FAILED for item in self.items),
            "before": sum(item.before for item in finished),
            "after": sum(item.after or 0 for item in finished),
            "items": [{"name": item.source.name, "state": item.state, "progress": item.progress,
                       "before": item.before, "after": item.after, "error": item.error}
                      for item in self.items],
        }


class JobEngine:
    def __init__(self, settings: SettingsStore, history: History, temp: Path,
                 on_settled: Callable[[Job], None] = lambda job: None) -> None:
        self._settings = settings
        self._history = history
        self._temp = temp
        self._on_settled = on_settled
        self._lock = threading.RLock()
        self._jobs: list[Job] = []
        self._waiting: deque[tuple[Job, Item]] = deque()
        self._workers = 0
        self._closed = False
        paths.clear_folder(temp)  # left over from a crash
        settings.subscribe(lambda _: self._staff())

    def submit(self, operation_id: str, sources: list[Path], options: dict[str, Any],
               beside: bool | None = None) -> Job:
        """`beside` saves next to the originals, or not, whatever the settings say."""
        options = operations.find(operation_id).clean(options)
        if not sources:
            raise ProcessingError("No files selected")
        settings = self._settings.get()
        if beside is None:
            beside = settings.output_mode == "beside"
        folder = None if beside else paths.expand(settings.output_dir)
        job = Job(operation_id, options, [Item(source) for source in dict.fromkeys(sources)], folder)
        with self._lock:
            self._jobs.insert(0, job)
            self._waiting.extend((job, item) for item in job.items)
        self._staff()
        return job

    def _staff(self) -> None:
        """Start workers for waiting files, up to the limit in the settings."""
        with self._lock:
            limit = self._settings.get().parallel
            while self._waiting and self._workers < limit and not self._closed:
                job, item = self._waiting.popleft()
                self._workers += 1
                item.state = RUNNING
                threading.Thread(target=self._work, args=(job, item), daemon=True).start()

    def _work(self, job: Job, item: Item) -> None:
        settled = False
        try:
            state, error = self._process(job, item)
        except Exception as exc:
            log.exception("Bookkeeping for %s failed", item.source)
            state, error = FAILED, describe(exc)
        with self._lock:
            self._workers -= 1
            item.state, item.error = state, error
            settled = all(other.state not in ACTIVE for other in job.items)
        self._staff()
        if settled:
            self._on_settled(job)

    def _process(self, job: Job, item: Item) -> tuple[str, str]:
        operation = operations.find(job.operation)
        work = self._temp / uuid.uuid4().hex[:12]
        in_format, out_format, state, error = "", "", DONE, ""

        def report(value: float) -> None:
            item.progress = value

        try:
            context = operations.Context(lambda: item.stop, report)
            context.step(0)
            info = detect(item.source)
            in_format, item.before = info.format, info.size
            operation.check(info)
            item.before = sum(file.stat().st_size for file in operation.inputs(info, job.options))
            work.mkdir(parents=True)
            result = operation.run(info, job.options, work, context)
            context.step(1)
            item.output = paths.publish(result, job.folder or item.source.parent,
                                        operation.name(info, job.options))
            item.after = paths.size(item.output)
            example = next(item.output.iterdir()) if item.output.is_dir() else item.output
            out_format = example.suffix.lstrip(".")
        except Cancelled:
            return CANCELLED, ""
        except Exception as exc:
            log.info("%s failed", item.source, exc_info=True)
            state, error = FAILED, describe(exc)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        options = {key: value for key, value in job.options.items()
                   if key not in operation.secrets}
        self._history.add(operation=job.operation, source=item.source, output=item.output,
                          options=options, in_format=in_format, out_format=out_format,
                          before=item.before, after=item.after, status=state, error=error)
        return state, error

    def _find(self, job_id: str) -> Job:
        for job in self._jobs:
            if job.id == job_id:
                return job
        raise ProcessingError("This job does not exist any more")

    def cancel(self, job_id: str) -> None:
        with self._lock:
            job = self._find(job_id)
            for item in job.items:
                if item.state == QUEUED:
                    item.state = CANCELLED
                elif item.state == RUNNING:
                    item.stop = True
            self._waiting = deque(entry for entry in self._waiting if entry[0] is not job)

    def retry(self, job_id: str) -> None:
        """Run everything of this job again that did not finish."""
        with self._lock:
            job = self._find(job_id)
            for item in job.items:
                if item.state in (FAILED, CANCELLED):
                    item.state, item.progress, item.error, item.stop = QUEUED, 0.0, "", False
                    self._waiting.append((job, item))
        self._staff()

    def remove(self, job_id: str) -> None:
        with self._lock:
            job = self._find(job_id)
            if job.state in ACTIVE:
                raise ProcessingError("Cancel the job before removing it")
            self._jobs.remove(job)

    def clear_finished(self) -> None:
        with self._lock:
            self._jobs = [job for job in self._jobs if job.state in ACTIVE]

    def views(self) -> list[dict[str, Any]]:
        with self._lock:
            return [job.view() for job in self._jobs]

    def output_of(self, job_id: str) -> Path:
        with self._lock:
            for item in self._find(job_id).items:
                if item.output:
                    return item.output
        raise ProcessingError("This job has no finished file")

    def outputs_of(self, job_id: str) -> list[Path]:
        with self._lock:
            return [item.output for item in self._find(job_id).items if item.output]

    def recipe_of(self, job_id: str) -> tuple[str, dict[str, Any]]:
        with self._lock:
            job = self._find(job_id)
            return job.operation, job.options

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._workers > 0 or bool(self._waiting)

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            self._waiting.clear()
            for job in self._jobs:
                for item in job.items:
                    item.stop = True
