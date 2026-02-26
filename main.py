from __future__ import annotations

import sqlite3
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Response, status, Query, Path
from pydantic import BaseModel, Field


DB_PATH = "mini_api.sqlite3"

tags_metadata = [
    {
        "name": "Items",
        "description": "Operações CRUD para itens do catálogo (exemplo didático com SQLite).",
    }
]

app = FastAPI(
    title="Mini API com SQLite",
    version="1.0.0",
    description="""
API didática para estudar REST + CRUD usando FastAPI e SQLite.

Inclui:
- GET/POST/PUT/PATCH/DELETE
- HEAD e OPTIONS (para estudo)
- Exemplos no Swagger (request/response)
""",
    openapi_tags=tags_metadata,
)


# ---------- Banco (bem simples, sem ORM) ----------
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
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


# ---------- Modelos (contrato bem definido) ----------
class ItemOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    price: float
    active: bool

    class Config:
        json_schema_extra = {
            "example": {
                "id": 1,
                "name": "Caderno",
                "description": "Caderno universitário",
                "price": 19.9,
                "active": True,
            }
        }


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, description="Nome do item", examples=["Lápis"])
    description: Optional[str] = Field(default=None, description="Descrição do item", examples=["HB"])
    price: float = Field(ge=0, description="Preço do item", examples=[1.5])
    active: bool = Field(default=True, description="Se o item está ativo", examples=[True])

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Lápis",
                "description": "HB",
                "price": 1.5,
                "active": True,
            }
        }


class ItemUpdatePut(BaseModel):
    name: str = Field(min_length=1, description="Nome do item")
    description: Optional[str] = Field(default=None, description="Descrição do item")
    price: float = Field(ge=0, description="Preço do item")
    active: bool = Field(default=True, description="Se o item está ativo")

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Caderno 10 matérias",
                "description": "Novo",
                "price": 25.0,
                "active": True,
            }
        }


class ItemUpdatePatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, description="Nome do item")
    description: Optional[str] = Field(default=None, description="Descrição do item")
    price: Optional[float] = Field(default=None, ge=0, description="Preço do item")
    active: Optional[bool] = Field(default=None, description="Se o item está ativo")


def row_to_item(row: sqlite3.Row) -> ItemOut:
    return ItemOut(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        price=row["price"],
        active=bool(row["active"]),
    )


not_found_response = {
    404: {
        "description": "Item não encontrado",
        "content": {"application/json": {"example": {"detail": "Item não encontrado"}}},
    }
}


# ---------- Rotas CRUD ----------
@app.get(
    "/items",
    response_model=List[ItemOut],
    tags=["Items"],
    summary="Listar itens",
    description="Retorna todos os itens. Permite filtrar por `active`.",
)
def list_items(
    active: Optional[bool] = Query(
        default=None,
        description="Filtra por itens ativos/inativos",
        examples=[True],
    )
) -> List[ItemOut]:
    with get_conn() as conn:
        if active is None:
            rows = conn.execute("SELECT * FROM items ORDER BY id").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM items WHERE active = ? ORDER BY id",
                (1 if active else 0,),
            ).fetchall()
    return [row_to_item(r) for r in rows]


@app.get(
    "/items/{item_id}",
    response_model=ItemOut,
    tags=["Items"],
    summary="Buscar item por ID",
    responses=not_found_response,
)
def get_item(
    item_id: int = Path(..., description="ID do item", examples=[1])
) -> ItemOut:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    return row_to_item(row)


@app.post(
    "/items",
    response_model=ItemOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Items"],
    summary="Criar item",
    description="Cria um novo item e retorna o recurso criado.",
)
def create_item(payload: ItemCreate) -> ItemOut:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO items (name, description, price, active) VALUES (?, ?, ?, ?)",
            (payload.name, payload.description, payload.price, 1 if payload.active else 0),
        )
        item_id = cur.lastrowid
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return row_to_item(row)


@app.put(
    "/items/{item_id}",
    response_model=ItemOut,
    tags=["Items"],
    summary="Substituir item (PUT)",
    description="Substitui o item inteiro. Se quiser, você pode manter a regra de criar se não existir.",
    responses=not_found_response,  # se você optar por NÃO criar automaticamente
)
def put_item(
    item_id: int = Path(..., description="ID do item", examples=[1]),
    payload: ItemUpdatePut = ...,
) -> ItemOut:
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
        if not exists:
            # aqui você escolhe: ou cria, ou retorna 404
            # raise HTTPException(status_code=404, detail="Item não encontrado")
            conn.execute(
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


@app.patch(
    "/items/{item_id}",
    response_model=ItemOut,
    tags=["Items"],
    summary="Atualizar item parcialmente (PATCH)",
    responses=not_found_response,
)
def patch_item(
    item_id: int = Path(..., description="ID do item", examples=[1]),
    payload: ItemUpdatePatch = ...,
) -> ItemOut:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item não encontrado")

        current = row_to_item(row)

        new_name = payload.name if payload.name is not None else current.name
        new_desc = payload.description if payload.description is not None else current.description
        new_price = payload.price if payload.price is not None else current.price
        new_active = payload.active if payload.active is not None else current.active

        conn.execute(
            "UPDATE items SET name=?, description=?, price=?, active=? WHERE id=?",
            (new_name, new_desc, new_price, 1 if new_active else 0, item_id),
        )
        row2 = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    return row_to_item(row2)


@app.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Items"],
    summary="Remover item",
    responses=not_found_response,
)
def delete_item(item_id: int = Path(..., description="ID do item", examples=[1])) -> Response:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Item não encontrado")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.options(
    "/items",
    tags=["Items"],
    summary="Descobrir métodos suportados (OPTIONS)",
    description="Exemplo didático: retorna header Allow.",
)
def options_items() -> Response:
    return Response(headers={"Allow": "GET,POST,OPTIONS,HEAD"})


@app.head(
    "/items/{item_id}",
    tags=["Items"],
    summary="Checar se item existe (HEAD)",
    responses=not_found_response,
)
def head_item(item_id: int = Path(..., description="ID do item", examples=[1])) -> Response:
    with get_conn() as conn:
        row = conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Item não encontrado")
    return Response(status_code=200)