"""Спершу — простий Python: підміна функції звичайним присвоєнням, без unittest.mock.

Розділ «Мок мережі» кроку 5. З папки кроку:
    cd steps/05_api_testing
    PYTHONPATH=. python ../../examples/testing/step05/plain_patch.py
"""
from news_hub import parser, scraper

calls: list[str] = []


def fake_parse(html: str) -> list[dict[str, str]]:
    calls.append(html)
    return [{"title": "фейкова новина"}]


real = parser.parse_rbc_news
print("одна функція, два імені:", scraper.parse_rbc_news is parser.parse_rbc_news)

parser.parse_rbc_news = fake_parse          # «підмінили» там, де функцію ВИЗНАЧЕНО
print("після parser.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
parser.parse_rbc_news = real                # прибрати за собою треба вручну

scraper.parse_rbc_news = fake_parse         # підмінили там, де функцію ШУКАЮТЬ
print("після scraper.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
scraper.parse_rbc_news = real               # забудеш цей рядок — fake лишиться для всіх наступних тестів
print("повернули справжню:", scraper.parse_rbc_news is real)
