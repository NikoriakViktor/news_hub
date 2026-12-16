"""Два уточнення до сторінки «Telegram-бот»: як aiogram розбирає команду і чому webhook читає тіло вручну.

    python telegram_extra_demo.py
"""
from typing import Annotated

from aiogram.filters import Command
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

print("--- 1. команда з іменем бота: aiogram розбирає її на частини")
for text in ["/subscribe бюджет", "/subscribe@NewsHubBot ціни", "/subscribe"]:
    cmd = Command("subscribe").extract_command(text)
    print(f"   {text!r:<30} command={cmd.command!r} mention={cmd.mention!r} args={cmd.args!r}")

print("--- 2. секрет як залежність, update — параметр тіла: що FastAPI робить першим")
SECRET = "s3cr3t-token"
CALLED: list[str] = []


def check_secret(x_telegram_bot_api_secret_token: Annotated[str, Header()] = "") -> None:
    CALLED.append("check_secret")
    if x_telegram_bot_api_secret_token != SECRET:
        raise HTTPException(401, "неправильний секрет")


class UpdateIn(BaseModel):
    update_id: int


app = FastAPI()


@app.post("/telegram/webhook", dependencies=[Depends(check_secret)])
def webhook(update: UpdateIn) -> dict[str, bool]:
    return {"ok": True}


client = TestClient(app)
for label, content in [("чужий секрет, тіло не JSON", b"{not json"), ("чужий секрет, тіло JSON", b'{"update_id": 1}')]:
    CALLED.clear()
    response = client.post("/telegram/webhook", content=content,
                           headers={"X-Telegram-Bot-Api-Secret-Token": "guess", "content-type": "application/json"})
    detail = response.json()["detail"]
    shown = detail if isinstance(detail, str) else [(e["type"], e["msg"]) for e in detail]
    print(f"   {label:<28} {response.status_code} {shown}; check_secret викликано: {bool(CALLED)}")
