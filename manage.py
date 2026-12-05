#!/usr/bin/env python3
"""Django's command-line utility for administrative tasks."""
import os
import sys


def _bootstrap_pylibs():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        '/tmp/.buyora_pylibs',
        os.path.join(base_dir, '.pylibs'),
    ]
    for path in reversed(candidates):
        if os.path.isdir(path):
            if path in sys.path:
                sys.path.remove(path)
            sys.path.insert(0, path)

    # Self-heal if Django or Pillow native libs (PIL._imaging) are missing after container restart
    try:
        import django  # noqa: F401
        from PIL import Image, _imaging  # noqa: F401
    except Exception:
        try:
            import run_server
            run_server.ensure_dependencies()
        except Exception:
            pass


def main():
    """Run administrative tasks."""
    _bootstrap_pylibs()
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexora.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
