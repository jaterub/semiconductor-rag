import json
import os
import urllib.error
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from datos import edgar

RESPUESTA_REAL = Path(__file__).parent / "respuestas" / "mp_materials_2026.json"
EMPRESA = {"cik": "1", "ticker": "PRUEBA", "nombre": "EMPRESA DE EJEMPLO"}


def hecho(val, start, end, filed, accn, form="10-Q"):
    d = {"val": val, "end": end, "filed": filed, "accn": accn, "form": form, "fy": 2025, "fp": "Q1"}
    return d | ({"start": start} if start else {})


def respuesta(**etiquetas):
    return {
        "entityName": "Empresa de Ejemplo Inc",
        "facts": {"us-gaap": {k: {"units": {"USD": v}} for k, v in etiquetas.items()}},
    }


CAJA = [
    hecho(10, "2025-01-01", "2025-03-31", "2025-05-01", "a-25-1"),
    hecho(25, "2025-01-01", "2025-06-30", "2025-08-01", "a-25-2"),
    hecho(45, "2025-01-01", "2025-09-30", "2025-11-01", "a-25-3"),
    hecho(40, "2025-01-01", "2025-12-31", "2026-02-15", "a-26-1", "10-K"),
]


def sacar(a_fecha=None, **etiquetas):
    hechos, _ = edgar.extraer(respuesta(**etiquetas), 1, "EMPRESA DE EJEMPLO")
    return edgar.trimestres(hechos, a_fecha)


def test_resta_acumulados_y_marca_calculado():
    filas = sacar(NetCashProvidedByUsedInOperatingActivities=CAJA)
    assert [(f["valor"], f["calculado"]) for f in filas] == [(10, False), (15, True), (20, True), (-5, True)]
    assert filas[3]["desde"] == date(2025, 10, 1)
    assert filas[3]["fecha_publicacion"] == date(2026, 2, 15)


def test_no_mira_al_futuro():
    filas = sacar(date(2025, 8, 1), NetCashProvidedByUsedInOperatingActivities=CAJA)
    assert [f["hasta"] for f in filas] == [date(2025, 3, 31), date(2025, 6, 30)]


def test_correccion_posterior_no_cambia_lo_que_se_sabia():
    ventas = [
        hecho(100, "2025-01-01", "2025-03-31", "2025-05-01", "a-25-1"),
        hecho(100, "2025-01-01", "2025-03-31", "2025-08-01", "a-25-2"),
        hecho(90, "2025-01-01", "2025-03-31", "2025-09-01", "a-25-9", "10-Q/A"),
    ]
    antes, = sacar(date(2025, 8, 31), Revenues=ventas)
    ahora, = sacar(Revenues=ventas)
    assert (antes["valor"], antes["fecha_publicacion"]) == (100, date(2025, 5, 1))
    assert (ahora["valor"], ahora["fecha_publicacion"]) == (90, date(2025, 9, 1))


def test_prefiere_publicado_a_calculado():
    directo = hecho(16, "2025-04-01", "2025-06-30", "2025-08-01", "a-25-2")
    filas = sacar(NetCashProvidedByUsedInOperatingActivities=[*CAJA, directo])
    assert (filas[1]["valor"], filas[1]["calculado"]) == (16, False)


def test_avisa_de_huecos():
    filas = sacar(NetCashProvidedByUsedInOperatingActivities=CAJA[:1])
    assert ("ventas", date(2025, 3, 31)) in edgar.huecos(filas)
    assert ("caja_operativa", date(2025, 3, 31)) not in edgar.huecos(filas)


def test_rechaza_datos_imposibles():
    _, rechazos = edgar.extraer(
        respuesta(
            Revenues=[hecho(5, "2025-01-01", "2025-03-31", "2025-03-01", "a-1")],
            InventoryNet=[hecho(-5, None, "2025-03-31", "2025-05-01", "a-2")],
        ), 1, "EMPRESA DE EJEMPLO")
    assert [m for m, _ in rechazos] == ["publicado antes de cerrar el periodo", "valor negativo no esperado"]


def test_cik_equivocado_se_detiene():
    with pytest.raises(ValueError, match="se esperaba"):
        edgar.extraer(respuesta(), 1, "OTRA")


