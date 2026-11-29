"""Package only public dashboard assets and the persistent JSON database."""
import json
import hashlib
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
    # Pages caches static assets. Change their URLs when the code changes so an
    # ordinary reload cannot combine a new HTML page with an old application.
    def version(name):
        return hashlib.sha256((dist / name).read_bytes()).hexdigest()[:12]
    app = dist / "app.js"
    app.write_text(app.read_text().replace("'./model.mjs'", f"'./model.mjs?v={version('model.mjs')}'"))
    css = dist / "styles.css"
    css.write_text(css.read_text().replace("'./tokens.css'", f"'./tokens.css?v={version('tokens.css')}'"))
    index = dist / "index.html"
    index.write_text(index.read_text().replace('src="app.js"', f'src="app.js?v={version("app.js")}"').replace('href="styles.css"', f'href="styles.css?v={version("styles.css")}"'))
    (dist / "data").mkdir()
    shutil.copy2(db_path, dist / "data/vehicles.json")
    (dist / ".nojekyll").touch()
    print(f"Built {dist} with {len(db['vehicles'])} VIN records")


if __name__ == "__main__":
    build()
