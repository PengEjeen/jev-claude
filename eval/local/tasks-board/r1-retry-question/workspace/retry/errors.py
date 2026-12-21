class GiveUp(Exception):
    """Raised when every allowed call failed with a retryable error."""

    def __init__(self, attempts, last_error):
        super().__init__("gave up after %d attempts: %r" % (attempts, last_error))
        self.attempts = attempts
        self.last_error = last_error
