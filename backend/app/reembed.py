"""Re-embed every chunk with a different embedder, or report what that would do.

Run it as a dry run first; it writes nothing:

    python -m app.reembed --dry-run
    python -m app.reembed --write

Reads only switch to the new vectors once every chunk has one, and EMBEDDING_BACKEND is the
rollback: setting it back to "hashed" restores the old path with nothing lost, because the old
vectors are still in the original column.
"""

from __future__ import annotations

import argparse
import json

from app.config import settings
from app.embedding import build_embedder
from app.store_pg import build_store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the new vectors")
    parser.add_argument("--dry-run", action="store_true", help="report counts and write nothing (default)")
    parser.add_argument("--backend", default="bge", help="embedder to re-embed with (default bge)")
    args = parser.parse_args()

    store = build_store(settings)
    store.set_embedder(build_embedder(settings.embedding_backend))
    embedder = build_embedder(args.backend)
    before = store.embedding_state()
    result = store.reembed_chunks(embedder, dry_run=not args.write)
    print(json.dumps({"before": before, "result": result}, indent=2))
    if not args.write:
        print("\nNothing was written. Re-run with --write to migrate, then set "
              f"EMBEDDING_BACKEND={args.backend} on the service.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
