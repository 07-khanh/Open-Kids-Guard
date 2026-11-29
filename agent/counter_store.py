"""Atomic protected counter/anchor persistence, independent of backend databases."""
import json
import os
import tempfile

from agent.time_enforcer import CounterState


class CounterStore:
    def __init__(self, path, protection):
        self.path, self.protection = path, protection

    def load(self):
        # Missing/corrupt state never implies a fresh quota. Provision explicitly.
        return CounterState.restore(json.loads(self.protection.unprotect(self.path.read_bytes())))

    def save(self, state):
        data = self.protection.protect(json.dumps(state.dump(), allow_nan=False).encode())
        descriptor, temporary = tempfile.mkstemp(dir=self.path.parent, prefix=".counter-")
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
