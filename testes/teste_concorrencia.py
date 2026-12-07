# N clientes tentando reservar o mesmo assento ao mesmo tempo, espalhados
# entre os 3 servidores. Roda sem lock e com lock e compara.
# uso: python testes/teste_concorrencia.py [-n 20] [-a C7] [--modo sem|com|ambos]

import argparse
import asyncio
import time

import httpx

SERVIDORES = ["http://localhost:8001", "http://localhost:8002", "http://localhost:8003"]


async def rodada(assento, n, lock):
    async with httpx.AsyncClient(timeout=60) as http:
        await http.post(f"{SERVIDORES[0]}/admin/modo", json={"lock_ativo": lock})
        await http.post(f"{SERVIDORES[0]}/admin/resetar")

        async def cliente(i):
            url = SERVIDORES[i % len(SERVIDORES)]
            r = await http.post(f"{url}/reservar", json={"assento": assento, "cliente": f"cliente-{i:02d}"})
            return r.status_code

        inicio = time.perf_counter()
        codigos = await asyncio.gather(*(cliente(i) for i in range(n)))
        duracao = time.perf_counter() - inicio

        dados = (await http.get(f"{SERVIDORES[0]}/assentos")).json()
        reservas = [a for a in dados["assentos"] if a["id"] == assento][0]["reservas"]

    return {
        "modo": "COM lock" if lock else "SEM lock",
        "aceitas": codigos.count(200),
        "recusadas": codigos.count(409),
        "erros": n - codigos.count(200) - codigos.count(409),
        "no_banco": len(reservas),
        "duracao": duracao,
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", "--clientes", type=int, default=20)
    parser.add_argument("-a", "--assento", default="C7")
    parser.add_argument("--modo", choices=["sem", "com", "ambos"], default="ambos")
    args = parser.parse_args()
    assento = args.assento.strip().upper()

    modos = {"sem": [False], "com": [True], "ambos": [False, True]}[args.modo]
    print(f"\n{args.clientes} clientes tentando reservar {assento} ao mesmo tempo "
          f"({len(SERVIDORES)} servidores)\n")
    print(f"{'Modo':<10} {'Aceitas':>8} {'Recusadas':>10} {'Erros':>6} {'No banco':>9} {'Tempo':>8}  Resultado")
    print("-" * 75)
    for lock in modos:
        r = await rodada(assento, args.clientes, lock)
        if r["no_banco"] == 1:
            resultado = "OK, so 1 reserva"
        else:
            resultado = f"FALHA, {r['no_banco']} reservas duplicadas"
        print(f"{r['modo']:<10} {r['aceitas']:>8} {r['recusadas']:>10} {r['erros']:>6} "
              f"{r['no_banco']:>9} {r['duracao']:>7.2f}s  {resultado}")
    print()


if __name__ == "__main__":
    asyncio.run(main())
