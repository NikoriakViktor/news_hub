#!/usr/bin/env python
"""Django-версія тих самих нотаток — лише для порівняння middleware і кешу з FastAPI.

    python manage.py runserver 8001
    python manage.py test notes
"""
import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "notes_site.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
