"""Finished answers of the pages kept in memory. The data changes only when the database is rebuilt or an AI answer
is added or deleted, so between two changes every page needs to be worked out once."""
from __future__ import annotations

import re
import threading
from collections import OrderedDict

from fastapi import Response

LIMIT = 64_000_000  # bytes, all answers together
# pages made only from the database, the promises file and the stored AI answers; anything else is never kept
PAGES = re.compile(r"/api/(meta|sessions|overview|trending|terms_topics|seats|deputies|parties|party|bills|bill|votes|promises|search"
                   r"|(topic|deputy|speech|vote)/[^/]+)")


class Answers:
    def __init__(self, limit: int = LIMIT):
        self.limit, self.size = limit, 0
        self.kept: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self.sign = None
        self.lock = threading.Lock()

    def get(self, key: str, sign) -> tuple[bytes, str] | None:
        with self.lock:
            if sign != self.sign:  # the data changed: nothing kept is valid any more
                self.kept.clear()
                self.size, self.sign = 0, sign
            hit = self.kept.get(key)
            if hit:
                self.kept.move_to_end(key)
            return hit

    def put(self, key: str, sign, body: bytes, kind: str) -> None:
        with self.lock:
            if sign != self.sign or key in self.kept or len(body) > self.limit // 4:
                return  # worked out from data that has changed meanwhile, or too big to keep
            self.kept[key] = (body, kind)
            self.size += len(body)
            while self.size > self.limit:
                self.size -= len(self.kept.popitem(last=False)[1][0])


def install(app, sign) -> Answers:
    """`sign` returns a value that differs whenever the data does. Install before any middleware that must see every
    request: the one added last runs first."""
    from starlette.concurrency import run_in_threadpool

    store = Answers()

    @app.middleware("http")
    async def answers(request, call_next):
        if request.method != "GET" or not PAGES.fullmatch(request.url.path):
            return await call_next(request)
        key = f"{request.url.path}?{request.url.query}"
        now = await run_in_threadpool(sign)  # taken before the work, so data that changes during it is noticed
        hit = store.get(key, now)
        if hit:
            return Response(hit[0], media_type=hit[1])
        resp = await call_next(request)
        if resp.status_code != 200:
            return resp
        body = b"".join([part async for part in resp.body_iterator])
        kind = resp.headers.get("content-type", "application/json")
        store.put(key, now, body, kind)
        return Response(body, media_type=kind)

    return store
