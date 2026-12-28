import importlib.util
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "rpw_to_fees.py"


def _run(env_xlsx, *args):
    import os
    env = dict(os.environ, RPW_XLSX=str(env_xlsx), PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


def _csv(tmp_path, period):
    p = tmp_path / "rows.csv"
    p.write_text("period,source_code,destination_code,firm,cc1 total cost %,speed actual\n"
                 f"{period},USA,MEX,Remitly,5,Same day\n")
    return p


def test_check_passes_when_csv_is_latest_quarter(tmp_path):
    r = _run(_csv(tmp_path, "2025_3Q"), "--check")
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_fails_when_source_has_newer_quarter(tmp_path):
    r = _run(_csv(tmp_path, "2025_4Q"), "--check")
    assert r.returncode == 1 and "FAIL" in r.stdout


def test_check_fails_without_xlsx_unless_offline(tmp_path):
    missing = tmp_path / "nope.xlsx"
    assert _run(missing, "--check").returncode == 1
    assert _run(missing, "--check", "--offline").returncode == 0
