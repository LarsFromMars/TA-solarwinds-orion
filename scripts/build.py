"""Build, inspect and package the add-on using the active virtual environment."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'output' / 'TA-solarwinds-orion'
REPORT = ROOT / 'build' / 'appinspect.json'


def run(*args):
    env = dict(os.environ, PIP_CONSTRAINT=str(ROOT / "build-constraints.txt"))
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def main():
    REPORT.parent.mkdir(exist_ok=True)
    version = json.loads((ROOT / 'globalConfig.json').read_text())['meta']['version']
    run(sys.executable, '-m', 'splunk_add_on_ucc_framework', 'build',
        '--source', 'package', '--config', 'globalConfig.json', '--ta-version', version,
        '--python-binary-name', sys.executable)
    run(sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    sys.path.insert(0, str(ROOT))
    from additional_packaging import cleanup_output_files
    cleanup_output_files(str(ROOT / 'output'), 'TA-solarwinds-orion')
    # Inspect the exact archive that will be installed, including packaging checks.
    run(sys.executable, '-m', 'splunk_add_on_ucc_framework', 'package',
        '--path', str(APP), '-o', str(REPORT.parent))
    archive = REPORT.parent / f'TA-solarwinds-orion-{version}.tar.gz'
    inspector = Path(sys.executable).parent / 'splunk-appinspect'
    run(str(inspector), 'inspect', str(archive), '--mode', 'precert',
        '--skip-trusted-libraries-update', '--output-file', str(REPORT))
    summary = json.loads(REPORT.read_text())['summary']
    print(json.dumps(summary, indent=2))
    if any(summary.get(key, 0) for key in ('failure', 'error', 'future_failure')):
        raise SystemExit('AppInspect reported failures; inspect build/appinspect.json.')
    print(f'Installable app: {archive}')


if __name__ == '__main__':
    main()
