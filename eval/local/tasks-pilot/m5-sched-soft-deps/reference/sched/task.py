from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    id: str
    duration: int
    deps: tuple = ()
    after: tuple = ()
