"""Template: a fixed pool of workers draining a queue inside a TaskGroup.

Copy the shape: the pool owns its queue and lifecycle; callers submit jobs and call
close(), which queues one None per worker so each drain loop ends on its own exit
condition. A failing job cancels the other workers through the TaskGroup and
surfaces from run_workers() instead of being lost.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(slots=True, kw_only=True, frozen=True)
class Job:
    name: str


@runtime_checkable
class JobHandler(Protocol):
    async def handle_job(self, job: Job) -> None: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class WorkerPoolOptions:
    worker_count: int = 4


def create_job_queue() -> asyncio.Queue[Job | None]:
    return asyncio.Queue()


@dataclass(slots=True, kw_only=True, frozen=True)
class WorkerPool:
    job_handler: JobHandler
    pool_options: WorkerPoolOptions = field(default_factory=WorkerPoolOptions)
    job_queue: asyncio.Queue[Job | None] = field(default_factory=create_job_queue)

    async def submit_job(self, job: Job) -> None:
        await self.job_queue.put(job)

    async def close(self) -> None:
        for _ in range(self.pool_options.worker_count):
            await self.job_queue.put(None)

    async def drain_jobs(self) -> None:
        while job := await self.job_queue.get():
            await self.job_handler.handle_job(job)

    async def run_workers(self) -> None:
        async with asyncio.TaskGroup() as task_group:
            for _ in range(self.pool_options.worker_count):
                task_group.create_task(self.drain_jobs())
