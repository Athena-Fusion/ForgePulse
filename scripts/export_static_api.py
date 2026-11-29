"""Generate a complete offline snapshot before replacing the existing export."""
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from forgepulse_api import __version__
from forgepulse_api.services.case_loader import list_available_cases, load_case_manifest
from forgepulse_api.services.diagnosis import build_diagnosis
from forgepulse_api.services.report_writer import render_markdown_report


def main():
    public = ROOT / "app" / "frontend" / "public"
    public.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=public.parent) as tmp:
        stage = Path(tmp) / "api"
        stage.mkdir()
        cases = []
        for case_id in list_available_cases():
            manifest = load_case_manifest(case_id)
            keys = ("case_id", "title", "title_zh", "industry", "line", "station")
            cases.append({key: manifest.get(key, "") for key in keys})
            case_dir = stage / "cases" / case_id
            case_dir.mkdir(parents=True)
            diagnosis = build_diagnosis(case_id, reasoning="off")
            (case_dir / "diagnosis.json").write_text(
                json.dumps(diagnosis.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
            (case_dir / "report.md").write_text(render_markdown_report(diagnosis), encoding="utf-8")

        (stage / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
        health = {"status": "ok", "version": __version__, "provider_mode": "offline", "open_mode": True}
        (stage / "health.json").write_text(json.dumps(health), encoding="utf-8")
        shutil.copyfile(ROOT / "data" / "fault_modes.json", stage / "fault-modes.json")
        destination = public / "api"
        previous = Path(tmp) / "previous"
        if destination.exists():
            destination.rename(previous)
        try:
            stage.rename(destination)
        except OSError:
            if previous.exists():
                previous.rename(destination)
            raise
    print(f"Exported {len(cases)} cases to {destination}")


if __name__ == "__main__":
    main()
