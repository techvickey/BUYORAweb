#!/usr/bin/env python3
"""
Launcher for Django development server in AI Studio container.
Safely consumes extra CLI arguments passed by npm / container control plane.
Self-heals by installing Django and Pillow wheels from PyPI into a local .pylibs
directory (with /tmp fallback if .pylibs is not writable), verifying native
shared libraries such as PIL._imaging on every startup.
"""
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOCAL_PYLIBS_DIR = BASE_DIR / ".pylibs"
FALLBACK_PYLIBS_DIR = Path("/tmp/.buyora_pylibs")


def _active_pylibs_dirs():
    dirs = []
    if FALLBACK_PYLIBS_DIR.is_dir():
        dirs.append(FALLBACK_PYLIBS_DIR)
    if LOCAL_PYLIBS_DIR.is_dir():
        dirs.append(LOCAL_PYLIBS_DIR)
    return dirs


def _add_pylibs_to_path():
    # Insert fallback first if present so freshly healed wheels shadow any stale local copies
    for d in reversed(_active_pylibs_dirs()):
        d_str = str(d)
        if d_str in sys.path:
            sys.path.remove(d_str)
        sys.path.insert(0, d_str)


def _get_writable_pylibs_dir() -> Path:
    for candidate in (LOCAL_PYLIBS_DIR, FALLBACK_PYLIBS_DIR):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue
    return FALLBACK_PYLIBS_DIR


def _download_wheel(target_dir: Path, pkg_name: str, version: str | None = None, binary: bool = False):
    url = (
        f"https://pypi.org/pypi/{pkg_name}/{version}/json"
        if version
        else f"https://pypi.org/pypi/{pkg_name}/json"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "buyora-bootstrap/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        meta = json.loads(resp.read().decode("utf-8"))

    urls = meta.get("urls", [])
    chosen = None

    if not binary:
        for u in urls:
            if u.get("packagetype") == "bdist_wheel" and u.get("filename", "").endswith("none-any.whl"):
                chosen = u
                break
    else:
        py_tag = f"cp{sys.version_info.major}{sys.version_info.minor}"
        arch = platform.machine().lower()  # e.g. x86_64 or aarch64
        candidates = []
        for u in urls:
            fn = u.get("filename", "")
            if (
                u.get("packagetype") == "bdist_wheel"
                and py_tag in fn
                and "manylinux" in fn
                and arch in fn
                and "musllinux" not in fn
            ):
                candidates.append(u)
        if candidates:
            # Prefer manylinux_2_28 / manylinux2014 wheel
            candidates.sort(key=lambda x: (0 if "manylinux_2_28" in x.get("filename", "") else 1))
            chosen = candidates[0]

    if not chosen:
        raise RuntimeError(f"Could not find compatible wheel for {pkg_name}=={version or 'latest'}")

    print(f"[run_server] Downloading {chosen['filename']}...", flush=True)
    wreq = urllib.request.Request(chosen["url"], headers={"User-Agent": "buyora-bootstrap/1.0"})
    with urllib.request.urlopen(wreq, timeout=60) as wresp:
        data = wresp.read()

    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(target_dir)


def _check_django_ok() -> bool:
    try:
        import django  # noqa: F401
        import asgiref  # noqa: F401
        import sqlparse  # noqa: F401
        import pytz  # noqa: F401
        return True
    except Exception:
        return False


def _check_pillow_ok() -> bool:
    try:
        from PIL import Image, _imaging  # noqa: F401
        return True
    except Exception:
        return False


def ensure_dependencies() -> list[Path]:
    _add_pylibs_to_path()
    missing_django = not _check_django_ok()
    missing_pil = not _check_pillow_ok()

    if not missing_django and not missing_pil:
        return _active_pylibs_dirs()

    target_dir = _get_writable_pylibs_dir()
    print(f"[run_server] Installing missing Python dependencies into {target_dir}...", flush=True)

    if missing_django:
        _download_wheel(target_dir, "asgiref", "3.8.1", binary=False)
        _download_wheel(target_dir, "sqlparse", "0.5.1", binary=False)
        _download_wheel(target_dir, "pytz", "2024.2", binary=False)
        _download_wheel(target_dir, "Django", "3.2.25", binary=False)

    if missing_pil:
        # Clean any partial/corrupted Pillow directories before re-extracting wheel + pillow.libs
        for stale in ("PIL", "pillow.libs"):
            stale_path = target_dir / stale
            if stale_path.exists():
                shutil.rmtree(stale_path, ignore_errors=True)
        for stale_info in target_dir.glob("pillow*.dist-info"):
            shutil.rmtree(stale_info, ignore_errors=True)
        _download_wheel(target_dir, "pillow", "10.4.0", binary=True)
        # Clear cached failed PIL modules from sys.modules so re-import works cleanly
        for mod_name in list(sys.modules.keys()):
            if mod_name == "PIL" or mod_name.startswith("PIL."):
                sys.modules.pop(mod_name, None)

    _add_pylibs_to_path()
    print("[run_server] Python dependencies ready.", flush=True)
    return _active_pylibs_dirs()


def main():
    pylibs_dirs = ensure_dependencies()
    env = dict(os.environ)
    pp_parts = [str(d) for d in pylibs_dirs]
    existing_pp = env.get("PYTHONPATH", "")
    if existing_pp:
        pp_parts.append(existing_pp)
    env["PYTHONPATH"] = ":".join(pp_parts)

    # Always bind to 0.0.0.0:3000
    cmd = [sys.executable, str(BASE_DIR / "manage.py"), "runserver", "0.0.0.0:3000", "--noreload"]
    try:
        result = subprocess.run(cmd, env=env, cwd=str(BASE_DIR))
        sys.exit(result.returncode)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
