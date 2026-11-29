"""Package only public dashboard assets and the persistent JSON database."""
import json
import shutil
from pathlib import Path
from .engine import ROOT, empty_db, seed, atomic_json


def build(root=ROOT):
    db_path = root / "data/vehicles.json"
    if not db_path.exists():
        db = empty_db()
        seed(db)
        atomic_json(db_path, db)
    db = json.loads(db_path.read_text())
    if db.get("schema_version") != 1:
        raise ValueError("Unsupported database schema")
    dist = root / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    shutil.copytree(root / "web", dist)
    (dist / "data").mkdir()
    shutil.copy2(db_path, dist / "data/vehicles.json")
    (dist / ".nojekyll").touch()
    print(f"Built {dist} with {len(db['vehicles'])} VIN records")


if __name__ == "__main__":
    build()
