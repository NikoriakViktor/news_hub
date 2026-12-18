"""python manage.py test notes — ті самі перевірки, що в тестах mw_01_middleware і mw_03_redis_cache."""
import copy

from django.core.cache import cache
from django.test import SimpleTestCase

from . import views

START = copy.deepcopy(views.NOTES)


class MiddlewareAndCacheTests(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()
        views.NOTES.clear()
        views.NOTES.update(copy.deepcopy(START))

    def test_every_response_has_headers(self) -> None:
        for response in (self.client.get("/notes"), self.client.get("/notes/99"), self.client.get("/no-such-page")):
            self.assertTrue(response["X-Process-Time"].endswith("ms"))
            self.assertEqual(len(response["X-Request-ID"]), 8)

    def test_request_id_from_client_is_kept(self) -> None:
        response = self.client.get("/health", headers={"X-Request-ID": "taras-42"})
        self.assertEqual(response["X-Request-ID"], "taras-42")

    def test_list_is_cached_until_write(self) -> None:
        self.assertEqual(len(self.client.get("/notes").json()), 3)
        views.NOTES[99] = {"id": 99, "title": "Повз view", "done": False}       # зміна повз view
        self.assertEqual(len(self.client.get("/notes").json()), 3)             # HIT: старий список
        self.client.post("/notes", data={"title": "Через view"}, content_type="application/json")
        self.assertEqual(len(self.client.get("/notes").json()), 5)             # нова версія → MISS

    def test_create_without_title_is_422(self) -> None:
        response = self.client.post("/notes", data={}, content_type="application/json")
        self.assertEqual(response.status_code, 422)
