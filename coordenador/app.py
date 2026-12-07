"""
Coordenador de Lock — Exclusão Mútua Distribuída (algoritmo centralizado)
=========================================================================

Cada assento é um "recurso". Um servidor de reserva só pode entrar na
seção crítica (ler + gravar o assento no banco) depois de receber do
coordenador a permissão (lock) daquele assento.

Mensagens do algoritmo centralizado:
    PEDIR    -> POST /lock/adquirir   (bloqueia até conceder ou estourar o tempo)
    CONCEDER -> resposta do /lock/adquirir com um token
    LIBERAR  -> POST /lock/liberar

Melhorias em relação ao algoritmo "de livro":
    * Fila FIFO por recurso  -> justiça, sem starvation.
    * Lease (tempo de vida)  -> se o dono do lock cair, o lock expira sozinho.
    * Token crescente        -> identifica cada concessão (fencing token);
                                 impede que um dono antigo libere o lock de outro.
"""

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

LEASE_PADRAO = float(os.getenv("LEASE_SEGUNDOS", "5"))
ESPERA_MAXIMA = float(os.getenv("ESPERA_MAXIMA_SEGUNDOS", "20"))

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
    expira_em: float  # time.monotonic()
    concedido_em: float


class GerenciadorDeLocks:
    def __init__(self) -> None:
        self.donos: dict[str, Concessao] = {}          # recurso -> quem tem o lock
        self.filas: dict[str, deque[Pedido]] = {}      # recurso -> quem está esperando
        self.contador_token = 0
        self.eventos: deque[dict] = deque(maxlen=60)   # histórico para o frontend
        # Tudo roda num único event loop; o asyncio.Lock deixa explícito que
        # as operações abaixo são atômicas em relação umas às outras.
        self.mutex = asyncio.Lock()

    # ------------------------------------------------------------------ util
    def _evento(self, tipo: str, recurso: str, dono: str, **extra) -> None:
        ev = {"t": time.time(), "tipo": tipo, "recurso": recurso, "dono": dono, **extra}
        self.eventos.append(ev)
        fila = [p.dono for p in self.filas.get(recurso, [])]
        log.info("%-9s %-4s dono=%-18s fila=%s %s", tipo, recurso, dono, fila, extra or "")

    def _conceder(self, recurso: str, pedido: Pedido) -> None:
        self.contador_token += 1
        agora = time.monotonic()
        concessao = Concessao(pedido.dono, self.contador_token, agora + pedido.lease, agora)
        self.donos[recurso] = concessao
        pedido.futuro.set_result(concessao)
        self._evento("CONCEDE", recurso, pedido.dono, token=concessao.token)

    def _passar_a_vez(self, recurso: str) -> None:
        """Remove o dono atual e entrega o lock ao próximo da fila (FIFO)."""
        self.donos.pop(recurso, None)
        fila = self.filas.get(recurso)
        while fila:
            proximo = fila.popleft()
            if proximo.futuro.done():   # desistiu de esperar (timeout)
                continue
            self._conceder(recurso, proximo)
            return
        self.filas.pop(recurso, None)

    # ------------------------------------------------------------- operações
    async def adquirir(self, recurso: str, dono: str, lease: float) -> Concessao:
        futuro = asyncio.get_running_loop().create_future()
        pedido = Pedido(dono, lease, futuro)
        async with self.mutex:
            if recurso not in self.donos:
                self._conceder(recurso, pedido)
            else:
                self.filas.setdefault(recurso, deque()).append(pedido)
                self._evento("ENFILEIRA", recurso, dono,
                             posicao=len(self.filas[recurso]))
        try:
            return await asyncio.wait_for(futuro, ESPERA_MAXIMA)
        except asyncio.TimeoutError:
            self._evento("DESISTE", recurso, dono)
            raise

    async def liberar(self, recurso: str, dono: str, token: int) -> bool:
        async with self.mutex:
            atual = self.donos.get(recurso)

            # TODO(grupo): validar se quem está liberando é mesmo o dono atual.
            # Hoje qualquer pedido de liberação passa a vez. Isso tem um bug:
            # um servidor lento cujo lease JÁ EXPIROU (e o lock já foi dado a
            # outro) pode chegar aqui e liberar o lock do NOVO dono, deixando
            # dois servidores na seção crítica ao mesmo tempo.
            # Use `atual`, `dono` e `token` para decidir. Retorne False (e
            # registre um evento "IGNORA") quando a liberação for de alguém
            # que não é mais o dono.
            if atual is None:
                return False
            self._evento("LIBERA", recurso, dono, token=token)
            self._passar_a_vez(recurso)
            return True

    async def expirar_leases(self) -> None:
        """Laço de fundo: tira o lock de quem estourou o lease (provavelmente caiu)."""
        while True:
            await asyncio.sleep(0.1)
            agora = time.monotonic()
            async with self.mutex:
                for recurso, c in list(self.donos.items()):
                    if agora >= c.expira_em:
                        self._evento("EXPIRA", recurso, c.dono, token=c.token)
                        self._passar_a_vez(recurso)

    def estado(self) -> dict:
        agora = time.monotonic()
        return {
            "lease_padrao": LEASE_PADRAO,
            "locks": [
                {
                    "recurso": r,
                    "dono": c.dono,
                    "token": c.token,
                    "expira_em_s": round(max(0.0, c.expira_em - agora), 2),
                    "fila": [p.dono for p in self.filas.get(r, []) if not p.futuro.done()],
                }
                for r, c in sorted(self.donos.items())
            ],
            "eventos": list(self.eventos)[-30:],
        }


gerenciador = GerenciadorDeLocks()


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    tarefa = asyncio.create_task(gerenciador.expirar_leases())
    log.info("Coordenador no ar. lease=%.1fs espera_maxima=%.1fs", LEASE_PADRAO, ESPERA_MAXIMA)
    yield
    tarefa.cancel()


app = FastAPI(title="Coordenador de Lock", lifespan=ciclo_de_vida)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class PedidoLock(BaseModel):
    recurso: str
    dono: str
    lease: float | None = None


class Liberacao(BaseModel):
    recurso: str
    dono: str
    token: int


@app.post("/lock/adquirir")
async def adquirir(p: PedidoLock):
    try:
        c = await gerenciador.adquirir(p.recurso, p.dono, p.lease or LEASE_PADRAO)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=408, detail="Tempo de espera pelo lock esgotado")
    return {"recurso": p.recurso, "dono": c.dono, "token": c.token}


@app.post("/lock/liberar")
async def liberar(l: Liberacao):
    ok = await gerenciador.liberar(l.recurso, l.dono, l.token)
    return {"liberado": ok}


@app.get("/estado")
async def estado():
    return gerenciador.estado()


class Travamento(BaseModel):
    recurso: str
    lease: float | None = None


@app.post("/simular/servidor-caido")
async def simular_servidor_caido(t: Travamento):
    """Pega o lock em nome de um 'servidor fantasma' que nunca libera.
    Serve para mostrar o lease expirando e o próximo da fila assumindo."""
    c = await gerenciador.adquirir(t.recurso, "servidor-fantasma", t.lease or LEASE_PADRAO)
    return {"recurso": t.recurso, "token": c.token, "aviso": "nunca será liberado; vai expirar"}


@app.get("/saude")
async def saude():
    return {"ok": True}