def test_respuesta_real_guardada():
    """Recorte de la respuesta de la SEC para MP Materials. Los trimestres suman los nueve meses publicados."""
    hechos, rechazos = edgar.extraer(json.loads(RESPUESTA_REAL.read_text()), 1801368, "MP MATERIALS", "MP")
    filas = {(f["kpi"], f["trimestre_fiscal"]): f for f in edgar.trimestres(hechos)}
    assert not rechazos
    for kpi, total in [("inversion_fija", 420_250_000), ("caja_operativa", -7_757_000)]:
        assert sum(filas[kpi, f"2026-Q{q}"]["valor"] for q in (1, 2, 3)) == total
    assert "amortizacion" in filas["coste_ventas", "2026-Q3"]["nota"]


def test_version_y_semanas():
    ventas = [
        hecho(100, "2025-01-01", "2025-04-08", "2025-05-01", "a-25-1"),
        hecho(90, "2025-01-01", "2025-04-08", "2025-09-01", "a-25-9", "10-Q/A"),
    ]
    fila, = sacar(Revenues=ventas)
    assert (fila["version"], fila["semanas"], fila["trimestre_fiscal"]) == (2, 14, "2025-Q1")


@pytest.mark.parametrize("agente", ["", "Secreto\nx", "Señor secreto"])
def test_contacto_no_valido_se_detiene_sin_mostrarlo(monkeypatch, agente):
    monkeypatch.setenv("SEC_USER_AGENT", agente)
    monkeypatch.setattr("sys.argv", ["edgar"])
    with pytest.raises(SystemExit) as salida:
        edgar.main()
    assert "STOP" in str(salida.value) and "ecreto" not in str(salida.value)


@pytest.mark.parametrize("codigo,llamadas", [(503, 3), (404, 1)])
def test_reintenta_solo_fallos_pasajeros(monkeypatch, codigo, llamadas):
    hechas = []

    def falla(*_, **__):
        hechas.append(1)
        raise urllib.error.HTTPError("u", codigo, "x", {}, None)

    monkeypatch.setattr(edgar.urllib.request, "urlopen", falla)
    with pytest.raises(edgar.DescargaFallida):
        edgar.descargar(1, "prueba", max_intentos=3, espera=0)
    assert len(hechas) == llamadas


@pytest.fixture
def con():
    if "DATABASE_URL" not in os.environ:
        pytest.skip("sin DATABASE_URL")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS prueba CASCADE; CREATE SCHEMA prueba; SET search_path TO prueba")
        c.execute((edgar.AQUI / "esquema.sql").read_text())
        yield c
        c.execute("DROP SCHEMA prueba CASCADE")


def nueva_carga(con):
    return con.execute(
        "INSERT INTO cargas (fuente, licencia, entidad, version_codigo) VALUES ('f','l','PRUEBA','v') RETURNING id"
    ).fetchone()[0]


def test_repetir_la_carga_no_duplica(con):
    bruto = json.dumps(respuesta(NetCashProvidedByUsedInOperatingActivities=CAJA)).encode()
    assert edgar.cargar(con, EMPRESA, bruto, 1, nueva_carga(con))[1] == 4
    assert edgar.cargar(con, EMPRESA, bruto, 1, nueva_carga(con))[1] == 0
    assert con.execute("SELECT count(*), sum(valor) FROM hechos").fetchone() == (4, Decimal(120))


def test_corte_a_mitad_no_deja_restos(con):
    datos = respuesta(NetCashProvidedByUsedInOperatingActivities=CAJA)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        edgar.cargar(con, EMPRESA, json.dumps(datos).encode(), 1, carga_id=999)
    assert con.execute("SELECT count(*) FROM hechos").fetchone() == (0,)


def test_value_changed_inside_the_same_filing_is_reported(con):
    def load(value):
        row = hecho(value, "2025-01-01", "2025-03-31", "2025-05-01", "a-25-1")
        raw = json.dumps(respuesta(Revenues=[row])).encode()
        return edgar.cargar(con, EMPRESA, raw, 1, nueva_carga(con))[1:]

    assert load(100) == (1, 0)
    assert load(100) == (0, 0)
    assert load(100_000) == (0, 1)
    assert con.execute("SELECT valor FROM hechos").fetchone() == (Decimal(100),)
