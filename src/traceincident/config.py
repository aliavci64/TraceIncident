import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str = "sqlite:///./data/traceincident.db"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(database_url=os.environ.get("TRACEINCIDENT_DATABASE_URL", cls().database_url))
