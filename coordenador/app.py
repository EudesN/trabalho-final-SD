# Coordenador de lock (exclusao mutua - algoritmo centralizado)
# Cada assento e um recurso. O servidor pede o lock, faz a reserva e libera.
# Extras: fila FIFO por assento, lease (o lock expira se o dono cair) e token crescente.

import asyncio
import logging
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

LEASE = float(os.getenv("LEASE_SEGUNDOS", "5"))
ESPERA_MAX = float(os.getenv("ESPERA_MAXIMA_SEGUNDOS", "20"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [COORDENADOR] %(message)s")
log = logging.getLogger("coordenador")


@dataclass
class Pedido:
    dono: str
    lease: float
    futuro: asyncio.Future


@dataclass
class Concessao:
    dono: str
    token: int
    expira_em: float


class GerenciadorLocks:
    def __init__(self):
        self.donos = {}   # assento -> Concessao atual
        self.filas = {}   # assento -> deque de Pedido esperando
        self.ultimo_token = 0
        self.eventos = deque(maxlen=60)
        self.mutex = asyncio.Lock()

    def registrar(self, tipo, recurso, dono, **extra):
        self.eventos.append({"t": time.time(), "tipo": tipo, "recurso": recurso, "dono": dono, **extra})
        fila = [p.dono for p in self.filas.get(recurso, [])]
        log.info("%-9s %-4s dono=%-18s fila=%s %s", tipo, recurso, dono, fila, extra or "")

    def conceder(self, recurso, pedido):
        self.ultimo_token += 1
        c = Concessao(pedido.dono, self.ultimo_token, time.monotonic() + pedido.lease)
        self.donos[recurso] = c
        pedido.futuro.set_result(c)
        self.registrar("CONCEDE", recurso, pedido.dono, token=c.token)

    def proximo_da_fila(self, recurso):
        self.donos.pop(recurso, None)
        fila = self.filas.get(recurso)
        while fila:
            p = fila.popleft()
            if p.futuro.done():  # esse ja desistiu (timeout)
                continue
            self.conceder(recurso, p)
            return
        self.filas.pop(recurso, None)

    async def adquirir(self, recurso, dono, lease):
        futuro = asyncio.get_running_loop().create_future()
        pedido = Pedido(dono, lease, futuro)
        async with self.mutex:
            if recurso not in self.donos:
                self.conceder(recurso, pedido)
            else:
                self.filas.setdefault(recurso, deque()).append(pedido)
                self.registrar("ENFILEIRA", recurso, dono, posicao=len(self.filas[recurso]))
        try:
            return await asyncio.wait_for(futuro, ESPERA_MAX)
        except asyncio.TimeoutError:
            self.registrar("DESISTE", recurso, dono)
            raise

    async def liberar(self, recurso, dono, token):
        async with self.mutex:
            atual = self.donos.get(recurso)
            # se o lease ja expirou o lock pode estar com outro servidor agora,
            # entao so libera se o token for o da concessao atual
            if atual is None or atual.token != token:
                self.registrar("IGNORA", recurso, dono, token=token)
                return False
            self.registrar("LIBERA", recurso, dono, token=token)
            self.proximo_da_fila(recurso)
            return True

    async def checar_leases(self):
        while True:
            await asyncio.sleep(0.1)
            agora = time.monotonic()
            async with self.mutex:
                for recurso, c in list(self.donos.items()):
                    if agora >= c.expira_em:
                        self.registrar("EXPIRA", recurso, c.dono, token=c.token)
                        self.proximo_da_fila(recurso)

    def estado(self):
        agora = time.monotonic()
        locks = []
        for r, c in sorted(self.donos.items()):
            locks.append({
                "recurso": r,
                "dono": c.dono,
                "token": c.token,
                "expira_em_s": round(max(0, c.expira_em - agora), 2),
                "fila": [p.dono for p in self.filas.get(r, []) if not p.futuro.done()],
            })
        return {"lease_padrao": LEASE, "locks": locks, "eventos": list(self.eventos)[-30:]}


locks = GerenciadorLocks()


@asynccontextmanager
async def lifespan(app):
    tarefa = asyncio.create_task(locks.checar_leases())
    log.info("coordenador rodando (lease=%ss, espera max=%ss)", LEASE, ESPERA_MAX)
    yield
    tarefa.cancel()


app = FastAPI(title="Coordenador", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class PedidoLock(BaseModel):
    recurso: str
    dono: str
    lease: float | None = None


class Liberacao(BaseModel):
    recurso: str
    dono: str
    token: int


class Simulacao(BaseModel):
    recurso: str
    lease: float | None = None


@app.post("/lock/adquirir")
async def adquirir(p: PedidoLock):
    try:
        c = await locks.adquirir(p.recurso, p.dono, p.lease or LEASE)
    except asyncio.TimeoutError:
        raise HTTPException(408, "Tempo de espera pelo lock esgotado")
    return {"recurso": p.recurso, "dono": c.dono, "token": c.token}


@app.post("/lock/liberar")
async def liberar(l: Liberacao):
    return {"liberado": await locks.liberar(l.recurso, l.dono, l.token)}


@app.get("/estado")
async def estado():
    return locks.estado()


# pega o lock e nunca libera, pra testar o lease na apresentacao
@app.post("/simular/servidor-caido")
async def simular_servidor_caido(s: Simulacao):
    c = await locks.adquirir(s.recurso, "servidor-fantasma", s.lease or LEASE)
    return {"recurso": s.recurso, "token": c.token}


@app.get("/saude")
async def saude():
    return {"ok": True}
