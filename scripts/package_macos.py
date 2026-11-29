"""Build an offline Apple Silicon distribution using a relocatable CPython 3.11."""
import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "app/frontend"
sys.path.insert(0, str(ROOT / "app/backend"))
from forgepulse_api import __version__

EXAMPLES = ("airflow_case", "coating_line_case", "conflicting_evidence_case",
            "drive_resistance_case", "incomplete_evidence_case")


def copy_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def copy_sources(source, target, suffixes):
    for item in source.rglob("*"):
        if item.is_file() and item.suffix in suffixes and not any(
            part.startswith(".") or part == "__pycache__" for part in item.relative_to(source).parts
        ):
            copy_file(item, target / item.relative_to(source))


def copy_runtime(target):
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Darwin", "arm64", (3, 11)):
        raise SystemExit("Use a macOS arm64 Python 3.11 virtual environment.")
    base = Path(sys.base_prefix).resolve()
    if not (base / "BUILD").is_file():
        raise SystemExit("A relocatable python-build-standalone installation is required.")
    copy_file(base / "bin/python3.11", target / "bin/python3.11")
    copy_file(base / "BUILD", target / "BUILD")
    shutil.copytree(base / "lib", target / "lib", ignore=shutil.ignore_patterns(
        "site-packages", "*.pyc", "__pycache__", "config-*", "pkgconfig", "ensurepip", "idlelib", "test", "tests"))
    return target / "lib/python3.11/site-packages"


def copy_dependencies(target):
    """Copy the installed runtime dependency closure, with its distribution licenses."""
    purelib = Path(sysconfig.get_paths()["purelib"]).resolve()
    pending = ["fastapi", "uvicorn", "pydantic"]
    included = {}
    while pending:
        dist = metadata.distribution(pending.pop())
        name = dist.metadata["Name"]
        if name in included:
            continue
        included[name] = dist.version
        for spec in dist.requires or []:
            req = Requirement(spec)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                pending.append(req.name)
        if not dist.files:
            raise ValueError(f"Missing file manifest for {name}")
        for entry in dist.files:
            path = Path(entry)
            if ".." in path.parts or path.is_absolute() or "__pycache__" in path.parts:
                continue
            if path.suffix == ".pyc" or path.name in {"direct_url.json", "RECORD"}:
                continue
            source = Path(dist.locate_file(entry)).resolve()
            if not source.is_relative_to(purelib) or not source.is_file():
                raise ValueError(f"Unexpected installed file in {name}: {path}")
            copy_file(source, target / path)
    return included


def copy_product(program):
    # All content roots are selected explicitly. Private imports, audit logs and
    # working virtual environments live outside these paths.
    for name in ("README.md", "Dockerfile", ".dockerignore", ".env.example", "app/backend/pyproject.toml"):
        copy_file(ROOT / name, program / name)
    for folder, suffixes in {
        "app/backend/forgepulse_api": {".py"}, "app/backend/tests": {".py"},
        "app/frontend/src": {".ts", ".tsx", ".css", ".json"}, "app/frontend/scripts": {".mjs"},
        "schemas": {".json"}, "agent/prompts": {".md", ".txt"}, "docs": {".md"},
    }.items():
        copy_sources(ROOT / folder, program / folder, suffixes)
    for name in ("package.json", "package-lock.json", "index.html", "tsconfig.json", "vite.config.ts",
                 "vitest.config.ts", "README.md", ".env.example"):
        copy_file(FRONTEND / name, program / "app/frontend" / name)
    for name in ("evaluate_pilot.py", "PILOT_BLIND_REVIEW.md", "evaluate_cases.py", "golden_cases.json",
                 "rubric.md", "PUBLIC_COATING_REVIEW.md", "replay_megtec.py", "replay_public_incidents.py"):
        copy_file(ROOT / "evaluation" / name, program / "evaluation" / name)
    for name in ("export_static_api.py", "generate_sample_reports.py", "case_cli.py", "verify_agent.py"):
        copy_file(ROOT / "scripts" / name, program / "scripts" / name)
    copy_file(ROOT / "scripts/package_macos.py", program / "scripts/package_macos.py")
    for name in ("启动 ForgePulse.command", "使用说明.md", "launch.py"):
        copy_file(ROOT / "scripts/macos" / name, program / "scripts/macos" / name)
    copy_file(ROOT / "data/fault_modes.json", program / "data/fault_modes.json")
    for folder in EXAMPLES:
        relative = Path("data/samples") / folder
        manifest = json.loads((ROOT / relative / "case_manifest.json").read_text())
        for name in {"case_manifest.json", "golden_expectations.json", *manifest["files"].values()}:
            if Path(name).name != name:
                raise ValueError(f"Unexpected sample path: {name}")
            copy_file(ROOT / relative / name, program / relative / name)
    dist = FRONTEND / "dist"
    if (dist / "api").exists():
        raise ValueError("Expected a live API build")
    copy_file(dist / "index.html", program / "app/frontend/dist/index.html")
    copy_sources(dist / "assets", program / "app/frontend/dist/assets", {".css", ".js"})
    for package in ("react", "react-dom", "scheduler", "lucide-react", "vite"):
        notice = "LICENSE.md" if package == "vite" else "LICENSE"
        copy_file(FRONTEND / "node_modules" / package / notice, program / "licenses" / f"{package}.txt")


def main():
    subprocess.run(["npm", "run", "build"], cwd=FRONTEND, check=True,
                   env={**os.environ, "VITE_LIVE_API": "true", "VITE_STATIC_API": "false"})
    subprocess.run(["npm", "run", "smoke"], cwd=FRONTEND, check=True)
    edition = f"ForgePulse-{__version__}"
    destination = ROOT / "deliverables"
    destination.mkdir(exist_ok=True)
    output = destination / f"{edition}-macOS-arm64.zip"
    with TemporaryDirectory(dir=destination) as temp:
        staging = Path(temp)
        folder = staging / edition
        program = folder / "program"
        packages = copy_dependencies(copy_runtime(program / "runtime"))
        copy_product(program)
        for name in ("启动 ForgePulse.command", "使用说明.md"):
            copy_file(ROOT / "scripts/macos" / name, folder / name)
        copy_file(ROOT / "scripts/macos/launch.py", program / "launch.py")
        (program / "licenses/versions.json").write_text(json.dumps(
            {"ForgePulse": __version__, "CPython": platform.python_version(), "packages": packages},
            indent=2, sort_keys=True) + "\n")
        archive = staging / "release.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for item in sorted(folder.rglob("*")):
                if item.is_file():
                    bundle.write(item, item.relative_to(staging))
        archive.replace(output)
    print(output)


if __name__ == "__main__":
    main()
