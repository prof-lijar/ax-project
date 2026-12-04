"""Serialize local Agent Server workers around a sheet workflow."""

import asyncio
import fcntl
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path


def acquire_lock(resources, filename, busy_message):
    session = Path(
        os.getenv("AX768_ANSIMK_SESSION_FILE")
        or Path.home() / ".local/share/nexgent/session.json"
    )
    path = session.with_name(filename)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = resources.enter_context(path.open("a"))
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError(busy_message) from None


@asynccontextmanager
async def workflow_lock(filename, busy_message):
    # Serialize roster and master writes across workers. Queue close after acquisition
    # even if the coroutine is cancelled while the worker opens the lock file.
    worker = ThreadPoolExecutor(max_workers=1)
    loop = asyncio.get_running_loop()
    resources = ExitStack()
    try:
        await loop.run_in_executor(
            worker, acquire_lock, resources, filename, busy_message
        )
        yield
    finally:
        try:
            await asyncio.shield(loop.run_in_executor(worker, resources.close))
        finally:
            worker.shutdown(wait=False)
