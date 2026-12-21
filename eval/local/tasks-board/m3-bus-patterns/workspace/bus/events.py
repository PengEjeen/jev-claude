from dataclasses import dataclass, field


@dataclass(frozen=True)
class Event:
    name: str
    payload: dict = field(default_factory=dict)
