RETRYABLE = (TimeoutError, ConnectionError)


class RetryPolicy:
    def __init__(self, max_attempts=4, base_delay=0.5, factor=2.0, cap=8.0):
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.factor = factor
        self.cap = cap

    def is_retryable(self, exc):
        return isinstance(exc, RETRYABLE)

    def delay_after(self, failed_attempt):
        """Seconds to wait after the failed_attempt-th call (1-based) failed."""
        return min(self.cap, self.base_delay * self.factor ** (failed_attempt - 1))
