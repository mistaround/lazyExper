import json
import zipfile
from pathlib import Path

version = json.loads(Path("adapters/dsh/package.json").read_text())["version"]
name = "lazyexper-server-" + version
files = [
    "lazyexper.py",
    "requirements-server.txt",
    "adapters/dsh/fleet.py",
    "adapters/dsh/README.md",
    "adapters/dsh/skills/lazyexper/SKILL.md",
    "docs/MEMORY.md",
    "docs/memory.png",
    "docs/REMOTE.md",
    "docs/SERVER.md",
    "docs/server.png",
    "docs/agent-first.png",
    "docs/project-tabs.png",
    "docs/dsh-remote-follow.png",
    "examples/fleet.json",
    "dist/server/index.html",
    "dist/server/app.js",
    "README.md",
]
files.extend(str(p) for p in Path("server").glob("*.py"))
with zipfile.ZipFile("dist/" + name + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, name + "/" + f)
    plugin = "mistaround-dsh-plugin-lazyexper-" + version + ".tgz"
    z.write("dist/" + plugin, name + "/" + plugin)
