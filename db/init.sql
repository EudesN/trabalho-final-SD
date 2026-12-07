-- sala com fileiras A a E, 8 assentos cada
CREATE TABLE assentos (
    id TEXT PRIMARY KEY
);

-- sem UNIQUE no assento de proposito, pra dar pra ver a reserva duplicada sem o lock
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
