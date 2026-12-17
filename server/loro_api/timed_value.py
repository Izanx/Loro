"""A value remembered for a few seconds: for counts that are slow to work out and asked for often."""

from __future__ import annotations

from typing import Generic, TypeVar

T = TypeVar("T")


class TimedValue(Generic[T]):
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._value: tuple[float, T] | None = None

    def get(self, now: float) -> T | None:
        """The value if it is still fresh at `now` (a monotonic time), else None."""
        if self._value is None or now - self._value[0] >= self.seconds:
            return None
        return self._value[1]

    def set(self, now: float, value: T) -> None:
        self._value = (now, value)

    def clear(self) -> None:
        self._value = None
