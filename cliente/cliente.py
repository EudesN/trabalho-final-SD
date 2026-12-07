# Cliente de terminal
# uso: python cliente.py listar | reservar C7 --nome Maria | modo sem-lock | resetar
#      (--servidor http://localhost:8002 pra mandar pra outro servidor)

import argparse
import sys

import httpx

SERVIDOR = "http://localhost:8001"


def listar(servidor):
    dados = httpx.get(f"{servidor}/assentos").json()
    modo = "COM lock" if dados["lock_ativo"] else "SEM lock"
    print(f"Modo: {modo}  (respondido por {dados['servidor']})\n")

    fileiras = {}
    for a in dados["assentos"]:
        fileiras.setdefault(a["id"][0], []).append(a)

    for letra in sorted(fileiras):
        linha = ""
        for a in sorted(fileiras[letra], key=lambda x: int(x["id"][1:])):
            n = len(a["reservas"])
            if n == 0:
                linha += "  .  "
            elif n == 1:
                linha += "  X  "
            else:
                linha += f" !{n}! "
        print(f"  {letra} |{linha}")
    print("      " + "".join(f"  {i}  " for i in range(1, 9)))
    print("\n  . livre   X reservado   !n! reserva duplicada (n vezes)")


def reservar(servidor, assento, nome):
    r = httpx.post(f"{servidor}/reservar", json={"assento": assento, "cliente": nome}, timeout=30)
    if r.status_code == 200:
        d = r.json()
        print(f"OK: {d['assento']} reservado para {d['cliente']} por {d['servidor']} (token={d['token']})")
    else:
        print(f"FALHOU ({r.status_code}): {r.json().get('detail')}")
        sys.exit(1)


def main():
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--servidor", default=SERVIDOR)

    parser = argparse.ArgumentParser(description="Cliente do CineLock")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("listar", parents=[comum])
    r = sub.add_parser("reservar", parents=[comum])
    r.add_argument("assento")
    r.add_argument("--nome", required=True)
    m = sub.add_parser("modo", parents=[comum])
    m.add_argument("valor", choices=["com-lock", "sem-lock"])
    sub.add_parser("resetar", parents=[comum])
    args = parser.parse_args()

    if args.comando == "listar":
        listar(args.servidor)
    elif args.comando == "reservar":
        reservar(args.servidor, args.assento, args.nome)
    elif args.comando == "modo":
        httpx.post(f"{args.servidor}/admin/modo", json={"lock_ativo": args.valor == "com-lock"})
        print("modo alterado para", args.valor)
    elif args.comando == "resetar":
        httpx.post(f"{args.servidor}/admin/resetar")
        print("reservas apagadas")


if __name__ == "__main__":
    main()
