import json
import zipfile
from pathlib import Path

version = json.loads(Path("adapters/dsh/package.json").read_text())["version"]
name = "lazyexper-server-" + version
files = [
    "app_cli.py",
    "requirements-server.txt",
    "adapters/dsh/README.md",
    "adapters/dsh/skills/lazyexper/SKILL.md",
    "docs/MEMORY.md",
    "docs/HISTORY.md",
    "docs/ROADMAP.md",
    "docs/ROADMAP-original.md",
    "docs/CAPTURE.md",
    "docs/inbox.png",
    "docs/SERVER.md",
    "dist/server/index.html",
    "dist/server/app.js",
    "README.md",
]
files.extend(str(p) for p in Path("server").glob("*.py") if p.name != "sync.py")
with zipfile.ZipFile("dist/" + name + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, name + "/" + f)
    plugin = "mistaround-dsh-plugin-lazyexper-" + version + ".tgz"
    z.write("dist/" + plugin, name + "/" + plugin)
