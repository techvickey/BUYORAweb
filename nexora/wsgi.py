"""
WSGI config for nexora project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/3.2/howto/deployment/wsgi/
"""

import os
import sys

_pylibs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.pylibs')
if os.path.isdir(_pylibs) and _pylibs not in sys.path:
    sys.path.insert(0, _pylibs)

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexora.settings')

application = get_wsgi_application()
