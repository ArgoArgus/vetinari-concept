"""The supervisor: a few long-lived worker processes, one call at a time each.

A call that overruns its timeout gets its worker killed and replaced (a hung
query or a busy pandas loop can't be interrupted any other way); the other
workers keep serving. The supervisor never imports widget code itself.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing as mp
import os
import time

from . import worker

log = logging.getLogger("widgets.pool")
CTX = mp.get_context("spawn")


class Busy(Exception):
    pass


class Timeout(Exception):
    pass


class Crashed(Exception):
    pass


class _Worker:
    def __init__(self, n: int):
        self.n = n
        self.start()

    def start(self):
        parent, child = CTX.Pipe()
        self.conn = parent
        self.proc = CTX.Process(target=worker.main, args=(child,), name=f"widget-worker-{self.n}", daemon=True)
        self.proc.start()
        child.close()
        self.started = time.time()
        log.info("worker %s started (pid %s)", self.n, self.proc.pid)

    def kill(self):
        try:
            self.proc.kill()
            self.proc.join(5)
        except Exception:
            pass
        try:
            self.conn.close()
        except Exception:
            pass

    def restart(self):
        self.kill()
        self.start()


class Pool:
    def __init__(self, size: int | None = None, max_queue: int = 20):
        self.size = size or int(os.environ.get("WIDGETS_WORKERS", "2"))
        self.max_queue = max_queue
        self.waiting = 0
        self.idle: asyncio.Queue[_Worker] | None = None
        self.workers: list[_Worker] = []

    async def start(self):
        self.idle = asyncio.Queue()
        for n in range(self.size):
            w = await asyncio.to_thread(_Worker, n)
            self.workers.append(w)
            self.idle.put_nowait(w)

    async def stop(self):
        for w in self.workers:
            await asyncio.to_thread(w.kill)

    def _exchange(self, w: _Worker, op: str, req: dict, timeout: float):
        w.conn.send((op, req))
        if not w.conn.poll(timeout):
            raise Timeout()
        return w.conn.recv()

    async def call(self, op: str, req: dict, timeout: float) -> dict:
        """Send one request to a free worker; {"ok": ...} or {"error": {...}}."""
        assert self.idle is not None
        if self.waiting >= self.max_queue:
            raise Busy()
        self.waiting += 1
        try:
            w = await self.idle.get()
        finally:
            self.waiting -= 1
        try:
            return await asyncio.to_thread(self._exchange, w, op, req, timeout)
        except Timeout:
            log.warning("worker %s: %s %s took longer than %ss; restarting it", w.n, op, req.get("name", ""), timeout)
            await asyncio.to_thread(w.restart)
            raise
        except (EOFError, OSError, BrokenPipeError) as e:
            log.warning("worker %s died during %s (%s); restarting it", w.n, op, e)
            await asyncio.to_thread(w.restart)
            raise Crashed() from None
        finally:
            self.idle.put_nowait(w)

    async def recycle(self):
        """Replace every worker (e.g. after the helpers changed), one at a time."""
        assert self.idle is not None
        for _ in range(self.size):
            w = await self.idle.get()
            await asyncio.to_thread(w.restart)
            self.idle.put_nowait(w)
