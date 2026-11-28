"""Usage: python scripts/build_db.py <dbname>
Creates the database if needed and applies db/*.sql in order. Run once per fresh database (e.g. `rested` for pilot data)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402

if len(sys.argv) != 2:
    sys.exit(__doc__)
db.build(sys.argv[1])
print(f"built {sys.argv[1]}")
