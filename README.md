# CineLock

Trabalho final de Sistemas Distribuídos (UFPI) - sistema de reserva de assentos de cinema
com exclusão mútua distribuída.

Três servidores de reserva atendem os clientes e gravam no mesmo banco. Antes de reservar um
assento, o servidor pede o lock daquele assento para um coordenador (algoritmo centralizado).
O coordenador tem fila FIFO por assento, lease (o lock expira se o servidor cair) e token
crescente em cada concessão.

```
 navegador / cliente / testes
        |      |      |
  servidor-a  servidor-b  servidor-c    (portas 8001, 8002, 8003)
        \      |      /
         coordenador                     (porta 8000)
        /             \
          PostgreSQL                     (porta 5432)
```

## Estrutura

- `coordenador/` - coordenador de lock
- `servidor/` - servidor de reserva e a página web (`frontend/index.html`)
- `db/init.sql` - tabelas e os 40 assentos (A1 a E8)
- `cliente/cliente.py` - cliente de terminal
- `testes/` - teste de concorrência e teste de falha

## Rodando

```bash
docker compose up --build
```

Depois abrir http://localhost:8001

Cliente e testes (precisa do `httpx`):

```bash
python cliente/cliente.py listar
python cliente/cliente.py reservar C7 --nome Maria
python cliente/cliente.py reservar C7 --nome Joao --servidor http://localhost:8002
python cliente/cliente.py resetar

python testes/teste_concorrencia.py
python testes/teste_falha.py
```

Para zerar o banco: `docker compose down && docker compose up --build`

## Roteiro do vídeo

1. `docker compose up --build` e abrir o frontend.
2. Em **Experimentos**, passo 1: **Disparar sem coordenador** → o assento alvo fica vermelho com várias reservas.
3. Passo 2: **Disparar com coordenador** → exatamente 1 reserva; o painel do coordenador mostra a fila.
4. Passo 3: **Simular a queda** → ver o lease zerar, o evento de expiração e a reserva da Ana acontecer.
5. Rodar `testes/teste_concorrencia.py` para a tabela do relatório.
6. `docker compose stop servidor-b` e mostrar que os outros servidores continuam atendendo.

Para trocar o assento alvo, clique nele no mapa. O painel ao lado do mapa faz reservas manuais, escolhendo o servidor.

## Configuração (docker-compose.yml)

- `LEASE_SEGUNDOS` (5) - tempo máximo que um servidor pode ficar com o lock
- `ESPERA_MAXIMA_SEGUNDOS` (20) - quanto tempo um pedido espera na fila
- `ATRASO_CORRIDA_SEGUNDOS` (0.3) - atraso entre ler e gravar a reserva

## Resultado do teste de concorrência

```
Modo        Aceitas  Recusadas  Erros  No banco    Tempo  Resultado
SEM lock         20          0      0        20    0.41s  FALHA, 20 reservas duplicadas
COM lock          1         19      0         1    0.48s  OK, so 1 reserva
```

## Problemas conhecidos

- O coordenador é ponto único de falha. Se ele cair ninguém consegue reservar.
- Se um servidor ficar lento (e não morto), o lease pode expirar com ele ainda na seção crítica.

## Problemas comuns

- **pip install falha no build (Arch/firewall):** o build já usa `network: host`. Se ainda falhar,
  rodar `sudo systemctl restart docker`.
- **banco não sobe:** conferir as permissões de `db/init.sql` (`chmod 644 db/init.sql`) e rodar
  `docker compose down` antes de subir de novo.
