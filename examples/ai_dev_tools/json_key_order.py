"""Порядок ключів JSON: Flask jsonify сортує за абеткою, FastAPI — ні (кейс рецензії, крок 6).

    pip install flask fastapi httpx
    python json_key_order.py
"""
from importlib.metadata import version

from fastapi import FastAPI
from fastapi.testclient import TestClient
from flask import Flask, jsonify

importance = {"Suicidal_enc": 0.27, "Risk_Score": 0.14, "Academic Pressure": 0.11, "Age": 0.03}   # як віддає сервіс

flask_app = Flask("demo")
with flask_app.app_context():
    print(f"Flask {version('flask')} за замовчуванням:", jsonify(importance).get_data(as_text=True).strip())
    flask_app.json.sort_keys = False  # type: ignore[attr-defined]
    print("sort_keys = False:            ", jsonify(importance).get_data(as_text=True).strip())

api = FastAPI()


@api.get("/importance")
async def get_importance() -> dict[str, float]:
    return importance


print("FastAPI:                      ", TestClient(api).get("/importance").text)
