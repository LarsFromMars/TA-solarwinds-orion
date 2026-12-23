"""Build a clean submission archive from tracked app files in the working tree."""
import argparse
import configparser
import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
APP = "TA-solarwinds-orion"
CONFIG = "appserver/static/js/build/globalConfig.json"
SDK_SHA256 = "513ed795ba7bc18bc51baa0a7b6ceb27028e4eb227018c111da27658930a364e"


def check_path(name):
    path = PurePosixPath(name.lower())
    if (path.is_absolute() or set(path.parts) & {"..", "local", "__pycache__"}
            or path.name.endswith((".pyc", ".pyo")) or path.name == "local.meta"):
        raise ValueError(f"Unsafe or runtime-only file: {name}")


def verify(archive):
    with tarfile.open(archive, "r:gz") as package:
        for entry in package:
            check_path(entry.name)
            if not entry.isfile() or not entry.name.startswith(APP + "/"):
                raise ValueError(entry.name)
        conf = configparser.ConfigParser(interpolation=None)
        conf.read_string(package.extractfile(APP + "/default/app.conf").read().decode())
        ui = json.load(package.extractfile(APP + "/" + CONFIG))
        if not conf.getboolean("package", "check_for_updates") or ui["meta"]["checkForUpdates"] is not True:
            raise ValueError("Update checks must be enabled for public submission")


def build(wheel):
    version = (ROOT / "VERSION").read_text().splitlines()[0]
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "appserver", "bin",
        "default", "lib", "lookups", "metadata", "README", "static", "app.manifest",
        "README.md", "VERSION"], cwd=ROOT).decode().split("\0")
    files = {}
    for name in filter(None, paths):
        check_path(name)
        if wheel and name.startswith(("lib/splunklib/", "lib/splunk_sdk-")):
            continue
        files[name] = (ROOT / name).read_bytes()
    if wheel:
        data = wheel.read_bytes()
        if hashlib.sha256(data).hexdigest() != SDK_SHA256:
            raise ValueError("Expected the official splunk-sdk 3.0.2 wheel")
        with zipfile.ZipFile(io.BytesIO(data)) as sdk:
            for name in sdk.namelist():
                check_path(name)
                if not name.endswith("/"):
                    files["lib/" + name] = sdk.read(name)
        for name in ("default/inputs.conf", "default/restmap.conf"):
            files[name] = files[name].replace(b"python.required = 3.9, 3.13", b"python.required = 3.13")
        files["lib/requirements.txt"] = files["lib/requirements.txt"].replace(
            b"splunk-sdk==2.1.1", b"splunk-sdk==3.0.2")
    suffix = "-py313" if wheel else ""
    output = ROOT / "release" / f"{APP}-{version}{suffix}.tar.gz"
    output.parent.mkdir(exist_ok=True)
    temp = output.with_suffix(".partial")
    with tarfile.open(temp, "w:gz") as package:
        for name, data in sorted(files.items()):
            entry = tarfile.TarInfo(APP + "/" + name)
            entry.size = len(data)
            package.addfile(entry, io.BytesIO(data))
    verify(temp)
    temp.replace(output)
    print(output, len(files), "files verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk-wheel", type=Path, help="Use SDK 3.0.2 for Python 3.13 only")
    build(parser.parse_args().sdk_wheel)
