"""
Teste de tolerância a falhas: um servidor pega o lock do assento e "morre"
sem liberar. Sem lease, o assento ficaria travado para sempre (deadlock).
Com lease, o coordenador expira o lock e o próximo da fila é atendido.

Uso:
    python testes/teste_falha.py            # assento B3
    python testes/teste_falha.py -a D5
"""

import argparse
import asyncio
import time

import httpx

COORDENADOR = "http://localhost:8000"
SERVIDOR = "http://localhost:8002"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-a", "--assento", default="B3")
    a = ap.parse_args()

    async with httpx.AsyncClient(timeout=60) as http:
        await http.post(f"{SERVIDOR}/admin/modo", json={"lock_ativo": True})
        await http.post(f"{SERVIDOR}/admin/resetar")
        lease = (await http.get(f"{COORDENADOR}/estado")).json()["lease_padrao"]

        print(f"\n1) 'servidor-fantasma' pega o lock de {a.assento} e cai sem liberar (lease = {lease}s)")
        await http.post(f"{COORDENADOR}/simular/servidor-caido", json={"recurso": a.assento})

        print(f"2) Cliente 'Ana' tenta reservar {a.assento} pelo servidor-b... (vai esperar na fila)")
        inicio = time.perf_counter()
        r = await http.post(f"{SERVIDOR}/reservar", json={"assento": a.assento, "cliente": "Ana"})
        espera = time.perf_counter() - inicio

        print(f"3) Resposta após {espera:.1f}s: HTTP {r.status_code} {r.json()}")
        if r.status_code == 200 and espera >= lease * 0.8:
            print(f"\nOK: o lease expirou (~{lease}s), o coordenador passou a vez e a reserva foi feita.")
            print("   Sem o lease, o assento ficaria travado para sempre.\n")
        else:
            print("\nResultado inesperado — confira os logs do coordenador.\n")


if __name__ == "__main__":
    asyncio.run(main())
