from dataclasses import dataclass


@dataclass(frozen=True)
class Record:
    ts: str
    method: str
    path: str
    status: int
    ms: float
