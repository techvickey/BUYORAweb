"""
ASGI config for nexora project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/3.2/howto/deployment/asgi/
"""

import os
import sys

_pylibs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.pylibs')
if os.path.isdir(_pylibs) and _pylibs not in sys.path:
    sys.path.insert(0, _pylibs)

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexora.settings')

application = get_asgi_application()
