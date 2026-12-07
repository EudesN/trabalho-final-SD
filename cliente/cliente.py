"""
Cliente de linha de comando do sistema de reservas.

Exemplos:
    python cliente.py listar
    python cliente.py reservar C7 --nome Maria
    python cliente.py reservar C7 --nome Joao --servidor http://localhost:8002
    python cliente.py modo sem-lock
    python cliente.py resetar
"""

import argparse
import sys

import httpx

SERVIDOR_PADRAO = "http://localhost:8001"


def listar(servidor: str) -> None:
    dados = httpx.get(f"{servidor}/assentos").json()
    print(f"Modo: {'COM lock' if dados['lock_ativo'] else 'SEM lock'}  (respondido por {dados['servidor']})\n")
    fileiras: dict[str, list] = {}
    for a in dados["assentos"]:
        fileiras.setdefault(a["id"][0], []).append(a)
    for letra, assentos in sorted(fileiras.items()):
        celulas = []
        for a in sorted(assentos, key=lambda x: int(x["id"][1:])):
            n = len(a["reservas"])
            simbolo = "  .  " if n == 0 else ("  X  " if n == 1 else f" !{n}! ")
            celulas.append(simbolo)
        print(f"  {letra} |" + "".join(celulas))
    print("      " + "".join(f"  {i}  " for i in range(1, 9)))
    print("\n  . livre   X reservado   !n! reserva DUPLICADA (n vezes)")


def reservar(servidor: str, assento: str, nome: str) -> None:
    r = httpx.post(f"{servidor}/reservar", json={"assento": assento.upper(), "cliente": nome}, timeout=30)
    if r.status_code == 200:
        d = r.json()
        print(f"OK: {d['assento']} reservado para {d['cliente']} por {d['servidor']} (token={d['token']})")
    else:
        print(f"FALHOU ({r.status_code}): {r.json().get('detail')}")
        sys.exit(1)


def main() -> None:
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--servidor", default=SERVIDOR_PADRAO, help="URL do servidor de reserva")
    ap = argparse.ArgumentParser(description="Cliente de reservas de cinema")
    sub = ap.add_subparsers(dest="comando", required=True)
    sub.add_parser("listar", parents=[comum], help="mostra o mapa de assentos")
    r = sub.add_parser("reservar", parents=[comum], help="reserva um assento")
    r.add_argument("assento")
    r.add_argument("--nome", required=True)
    m = sub.add_parser("modo", parents=[comum], help="liga/desliga o lock")
    m.add_argument("valor", choices=["com-lock", "sem-lock"])
    sub.add_parser("resetar", parents=[comum], help="apaga todas as reservas")
    a = ap.parse_args()

    if a.comando == "listar":
        listar(a.servidor)
    elif a.comando == "reservar":
        reservar(a.servidor, a.assento, a.nome)
    elif a.comando == "modo":
        httpx.post(f"{a.servidor}/admin/modo", json={"lock_ativo": a.valor == "com-lock"})
        print(f"Modo alterado para {a.valor}")
    elif a.comando == "resetar":
        httpx.post(f"{a.servidor}/admin/resetar")
        print("Reservas apagadas")


if __name__ == "__main__":
    main()
