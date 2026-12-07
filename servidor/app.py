# Servidor de reserva. Rodam 3 copias (servidor-a, b e c), todas no mesmo banco.
# Com o lock ligado, pede o lock do assento ao coordenador antes de reservar.

import asyncio
import logging
import os
from pathlib import Path

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

NOME = os.getenv("NOME_SERVIDOR", "servidor-local")
DB_URL = os.getenv("DATABASE_URL", "postgresql://cinema:cinema@localhost:5432/cinema")
COORDENADOR = os.getenv("COORDENADOR_URL", "http://localhost:8000")
# atraso entre ler e gravar, senao a condicao de corrida quase nunca aparece
ATRASO = float(os.getenv("ATRASO_CORRIDA_SEGUNDOS", "0.3"))

logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{NOME}] %(message)s")
log = logging.getLogger(NOME)

app = FastAPI(title=f"Servidor {NOME}")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
http = httpx.AsyncClient(timeout=30)
PAGINA = Path(__file__).parent / "frontend" / "index.html"


async def conectar():
    return await psycopg.AsyncConnection.connect(DB_URL, autocommit=True)


async def lock_ativo(conn):
    cur = await conn.execute("SELECT valor FROM config WHERE chave = 'lock_ativo'")
    linha = await cur.fetchone()
    return linha is not None and linha[0] == "true"


async def pedir_lock(assento, dono):
    try:
        r = await http.post(f"{COORDENADOR}/lock/adquirir", json={"recurso": assento, "dono": dono})
    except httpx.HTTPError as e:
        log.error("nao consegui falar com o coordenador: %s", e)
        raise HTTPException(503, "Coordenador de lock indisponível")
    if r.status_code == 408:
        raise HTTPException(503, "Coordenador demorou demais para conceder o lock")
    r.raise_for_status()
    return r.json()["token"]


async def liberar_lock(assento, dono, token):
    try:
        r = await http.post(f"{COORDENADOR}/lock/liberar",
                            json={"recurso": assento, "dono": dono, "token": token})
        if not r.json().get("liberado"):
            log.warning("liberacao de %s ignorada (lease expirou?) token=%s", assento, token)
    except httpx.HTTPError as e:
        # se nao der pra avisar, o lease expira sozinho no coordenador
        log.error("erro ao liberar lock de %s: %s", assento, e)


class PedidoReserva(BaseModel):
    assento: str
    cliente: str


@app.post("/reservar")
async def reservar(p: PedidoReserva):
    assento = p.assento.strip().upper()
    async with await conectar() as conn:
        usar_lock = await lock_ativo(conn)
    dono = f"{NOME}/{p.cliente}"
    token = None

    # pede o lock antes de abrir a conexao, senao cada pedido na fila
    # fica segurando uma conexao do postgres enquanto espera
    if usar_lock:
        token = await pedir_lock(assento, dono)
        log.info("lock OK   %s token=%s cliente=%s", assento, token, p.cliente)

    try:
        async with await conectar() as conn:
            # inicio da secao critica
            cur = await conn.execute("SELECT 1 FROM assentos WHERE id = %s", (assento,))
            if await cur.fetchone() is None:
                raise HTTPException(404, f"Assento {assento} não existe")

            cur = await conn.execute("SELECT count(*) FROM reservas WHERE assento = %s", (assento,))
            (ocupado,) = await cur.fetchone()
            if ocupado:
                log.info("recusado  %s ja ocupado (cliente=%s)", assento, p.cliente)
                raise HTTPException(409, f"Assento {assento} já está reservado")

            await asyncio.sleep(ATRASO)

            await conn.execute(
                "INSERT INTO reservas (assento, cliente, servidor, token) VALUES (%s, %s, %s, %s)",
                (assento, p.cliente, NOME, token),
            )
            log.info("RESERVADO %s para %s", assento, p.cliente)
            # fim da secao critica
    finally:
        if usar_lock:
            await liberar_lock(assento, dono, token)

    return {"sucesso": True, "assento": assento, "cliente": p.cliente,
            "servidor": NOME, "token": token, "lock": usar_lock}


@app.get("/assentos")
async def listar_assentos():
    async with await conectar() as conn:
        cur = await conn.execute("""
            SELECT a.id,
                   COALESCE(json_agg(json_build_object(
                       'cliente', r.cliente, 'servidor', r.servidor, 'token', r.token)
                       ORDER BY r.id) FILTER (WHERE r.id IS NOT NULL), '[]')
            FROM assentos a LEFT JOIN reservas r ON r.assento = a.id
            GROUP BY a.id ORDER BY a.id
        """)
        linhas = await cur.fetchall()
        modo = await lock_ativo(conn)
    return {"lock_ativo": modo, "servidor": NOME,
            "assentos": [{"id": i, "reservas": rs} for i, rs in linhas]}


class Modo(BaseModel):
    lock_ativo: bool


@app.post("/admin/modo")
async def mudar_modo(m: Modo):
    async with await conectar() as conn:
        await conn.execute("UPDATE config SET valor = %s WHERE chave = 'lock_ativo'",
                           ("true" if m.lock_ativo else "false",))
    log.info("lock_ativo=%s", m.lock_ativo)
    return {"lock_ativo": m.lock_ativo}


@app.post("/admin/resetar")
async def resetar():
    async with await conectar() as conn:
        await conn.execute("DELETE FROM reservas")
    log.info("reservas apagadas")
    return {"ok": True}


@app.get("/saude")
async def saude():
    return {"ok": True, "servidor": NOME}


@app.get("/")
async def pagina():
    return FileResponse(PAGINA)
