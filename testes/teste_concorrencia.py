"""
Teste de concorrência: N clientes tentam reservar o MESMO assento ao mesmo
tempo, espalhados entre os 3 servidores. Roda SEM lock e COM lock e compara.

Resultado esperado:
    SEM lock -> mais de 1 reserva aceita (condição de corrida)
    COM lock -> exatamente 1 reserva aceita

Uso:
    python testes/teste_concorrencia.py                 # 20 clientes no C7, os dois modos
    python testes/teste_concorrencia.py -n 50 -a A1
    python testes/teste_concorrencia.py --modo com
"""

import argparse
import asyncio
import time

import httpx

SERVIDORES = ["http://localhost:8001", "http://localhost:8002", "http://localhost:8003"]


async def rodada(assento: str, n: int, lock: bool) -> dict:
    async with httpx.AsyncClient(timeout=60) as http:
        await http.post(f"{SERVIDORES[0]}/admin/modo", json={"lock_ativo": lock})
        await http.post(f"{SERVIDORES[0]}/admin/resetar")

        async def cliente(i: int):
            url = SERVIDORES[i % len(SERVIDORES)]
            r = await http.post(f"{url}/reservar", json={"assento": assento, "cliente": f"cliente-{i:02d}"})
            return r.status_code

        inicio = time.perf_counter()
        codigos = await asyncio.gather(*(cliente(i) for i in range(n)))
        duracao = time.perf_counter() - inicio

        dados = (await http.get(f"{SERVIDORES[0]}/assentos")).json()
        no_banco = next(a for a in dados["assentos"] if a["id"] == assento)["reservas"]

    return {
        "modo": "COM lock" if lock else "SEM lock",
        "aceitas": codigos.count(200),
        "recusadas": codigos.count(409),
        "erros": n - codigos.count(200) - codigos.count(409),
        "no_banco": len(no_banco),
        "servidores": sorted({r["servidor"] for r in no_banco}),
        "duracao": duracao,
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--clientes", type=int, default=20)
    ap.add_argument("-a", "--assento", default="C7")
    ap.add_argument("--modo", choices=["sem", "com", "ambos"], default="ambos")
    a = ap.parse_args()

    a.assento = a.assento.strip().upper()
    modos = {"sem": [False], "com": [True], "ambos": [False, True]}[a.modo]
    print(f"\n{a.clientes} clientes tentando reservar {a.assento} ao mesmo tempo "
          f"(distribuídos em {len(SERVIDORES)} servidores)\n")
    print(f"{'Modo':<10} {'Aceitas':>8} {'Recusadas':>10} {'Erros':>6} {'No banco':>9} {'Tempo':>8}  Veredito")
    print("-" * 75)
    for lock in modos:
        r = await rodada(a.assento, a.clientes, lock)
        ok = r["no_banco"] == 1
        veredito = "OK - exclusão mútua garantida" if ok else f"FALHA - {r['no_banco']} reservas duplicadas!"
        print(f"{r['modo']:<10} {r['aceitas']:>8} {r['recusadas']:>10} {r['erros']:>6} "
              f"{r['no_banco']:>9} {r['duracao']:>7.2f}s  {veredito}")
    print()


if __name__ == "__main__":
    asyncio.run(main())
