import time

from .errors import GiveUp
from .policy import RetryPolicy


def run(fn, policy=None, sleep=time.sleep):
    policy = policy or RetryPolicy()
    attempt = 0
    while True:
        attempt += 1
        try:
            return fn()
        except Exception as exc:
            if not policy.is_retryable(exc):
                raise
            if attempt >= policy.max_attempts:
                raise GiveUp(attempt, exc) from exc
            sleep(policy.delay_after(attempt))
