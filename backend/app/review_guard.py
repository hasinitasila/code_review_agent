import threading
import time


class ReviewBusyError(Exception):
    """Raised when a review cannot start due to concurrency or cooldown limits."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ReviewGuard:
    """Enforces single-review concurrency and cooldown protection across endpoints."""

    def __init__(self) -> None:
        self._state_lock = threading.Lock()
        self._active = False
        self._last_finished_at: float | None = None

    def acquire(self, cooldown_seconds: float) -> None:
        """Acquire exclusive permission to run a review or raise ReviewBusyError."""
        with self._state_lock:
            if self._active:
                raise ReviewBusyError("A review is already running, please wait.")

            if cooldown_seconds > 0 and self._last_finished_at is not None:
                elapsed = time.monotonic() - self._last_finished_at
                remaining = cooldown_seconds - elapsed
                if remaining > 0:
                    raise ReviewBusyError(
                        f"Please wait {remaining:.1f}s before starting another review."
                    )

            self._active = True

    def release(self, record_cooldown: bool = True) -> None:
        """Release the active review lock and optionally update cooldown timestamp."""
        with self._state_lock:
            self._active = False
            if record_cooldown:
                self._last_finished_at = time.monotonic()

    def reset(self) -> None:
        """Reset guard state (intended for automated tests)."""
        with self._state_lock:
            self._active = False
            self._last_finished_at = None


review_guard = ReviewGuard()
