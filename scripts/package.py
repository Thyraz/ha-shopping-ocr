"""Package the integration and its built card for a Marketplace release."""

import json
import subprocess
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "shopping_ocr"
CARD = Path("www/shopping-ocr-card.js")


def main() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    marketplace = json.loads((ROOT / "hacs.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    if manifest["version"] != project["version"]:
        raise ValueError("The manifest and project versions must match")
    if not marketplace["zip_release"] or marketplace["filename"] != "shopping_ocr.zip":
        raise ValueError("Expected a shopping_ocr.zip release in hacs.json")

    # Only the compiled card may come from outside the tracked integration files.
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "."], cwd=COMPONENT
    )
    files = [Path(name.decode()) for name in tracked.split(b"\0") if name]
    if Path("manifest.json") not in files or CARD in files:
        raise ValueError("Expected a tracked manifest and an untracked card build")

    output = ROOT / "dist" / marketplace["filename"]
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w") as archive:
        for path in sorted([*files, CARD]):
            source = COMPONENT / path
            if source.is_symlink() or source.suffix not in {
                ".py",
                ".json",
                ".png",
                ".js",
            }:
                raise ValueError(f"Unexpected file in the release: {path}")
            # Use fixed timestamps and permissions for reproducible builds.
            entry = ZipInfo(path.as_posix())
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.read_bytes(), compress_type=ZIP_DEFLATED)
    print(f"Built {output.relative_to(ROOT)} ({manifest['version']})")


if __name__ == "__main__":
    main()
