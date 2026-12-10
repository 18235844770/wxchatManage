from __future__ import annotations

import queue
import threading
import uuid

from app.core.timeutil import now_ms


class EventBus:
    def __init__(self) -> None:
        self._queues: list[queue.Queue] = []
        self._lock = threading.Lock()

    def publish(self, event_type: str, payload: dict) -> dict:
        event = {
            "event_id": uuid.uuid4().hex,
            "type": event_type,
            "timestamp": now_ms(),
            "payload": payload,
        }
        with self._lock:
            queues = list(self._queues)
        for item in queues:
            try:
                item.put_nowait(event)
            except queue.Full:
                continue
        return event

    def subscribe(self) -> queue.Queue:
        item: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._queues.append(item)
        return item

    def unsubscribe(self, item: queue.Queue) -> None:
        with self._lock:
            if item in self._queues:
                self._queues.remove(item)


bus = EventBus()
