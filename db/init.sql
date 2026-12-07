-- Sala de cinema: fileiras A..E, 8 assentos cada (A1..E8)
CREATE TABLE assentos (
    id TEXT PRIMARY KEY
);

-- SEM restrição UNIQUE em "assento" de propósito: assim a condição de
-- corrida (reserva duplicada) fica visível quando o lock está desligado.
-- A garantia de exclusividade vem do coordenador de lock, não do banco.
CREATE TABLE reservas (
    id         SERIAL PRIMARY KEY,
    assento    TEXT NOT NULL REFERENCES assentos(id),
    cliente    TEXT NOT NULL,
    servidor   TEXT NOT NULL,
    token      BIGINT,
    criado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE config (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

INSERT INTO assentos (id)
SELECT fila || num
FROM unnest(ARRAY['A','B','C','D','E']) AS fila,
     generate_series(1, 8) AS num;

INSERT INTO config VALUES ('lock_ativo', 'true');
