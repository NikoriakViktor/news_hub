"""endswith("rbc.ua") проти is_rbc_host. Розділ «Покриття» кроку 5.

    cd steps/05_api_testing
    PYTHONPATH=. python ../../examples/testing/step05/rbc_host.py
"""
from news_hub.models import is_rbc_host

for host in ("rbc.ua", "www.rbc.ua", "auto.rbc.ua", "fakerbc.ua", "rbc.ua.evil.com"):
    print(f"{host:16} endswith('rbc.ua'): {host.endswith('rbc.ua')!s:5}  is_rbc_host: {is_rbc_host(host)}")
