"""Мінімальні налаштування: без бази, без адмінки — лише middleware, кеш і кілька view.

Порівняй MIDDLEWARE з main.py у mw_01_middleware:
    Django:   ПЕРШИЙ у списку — найзовнішній (бачить запит першим, відповідь — останнім)
    FastAPI:  ОСТАННІЙ підключений — найзовнішній
"""
import os

SECRET_KEY = "notes-only-for-local-demo"      # лише для навчального запуску на своєму комп'ютері
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
ROOT_URLCONF = "notes_site.urls"
INSTALLED_APPS = ["notes"]
DATABASES = {}                                     # нотатки в пам'яті, як у FastAPI api_12_project

MIDDLEWARE = [
    "notes.middleware.RequestLogMiddleware",       # 1-й: найзовнішній — друкує ──► і ◄──
    "notes.middleware.RequestIdMiddleware",        # 2-й
    "notes.middleware.ProcessTimeMiddleware",      # 3-й: найближчий до view
    "django.middleware.common.CommonMiddleware",   # вбудований: /notes → /notes/ (APPEND_SLASH) тощо
]

# Кеш: REDIS_URL задано — справжній Redis (вбудований бекенд Django 4+), ні — пам'ять процесу.
if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": os.environ["REDIS_URL"]}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
