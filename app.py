import math
import os
import sqlite3
from datetime import date
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from flask import Flask, g, jsonify, render_template, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

app = Flask(__name__)
LEGACY_DB = Path(__file__).with_name("expenses.db")
MIGRATION_KEY = "sqlite_import_v1"
USERNAME_MIGRATION_KEY = "username_partition_v1"

mongo_client = None
mongo_database = None


class StorageUnavailable(Exception):
    pass


@app.errorhandler(StorageUnavailable)
def handle_storage_unavailable(exc):
    app.logger.error("MongoDB storage is unavailable: %s", exc)
    return jsonify(error=str(exc)), 503


@app.errorhandler(PyMongoError)
def handle_mongo_error(exc):
    app.logger.error("MongoDB operation failed (%s)", type(exc).__name__)
    return jsonify(error="MongoDB storage is unavailable"), 503


@app.before_request
def identify_user():
    if not request.path.startswith("/api/"):
        return
    username = request.headers.get("X-Username", "").strip()
    if not username or len(username) > 40:
        return jsonify(error="Enter a username of up to 40 characters"), 400
    g.username = username
    g.username_key = username.casefold()


def mongo_id(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return value


def import_legacy_data(database):
    metadata = database["_app_metadata"]
    if not metadata.find_one({"_id": MIGRATION_KEY}) and LEGACY_DB.exists():
        with sqlite3.connect(LEGACY_DB) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if {"sections", "expenses"}.issubset(tables):
                sections = conn.execute(
                    "SELECT id, name FROM sections ORDER BY id"
                ).fetchall()
                expenses = conn.execute(
                    "SELECT id, section_id, name, date, cost_paise "
                    "FROM expenses ORDER BY id"
                ).fetchall()
                expenses_by_section = {}
                for expense in expenses:
                    expenses_by_section.setdefault(expense["section_id"], []).append(
                        {
                            "_id": f"sqlite-expense-{expense['id']}",
                            "name": expense["name"],
                            "date": expense["date"],
                            "cost_paise": expense["cost_paise"],
                        }
                    )

                collection = database["sections"]
                for position, section in enumerate(sections):
                    collection.replace_one(
                        {"_id": f"sqlite-section-{section['id']}"},
                        {
                            "_id": f"sqlite-section-{section['id']}",
                            "username_key": "default",
                            "name": section["name"],
                            "position": position,
                            "expenses": expenses_by_section.get(section["id"], []),
                        },
                        upsert=True,
                    )

    metadata.update_one(
        {"_id": MIGRATION_KEY}, {"$setOnInsert": {"done": True}}, upsert=True
    )
    if not metadata.find_one({"_id": USERNAME_MIGRATION_KEY}):
        database["sections"].update_many(
            {"username_key": {"$exists": False}},
            {"$set": {"username_key": "default"}},
        )
        metadata.update_one(
            {"_id": USERNAME_MIGRATION_KEY},
            {"$setOnInsert": {"done": True}},
            upsert=True,
        )


def get_database():
    global mongo_client, mongo_database

    if mongo_database is not None:
        return mongo_database

    uri = os.environ.get("MONGO_URI")
    if not uri:
        raise StorageUnavailable("Set the MONGO_URI environment variable.")

    client = MongoClient(uri, serverSelectionTimeoutMS=5000, connectTimeoutMS=5000)
    try:
        client.admin.command("ping")
        database = client[os.environ.get("MONGO_DB_NAME", "expense_tracker")]
        import_legacy_data(database)
    except Exception:
        client.close()
        raise

    mongo_client = client
    mongo_database = database
    return database


def error(message):
    return jsonify(error=message), 400


def body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def clean_expense(data):
    name = str(data.get("name", "")).strip()
    day = str(data.get("date", ""))
    try:
        date.fromisoformat(day)
        cost = float(data.get("cost"))
    except (TypeError, ValueError):
        return None
    if not name or not math.isfinite(cost) or not 0 <= cost <= 1e12:
        return None
    return name, day, round(cost * 100)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/sections")
def list_sections():
    sections = get_database()["sections"].find(
        {"username_key": g.username_key}, {"name": 1, "position": 1}
    ).sort("position", 1)
    return jsonify(
        [{"id": str(section["_id"]), "name": section["name"]} for section in sections]
    )


@app.post("/api/sections")
def add_section():
    name = str(body().get("name", "")).strip()
    if not name:
        return error("Section name is required")
    collection = get_database()["sections"]
    last_section = collection.find_one(
        {"username_key": g.username_key}, sort=[("position", -1)]
    )
    position = last_section["position"] + 1 if last_section else 0
    result = collection.insert_one(
        {
            "username_key": g.username_key,
            "name": name,
            "position": position,
            "expenses": [],
        }
    )
    return jsonify(id=str(result.inserted_id), name=name), 201


@app.put("/api/sections/<sid>")
def rename_section(sid):
    name = str(body().get("name", "")).strip()
    if not name:
        return error("Section name is required")
    result = get_database()["sections"].update_one(
        {"_id": mongo_id(sid), "username_key": g.username_key},
        {"$set": {"name": name}},
    )
    if not result.matched_count:
        return jsonify(error="Section not found"), 404
    return jsonify(ok=True)


@app.delete("/api/sections/<sid>")
def delete_section(sid):
    result = get_database()["sections"].delete_one(
        {"_id": mongo_id(sid), "username_key": g.username_key}
    )
    if not result.deleted_count:
        return jsonify(error="Section not found"), 404
    return jsonify(ok=True)


@app.get("/api/sections/<sid>/expenses")
def list_expenses(sid):
    section = get_database()["sections"].find_one(
        {"_id": mongo_id(sid), "username_key": g.username_key}, {"expenses": 1}
    )
    if section is None:
        return jsonify(error="Section not found"), 404
    expenses = sorted(
        section.get("expenses", []),
        key=lambda expense: (expense["date"], str(expense["_id"])),
    )
    return jsonify(
        [
            {
                "id": str(expense["_id"]),
                "name": expense["name"],
                "date": expense["date"],
                "cost": expense["cost_paise"] / 100,
            }
            for expense in expenses
        ]
    )


@app.post("/api/sections/<sid>/expenses")
def add_expense(sid):
    values = clean_expense(body())
    if not values:
        return error("Enter a name, a date and a valid cost")
    name, day, cost_paise = values
    result = get_database()["sections"].update_one(
        {"_id": mongo_id(sid), "username_key": g.username_key},
        {
            "$push": {
                "expenses": {
                    "_id": ObjectId(),
                    "name": name,
                    "date": day,
                    "cost_paise": cost_paise,
                }
            }
        },
    )
    if not result.matched_count:
        return jsonify(error="Section not found"), 404
    return jsonify(ok=True), 201


@app.delete("/api/expenses/<eid>")
def delete_expense(eid):
    result = get_database()["sections"].update_one(
        {"username_key": g.username_key, "expenses._id": mongo_id(eid)},
        {"$pull": {"expenses": {"_id": mongo_id(eid)}}},
    )
    if not result.modified_count:
        return jsonify(error="Expense not found"), 404
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(debug=True)
