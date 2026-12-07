# CineLock — Reserva de assentos com Exclusão Mútua Distribuída

Trabalho final de Sistemas Distribuídos (UFPI). Vários servidores de reserva
atendem clientes ao mesmo tempo e gravam no mesmo banco. Um **coordenador de
lock** garante que só um servidor por vez execute a seção crítica
("ler assento → gravar reserva") para cada assento.

## Arquitetura

```
   [Navegador / CLI / testes]
        │        │        │
        ▼        ▼        ▼
  [servidor-a] [servidor-b] [servidor-c]   ← réplicas FastAPI (:8001 :8002 :8003)
        │  ╲       │       ╱  │
        │   └─ pedir/liberar lock ─┘
        │          ▼               │
        │   [coordenador :8000]    │       ← algoritmo centralizado + fila FIFO + lease
        ▼                          ▼
             [PostgreSQL :5432]            ← estado dos assentos
```

| Pasta | O que é |
|---|---|
| `coordenador/` | Coordenador de lock (fila FIFO, lease, token crescente) |
| `servidor/` | Servidor de reserva (réplica) + `frontend/index.html` |
| `db/init.sql` | Tabelas e os 40 assentos (A1..E8) |
| `cliente/cliente.py` | Cliente de linha de comando |
| `testes/` | Teste de concorrência e teste de falha |

## Como rodar

```bash
docker compose up --build
```

Abra **http://localhost:8001**.

Para rodar o cliente e os testes na sua máquina:

```bash
pip install httpx
python cliente/cliente.py listar
python cliente/cliente.py reservar C7 --nome Maria
python cliente/cliente.py reservar C7 --nome Joao --servidor http://localhost:8002
python testes/teste_concorrencia.py          # sem lock x com lock
python testes/teste_falha.py                 # lease expirando
```

Para resetar o banco do zero: `docker compose down -v && docker compose up --build`.

## Roteiro sugerido para o vídeo

1. `docker compose up --build` e abrir o frontend.
2. Em **Experimentos**, passo 1: **Disparar sem coordenador** → o assento alvo fica vermelho com ×N reservas.
3. Passo 2: **Disparar com coordenador** → exatamente 1 reserva; o painel do coordenador mostra a fila.
4. Passo 3: **Simular a queda** → ver o lease zerar, o evento de expiração e a reserva da Ana acontecer.

Para trocar o assento alvo, clique nele no mapa. O painel ao lado do mapa faz reservas manuais, escolhendo o servidor.
5. Mostrar `docker compose logs coordenador` e rodar `testes/teste_concorrencia.py` para a tabela do relatório.
6. Extra: `docker compose stop servidor-b` e mostrar que os outros servidores continuam atendendo.

## Parâmetros (docker-compose.yml)

| Variável | Padrão | Efeito |
|---|---|---|
| `LEASE_SEGUNDOS` | 5 | Tempo máximo que um servidor pode segurar o lock |
| `ESPERA_MAXIMA_SEGUNDOS` | 20 | Quanto um pedido espera na fila antes de desistir |
| `ATRASO_CORRIDA_SEGUNDOS` | 0.3 | Atraso entre ler e gravar, para a corrida aparecer na demo |

## Resultado de referência

```
Modo        Aceitas  Recusadas  Erros  No banco    Tempo  Veredito
SEM lock         20          0      0        20    0.41s  FALHA - 20 reservas duplicadas!
COM lock          1         19      0         1    0.48s  OK - exclusão mútua garantida
```

## Quem faz o quê

| Pessoa | Arquivos principais |
|---|---|
| 1. Arquitetura e infraestrutura | `docker-compose.yml`, `*/Dockerfile`, `db/init.sql` |
| 2. Servidor | `servidor/app.py` |
| 3. Cliente e testes | `cliente/`, `testes/`, `servidor/frontend/` |
| 4. Mecanismo e relatório | `coordenador/app.py` (+ itens c e d do relatório) |

## Limitações conhecidas (bom material para o item d)

- O coordenador é **ponto único de falha**: se ele cair, ninguém reserva. Possível extensão: réplicas do coordenador com eleição de líder (Bully).
- O lease pode expirar com o servidor **lento, mas vivo** → dois servidores na seção crítica. A solução clássica é o *fencing token*: o banco recusa gravações com token mais antigo que o último visto.
- Ver o `TODO(grupo)` em `coordenador/app.py`, `liberar()`.
