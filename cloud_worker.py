"""Linux cloud entrypoint: fail closed if persistent state is not mounted."""
import argparse
import os
from pathlib import Path
import signal
import sys
import tempfile

import finyups
from setup_finyups import DEFAULTS, validate

DATA = Path("/data")
DATABASE = DATA / "finyups.sqlite3"

def is_data_mount(mountinfo, path=DATA):
    """Match the actual mount target (including Linux bind mounts)."""
    return any(len(parts := line.split()) >= 5 and parts[4] == str(path)
               for line in mountinfo.splitlines())

def prepare(environ=None, data=DATA, mountinfo=None):
    env = os.environ if environ is None else environ
    # Do not consume a baked-in .env even if one were accidentally included.
    values = {**DEFAULTS, **{key: env[key] for key in DEFAULTS if key in env}}
    if values["FINYUPS_DATABASE"] != str(data / "finyups.sqlite3"):
        raise ValueError("Cloud database must use /data/finyups.sqlite3.")
    info = Path("/proc/self/mountinfo").read_text() if mountinfo is None else mountinfo
    if not is_data_mount(info, data):
        raise ValueError("Persistent volume not mounted at /data; refusing ephemeral state.")
    validate(values, worker=True)
    with tempfile.TemporaryFile(dir=data):
        pass
    return values

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Offline readiness check; does not contact Telegram.")
    args = parser.parse_args()
    try:
        values = prepare()
    except Exception as exc:
        # Only print known safe messages; configuration parsing exceptions may include private values.
        safe = {
            "Cloud database must use /data/finyups.sqlite3.",
            "Persistent volume not mounted at /data; refusing ephemeral state.",
        }
        print(str(exc) if str(exc) in safe else
              f"Cloud worker readiness check failed ({type(exc).__name__}). Check runtime secrets and volume permissions.",
              file=sys.stderr, flush=True)
        return 2
    if args.check:
        print("PASS: cloud configuration and writable persistent volume. No live requests made.")
        return 0
    import fcntl
    # Same-volume duplicate processes must not poll together.
    os.umask(0o077)
    with (DATA / ".worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another worker owns this volume; refusing duplicate polling.", file=sys.stderr)
            return 2
        os.environ.update(values)
        def shutdown(_signum, _frame):
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, shutdown)
        print("FinYups worker starting with persistent SQLite storage. Dashboard disabled.", flush=True)
        sys.argv = ["finyups.py", "run"]
        finyups.main()
    return 0

if __name__ == "__main__":
    sys.exit(main())
