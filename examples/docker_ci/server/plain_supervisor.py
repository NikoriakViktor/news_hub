"""Менеджер процесів руками — лише стандартна бібліотека.

    python server/plain_supervisor.py

Головний процес запускає двох «воркерів» (дочірні процеси Python) і стежить за ними.
Через секунду ми «вбиваємо» одного воркера сигналом SIGKILL (як kill -9 або OOM killer).
Головний процес помічає це і запускає нового. Наприкінці — SIGTERM усім і чекання.
Саме це роблять uvicorn --workers і gunicorn, лише надійніше.
"""
import os
import signal
import subprocess
import sys
import time

WORKER = (
    "import os, signal, sys, time\n"
    "signal.signal(signal.SIGTERM, lambda *a: (print(f'  воркер {os.getpid()}: SIGTERM, завершуюсь', flush=True), sys.exit(0)))\n"
    "print(f'  воркер {os.getpid()}: старт', flush=True)\n"
    "while True: time.sleep(0.1)\n"
)


def start_worker() -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", WORKER])


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)       # рядки головного й воркерів — по черзі
    print(f"головний процес {os.getpid()}: запускаю 2 воркери")
    workers = [start_worker() for _ in range(2)]
    time.sleep(1)

    victim = workers[0]
    print(f"--- kill -9 воркера {victim.pid}")
    os.kill(victim.pid, signal.SIGKILL)

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:                # цикл нагляду: хто з воркерів помер?
        for i, w in enumerate(workers):
            code = w.poll()
            if code is not None:
                print(f"головний: воркер {w.pid} помер (код {code}) — запускаю нового")
                workers[i] = start_worker()
        time.sleep(0.2)

    print(f"--- SIGTERM усім: {[w.pid for w in workers]}")
    for w in workers:
        w.send_signal(signal.SIGTERM)
    for w in workers:
        print(f"головний: воркер {w.pid} завершився з кодом {w.wait()}")


if __name__ == "__main__":
    main()
