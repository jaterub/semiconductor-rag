CREATE TABLE IF NOT EXISTS cargas (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fuente       text NOT NULL,
    licencia     text NOT NULL,
    entidad      text NOT NULL,
    version_codigo text NOT NULL,
    inicio       timestamptz NOT NULL DEFAULT now(),
    fin          timestamptz,
    intentos     int,
    huella       text,
    ultima_publicacion date,
    filas_nuevas int,
    filas_rechazadas int,
    error        text
);

-- Un hecho no se modifica nunca: una correccion de la empresa es otra fila con otra fecha_publicacion.
CREATE TABLE IF NOT EXISTS hechos (
    entidad      text NOT NULL,
    kpi          text NOT NULL,
    etiqueta     text NOT NULL,
    desde        date NOT NULL,          -- en saldos, igual a hasta
    hasta        date NOT NULL,
    valor        numeric NOT NULL,
    moneda       text NOT NULL,
    fecha_publicacion date NOT NULL,
    documento    text NOT NULL,
    formulario   text NOT NULL,
    ejercicio    int,                    -- del documento, no del hecho
    periodo_fiscal text,
    url          text NOT NULL,
    carga_id     bigint NOT NULL REFERENCES cargas(id),
    fecha_extraccion timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entidad, etiqueta, desde, hasta, moneda, documento),
    CHECK (hasta >= desde AND fecha_publicacion >= hasta)
);

CREATE TABLE IF NOT EXISTS rechazos (
    carga_id     bigint NOT NULL REFERENCES cargas(id),
    motivo       text NOT NULL,
    dato         jsonb NOT NULL
);
