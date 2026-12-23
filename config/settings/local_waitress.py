"""Loopback-only HTTP settings for the local Waitress listener.

This imports the production middleware and WhiteNoise/static configuration so
local Waitress serves the same collected assets, while narrowly disabling the
HTTPS-only requirements that cannot apply to http://127.0.0.1:8000.
"""
from .production import *  # noqa: F401,F403

DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = []

# The local listener is direct HTTP on loopback, not a reverse proxy.
SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = None
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
