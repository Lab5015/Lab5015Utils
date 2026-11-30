"""Who is driving the chiller of this machine.

A program steering the chiller (box temperature PID, temperature scans) takes
the lock; while it is held the box monitor page shows the data but refuses
its own commands. The lock is a small JSON file in ``var/state`` with owner,
pid and start time; a lock whose process is gone (e.g. killed with -9) is
ignored.

Use::

    with ChillerLock("lab5015-box-temp-pid"):
        ...                     # drive the chiller

or ``lock.acquire()`` / ``lock.release()``.
"""
import json
import os
import time

from .. import config
from ..errors import Lab5015Error

LOCK_NAME = "chiller_control.json"


def lock_path():
    return config.state_file(LOCK_NAME)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    except (TypeError, ValueError):
        return False
    return True


def holder():
    """The current holder as a dict (owner, pid, since), or None."""
    try:
        info = json.loads(lock_path().read_text())
    except (OSError, ValueError):
        return None
    return info if _alive(info.get("pid")) else None


class ChillerLock:
    def __init__(self, owner):
        self.owner = owner
        self.held = False

    def acquire(self):
        current = holder()
        if current is not None and int(current["pid"]) != os.getpid():
            raise Lab5015Error(f"the chiller is driven by {current.get('owner')} (pid {current.get('pid')})")
        path = lock_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"owner": self.owner, "pid": os.getpid(), "since": time.time()}))
        tmp.replace(path)
        self.held = True
        return self

    def release(self):
        if self.held:
            current = holder()
            if current is not None and int(current["pid"]) == os.getpid():
                lock_path().unlink(missing_ok=True)
            self.held = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
