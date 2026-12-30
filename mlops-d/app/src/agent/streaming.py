import asyncio
import time
from dataclasses import dataclass, field


STREAM_TTL_SECONDS = 600


@dataclass
class StreamState:
    events: list[dict] = field(default_factory=list)
    next_event_id: int = 1
    finished: bool = False
    finished_at: float | None = None
    condition: asyncio.Condition = field(
        default_factory=asyncio.Condition
    )


_streams: dict[str, StreamState] = {}


def cleanup_expired_streams():
    now = time.monotonic()

    expired = [
        request_id
        for request_id, state in _streams.items()
        if (
            state.finished
            and state.finished_at is not None
            and now - state.finished_at >= STREAM_TTL_SECONDS
        )
    ]

    for request_id in expired:
        _streams.pop(request_id, None)


def create_stream(request_id: str) -> StreamState:
    cleanup_expired_streams()

    state = StreamState()
    _streams[request_id] = state
    return state


def get_stream(request_id: str) -> StreamState | None:
    cleanup_expired_streams()
    return _streams.get(request_id)


async def publish_event(
    request_id: str,
    event: str,
    data: dict,
):
    state = get_stream(request_id)

    if state is None:
        return

    async with state.condition:
        state.events.append({
            "id": state.next_event_id,
            "event": event,
            "data": data,
        })

        state.next_event_id += 1
        state.condition.notify_all()


async def finish_stream(request_id: str):
    state = get_stream(request_id)

    if state is None:
        return

    async with state.condition:
        state.finished = True
        state.finished_at = time.monotonic()
        state.condition.notify_all()


async def read_events(
    request_id: str,
    last_event_id: int,
    timeout: float = 15,
):
    state = get_stream(request_id)

    if state is None:
        return [], True

    async with state.condition:
        try:
            await asyncio.wait_for(
                state.condition.wait_for(
                    lambda: (
                        any(
                            event["id"] > last_event_id
                            for event in state.events
                        )
                        or state.finished
                    )
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return [], False

        events = [
            event
            for event in state.events
            if event["id"] > last_event_id
        ]

        return events, state.finished


def remove_stream(request_id: str):
    _streams.pop(request_id, None)
