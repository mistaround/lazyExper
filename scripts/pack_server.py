import json
import zipfile
from pathlib import Path

version = json.loads(Path("adapters/dsh/package.json").read_text())["version"]
name = "lazyexper-server-" + version
files = [
    "app_cli.py",
    "docs/DEPLOY.md",
    "docs/RESEARCH.md",
    "server/prompts/research.md",
    "requirements-server.txt",
    "adapters/dsh/README.md",
    "adapters/dsh/skills/lazyexper/SKILL.md",
    "docs/MEMORY.md",
    "docs/HISTORY.md",
    "AGENTS.md",
    "docs/HANDOFF.md",
    "docs/VISION.md",
    "docs/ARCHITECTURE.md",
    "docs/DECISIONS.md",
    "docs/DEVELOPMENT.md",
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
    z.write("scripts/lazyexper", name + "/lazyexper")
    for f in files:
        z.write(f, name + "/" + f)
    for package in ("mistaround-dsh-plugin-lazyexper-", "mistaround-lazyexper-"):
        artifact = package + version + ".tgz"
        z.write("dist/" + artifact, name + "/" + artifact)
