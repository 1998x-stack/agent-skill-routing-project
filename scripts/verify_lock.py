"""Check the installed exact version lock, without reading secrets or network access."""
from importlib.metadata import version
from pathlib import Path

LOCK=Path(__file__).resolve().parents[1]/"requirements-ci.lock"


def main():
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        name,expected=line.split("==")
        actual=version(name)
        if actual!=expected:
            raise SystemExit(f"dependency drift: {name} expected {expected}, installed {actual}")
    print("Exact dependency versions verified.")


if __name__=="__main__":
    main()
