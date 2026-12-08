import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from traceincident.evaluation.schemas import EvaluationResult


class EvaluationWriter:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.initialized = False

    def __call__(self, result: EvaluationResult) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        path: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".evaluation-",
                delete=False,
            ) as temporary:
                path = Path(temporary.name)
                temporary.write(result.model_dump_json(indent=2) + "\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            if self.initialized:
                os.replace(path, self.path)
            else:
                os.link(path, self.path)
                self.initialized = True
        finally:
            if path is not None:
                path.unlink(missing_ok=True)
