"""П'ять підмов SQL через Django ORM — на таблицях hello_app. Друкує кожен SQL, який пішов у базу.

Запуск (PostgreSQL, бо SQLite не має DCL):
    DATABASE=postgres python manage.py migrate
    DATABASE=postgres python five_django.py
"""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth.models import User  # noqa: E402
from django.db import connection, transaction  # noqa: E402
from django.db.models import Count  # noqa: E402

from hello_app.models import Note, Notebook, Reminder, Tag  # noqa: E402

LOG: list[str] = []


def logger(execute, sql, params, many, context):
    """Обгортка курсора: бачимо кожен SQL з параметрами, як він піде в базу."""
    LOG.append(context["connection"].ops.compose_sql(sql, params) if params else sql)
    return execute(sql, params, many, context)


def show(title: str) -> None:
    print(f"--- {title}: запитів {len(LOG)}")
    for sql in LOG:
        print("   ", sql)
    LOG.clear()


User.objects.filter(username="olena").delete()           # чистий старт; не друкуємо
with connection.cursor() as cur:
    cur.execute("""DO $$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'analyst_dj') THEN
    EXECUTE 'REVOKE ALL ON hello_app_note FROM analyst_dj'; DROP ROLE analyst_dj;
  END IF;
END $$""")

with connection.execute_wrapper(logger):
    print("=== DML: INSERT / UPDATE / DELETE")
    olena = User.objects.create_user("olena", password="secret-123")
    LOG.clear()                                             # хешування пароля і INSERT у auth_user — не про нотатки
    work = Notebook.objects.create(user=olena, title="Робота")
    show("Notebook.objects.create")
    home, buy = Tag.objects.create(user=olena, name="дім"), Tag.objects.create(user=olena, name="покупки")
    show("два Tag.objects.create")
    milk = Note.objects.create(user=olena, title="Купити молоко")
    milk.tags.add(home, buy)
    show("Note.objects.create + note.tags.add (M:N)")
    report = Note.objects.create(user=olena, notebook=work, title="Звіт", priority=3)
    Reminder.objects.create(note=report, remind_at="2026-12-20T09:00:00+02:00", message="здати звіт")
    show("нотатка в записнику + нагадування")
    report.is_pinned = True
    report.save(update_fields=["is_pinned"])
    show("note.save(update_fields=[...])")
    Note.objects.filter(user=olena, notebook__isnull=True).update(priority=2)
    show("QuerySet.update — одним UPDATE")

    print("\n=== DQL: SELECT")
    pinned = list(Note.objects.filter(user=olena, is_pinned=True).values_list("title", flat=True))
    show(f"filter → {pinned}")
    notes = Note.objects.filter(user=olena).select_related("notebook").prefetch_related("tags").order_by("id")
    print("   ", [(n.title, n.notebook.title if n.notebook else None, [t.name for t in n.tags.all()]) for n in notes])
    show("select_related (JOIN) + prefetch_related (M:N)")
    per_tag = list(Tag.objects.filter(user=olena).annotate(n=Count("notes")).values_list("name", "n").order_by("name"))
    show(f"annotate(Count) → {per_tag}")

    print("\n=== TCL: транзакції")
    try:
        with transaction.atomic():
            Note.objects.create(user=olena, title="Замовлення")
            Note.objects.create(user=olena, title="Оплата")
            raise RuntimeError("доставка не вдалася")
    except RuntimeError:
        pass
    show(f"atomic() + помилка → нотаток «Замовлення»: {Note.objects.filter(title='Замовлення').count()}")
    with transaction.atomic():
        Note.objects.create(user=olena, title="Головна")
        try:
            with transaction.atomic():                      # вкладений atomic = SAVEPOINT
                Note.objects.create(user=olena, title="Чернетка")
                raise RuntimeError("чернетку скасовано")
        except RuntimeError:
            pass
    show("вкладений atomic() = SAVEPOINT")
    print("   ", sorted(Note.objects.filter(user=olena).values_list("title", flat=True)))
    LOG.clear()

    print("\n=== DML: DELETE з каскадом")
    report.delete()
    show("note.delete() — Django сам видаляє залежні рядки")

    print("\n=== DCL: GRANT / REVOKE — ORM цього не вміє, лише сирий SQL")
    with connection.cursor() as cur:
        cur.execute("CREATE ROLE analyst_dj LOGIN PASSWORD 'analyst'")
        cur.execute("GRANT SELECT ON hello_app_note TO analyst_dj")
    show("cursor.execute(...)")

# друге підключення (DATABASES["analyst"] у settings.py) — від імені ролі analyst_dj
print("    analyst_dj читає:", Note.objects.using("analyst").count(), "нотатки")
try:
    Note.objects.using("analyst").all().delete()
except Exception as exc:                                # django.db.utils.ProgrammingError
    print("    analyst_dj видаляє:", type(exc.__cause__).__name__, "—", str(exc).splitlines()[0])

with connection.execute_wrapper(logger), connection.cursor() as cur:
    cur.execute("REVOKE SELECT ON hello_app_note FROM analyst_dj")
show("REVOKE")
