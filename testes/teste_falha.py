# Um "servidor" pega o lock do assento e cai sem liberar.
# Sem lease o assento ficaria travado; com lease o coordenador expira o lock
# e o proximo da fila consegue reservar.
# uso: python testes/teste_falha.py [-a B3]

import argparse
import asyncio
import time

import httpx

COORDENADOR = "http://localhost:8000"
SERVIDOR = "http://localhost:8002"


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-a", "--assento", default="B3")
    args = parser.parse_args()
    assento = args.assento.upper()

    async with httpx.AsyncClient(timeout=60) as http:
        await http.post(f"{SERVIDOR}/admin/modo", json={"lock_ativo": True})
        await http.post(f"{SERVIDOR}/admin/resetar")
        lease = (await http.get(f"{COORDENADOR}/estado")).json()["lease_padrao"]

        print(f"\n1) servidor-fantasma pega o lock de {assento} e cai sem liberar (lease = {lease}s)")
        await http.post(f"{COORDENADOR}/simular/servidor-caido", json={"recurso": assento})

        print(f"2) Ana tenta reservar {assento} pelo servidor-b (vai esperar na fila)")
        inicio = time.perf_counter()
        r = await http.post(f"{SERVIDOR}/reservar", json={"assento": assento, "cliente": "Ana"})
        espera = time.perf_counter() - inicio

        print(f"3) resposta depois de {espera:.1f}s: HTTP {r.status_code} {r.json()}")
        if r.status_code == 200 and espera >= lease * 0.8:
            print(f"\nOK: o lease expirou (~{lease}s) e a reserva foi feita.\n")
        else:
            print("\nresultado inesperado, olhar os logs do coordenador\n")


if __name__ == "__main__":
    asyncio.run(main())
