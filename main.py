from __future__ import annotations

import sqlite3
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field


DB_PATH = "mini_api.sqlite3"

app = FastAPI(title="Mini API com SQLite")


# ---------- Banco (bem simples, sem ORM) ----------
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # retorna linhas como dict-like
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        )
        """)
        # Seed opcional: só insere se estiver vazio
        cur = conn.execute("SELECT COUNT(*) AS c FROM items")
        count = cur.fetchone()["c"]
        if count == 0:
            conn.executemany(
                "INSERT INTO items (name, description, price, active) VALUES (?, ?, ?, ?)",
                [
                    ("Caderno", "Caderno universitário", 19.9, 1),
                    ("Caneta", "Caneta azul", 3.5, 1),
                    ("Borracha", "Borracha branca", 2.0, 1),
                    ("Mochila", "Mochila simples", 89.9, 1),
                    ("Régua", "Régua 30cm", 4.9, 0),
                ],
            )


@app.on_event("startup")
def on_startup() -> None:
    init_db()


# ---------- Modelos ----------
class ItemCreate(BaseModel):
    name: str = Field(min_length=1)
    description: Optional[str] = None
    price: float = Field(ge=0)
    active: bool = True


class ItemUpdatePut(BaseModel):
    # PUT: substitui o recurso por completo
    name: str = Field(min_length=1)
    description: Optional[str] = None
    price: float = Field(ge=0)
    active: bool = True


class ItemUpdatePatch(BaseModel):
    # PATCH: atualização parcial
    name: Optional[str] = Field(default=None, min_length=1)
    description: Optional[str] = None
    price: Optional[float] = Field(default=None, ge=0)
    active: Optional[bool] = None


def row_to_item(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "price": row["price"],
        "active": bool(row["active"]),
    }


# ---------- Rotas CRUD ----------
@app.get("/items")
def list_items(active: Optional[bool] = None) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if active is None:
            rows = conn.execute("SELECT * FROM items ORDER BY id").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM items WHERE active = ? ORDER BY id",
                (1 if active else 0,),
            ).fetchall()
    return [row_to_item(r) for r in rows]


@app.get("/items/{item_id}")
def get_item(item_id: int) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    return row_to_item(row)


@app.post("/items", status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemCreate) -> Dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO items (name, description, price, active) VALUES (?, ?, ?, ?)",
            (payload.name, payload.description, payload.price, 1 if payload.active else 0),
        )
        item_id = cur.lastrowid
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return row_to_item(row)


@app.put("/items/{item_id}")
def put_item(item_id: int, payload: ItemUpdatePut) -> Dict[str, Any]:
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
        if not exists:
            # opcional: criar se não existir (algumas APIs fazem isso)
            cur = conn.execute(
                "INSERT INTO items (id, name, description, price, active) VALUES (?, ?, ?, ?, ?)",
                (item_id, payload.name, payload.description, payload.price, 1 if payload.active else 0),
            )
        else:
            conn.execute(
                "UPDATE items SET name=?, description=?, price=?, active=? WHERE id=?",
                (payload.name, payload.description, payload.price, 1 if payload.active else 0, item_id),
            )

        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return row_to_item(row)


@app.patch("/items/{item_id}")
def patch_item(item_id: int, payload: ItemUpdatePatch) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item não encontrado")

        current = row_to_item(row)

        new_name = payload.name if payload.name is not None else current["name"]
        new_desc = payload.description if payload.description is not None else current["description"]
        new_price = payload.price if payload.price is not None else current["price"]
        new_active = payload.active if payload.active is not None else current["active"]

        conn.execute(
            "UPDATE items SET name=?, description=?, price=?, active=? WHERE id=?",
            (new_name, new_desc, new_price, 1 if new_active else 0, item_id),
        )
        row2 = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    return row_to_item(row2)


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int) -> Response:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Item não encontrado")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# OPTIONS: FastAPI já responde automaticamente em muitos casos (CORS/preflight),
# mas você pode criar um endpoint específico se quiser estudar:
@app.options("/items")
def options_items() -> Response:
    # lista os métodos suportados neste recurso
    return Response(headers={"Allow": "GET,POST,OPTIONS,HEAD"})


# HEAD: por padrão, FastAPI/Starlette costuma tratar HEAD como GET sem corpo.
# Aqui um HEAD explícito (opcional) para estudar:
@app.head("/items/{item_id}")
def head_item(item_id: int) -> Response:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    return Response(status_code=200)