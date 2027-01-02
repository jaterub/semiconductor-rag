"""Cuentas trimestrales desde SEC EDGAR (companyfacts).

Uso:  python -m datos.edgar            carga las empresas de empresas.csv en Postgres
      python -m datos.edgar --csv F    ademas exporta los trimestres a F
Variables: DATABASE_URL, SEC_USER_AGENT (nombre y contacto, lo exige la SEC).
"""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

AQUI = Path(__file__).parent
KPIS = json.loads((AQUI / "kpis.json").read_text(encoding="utf-8"))
URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
FORMULARIOS = {"10-Q", "10-K", "10-Q/A", "10-K/A", "10-KT", "10-QT"}
FUENTE = "SEC EDGAR companyfacts"
LICENCIA = "Acceso publico y gratuito, max 10 peticiones/s: https://www.sec.gov/os/accessing-edgar-data"

# Real history: sales, cost and inventory never moved more than 2x between quarters, the rest 45x.
MAX_JUMP = {"ventas": 5, "coste_ventas": 5, "inventario": 5}
# Real history: the longest normal wait between two filings was 120 days.
STALE_DAYS = 130

class DescargaFallida(Exception):
    pass


def descargar(cik, agente, max_intentos=4, espera=2.0):
    """Devuelve (bytes, intentos). Reintenta solo fallos pasajeros."""
    peticion = urllib.request.Request(URL.format(cik), headers={"User-Agent": agente})
    for intento in range(1, max_intentos + 1):
        try:
            with urllib.request.urlopen(peticion, timeout=60) as r:
                return r.read(), intento
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise DescargaFallida(f"HTTP {e.code}, no se reintenta") from e
            causa = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            causa = str(e)
        if intento < max_intentos:
            time.sleep(espera * 2 ** (intento - 1))
    raise DescargaFallida(f"{causa} tras {max_intentos} intentos")


def etiquetas(regla, ticker):
    """Una empresa puede necesitar otra etiqueta: Qualcomm solo da cobros trimestrales en la suya."""
    return regla.get("por_empresa", {}).get(ticker, regla["etiquetas"])


def extraer(datos, cik, nombre, ticker=""):
    """Separa el JSON de la SEC en (hechos, rechazos)."""
    if nombre.upper() not in datos["entityName"].upper():
        raise ValueError(f"CIK {cik} es {datos['entityName']!r}, se esperaba {nombre!r}")
    hechos, rechazos = [], []
    for kpi, regla in KPIS.items():
        for prioridad, etiqueta in enumerate(etiquetas(regla, ticker)):
            unidades = datos["facts"].get("us-gaap", {}).get(etiqueta, {}).get("units", {})
            for moneda, filas in unidades.items():
                for f in filas:
                    if f["form"] not in FORMULARIOS:
                        continue
                    h = {
                        "kpi": kpi,
                        "etiqueta": etiqueta,
                        "prioridad": prioridad,
                        "desde": date.fromisoformat(f.get("start", f["end"])),
                        "hasta": date.fromisoformat(f["end"]),
                        "valor": Decimal(str(f["val"])),
                        "moneda": moneda,
                        "fecha_publicacion": date.fromisoformat(f["filed"]),
                        "documento": f["accn"],
                        "formulario": f["form"],
                        "ejercicio": f["fy"],
                        "periodo_fiscal": f["fp"],
                        "nota": regla.get("notas", {}).get(etiqueta) or regla.get("notas", {}).get(ticker, ""),
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                        f"{f['accn'].replace('-', '')}/{f['accn']}-index.htm",
                    }
                    motivo = revisar(h, regla)
                    if motivo:
                        rechazos.append((motivo, f | {"etiqueta": etiqueta}))
                    else:
                        hechos.append(h)
    return hechos, rechazos


def revisar(h, regla):
    if h["fecha_publicacion"] < h["hasta"]:
        return "publicado antes de cerrar el periodo"
    if (regla["tipo"] == "saldo") != (h["desde"] == h["hasta"]):
        return "saldo con duracion o flujo sin ella"
    if h["valor"] < 0 and not regla.get("negativo"):
        return "valor negativo no esperado"
    if h["moneda"] != "USD":
        return "moneda no esperada"
    return None


def trimestres(hechos, a_fecha=None):
    """Una fila por KPI y trimestre, con lo publicado hasta a_fecha.

    Si la empresa solo publica acumulados, el trimestre se obtiene restando y
    se marca calculado=True. Nunca mezcla etiquetas distintas en una resta.
    """
    a_fecha = a_fecha or date.max
    vistos, fiscal = {}, {}
    orden = sorted(hechos, key=lambda h: (h["fecha_publicacion"], h["documento"]))
    for h in orden:
        if h["fecha_publicacion"] > a_fecha:
            continue
        clave = (h["kpi"], h["etiqueta"], h["desde"], h["hasta"])
        # Los informes repiten cifras antiguas: vale la primera publicacion de cada valor.
        if clave not in vistos or vistos[clave]["valor"] != h["valor"]:
            version = vistos[clave]["version"] + 1 if clave in vistos else 1
            vistos[clave] = h | {"version": version}
        # El trimestre fiscal es el del documento, y su periodo es el mas reciente que contiene.
        if h["hasta"] >= fiscal.get(h["documento"], h)["hasta"]:
            fiscal[h["documento"]] = h
    nombres = {}
    for h in fiscal.values():
        fp = "Q4" if h["periodo_fiscal"] == "FY" else h["periodo_fiscal"]
        nombres.setdefault(h["hasta"], f"{h['ejercicio']}-{fp}")

    elegidos = {}
    for (kpi, etiqueta, desde, hasta), h in vistos.items():
        regla = KPIS[kpi]
        if regla["tipo"] == "saldo" or _es_trimestre(desde, hasta):
            fila = _fila(h, desde, [h], h["valor"])
            _proponer(elegidos, fila, (0, h["prioridad"]))
            continue
        for (k2, e2, d2, h2), corto in vistos.items():
            if (k2, e2, d2) == (kpi, etiqueta, desde) and _es_trimestre(h2 + timedelta(1), hasta):
                fila = _fila(h, h2 + timedelta(1), [h, corto], h["valor"] - corto["valor"])
                _proponer(elegidos, fila, (1, h["prioridad"]))
    filas = [f for _, f in sorted(elegidos.values(), key=lambda x: (x[1]["kpi"], x[1]["hasta"]))]
    return [f | {"trimestre_fiscal": nombres.get(f["hasta"], "")} for f in filas]


def huecos(filas, ultimos=12):
    """KPI y trimestre que faltan entre los ultimos que si tienen otros KPI."""
    fechas = sorted({f["hasta"] for f in filas if KPIS[f["kpi"]]["tipo"] == "flujo"})[-ultimos:]
    hay = {(f["kpi"], f["hasta"]) for f in filas}
    return [(k, d) for k in KPIS for d in fechas if (k, d) not in hay]


def review(rows, published, rejected, today):
    """Reasons for a person to look at a load. An empty list means it is OK."""
    reasons, previous = [], {}
    if rejected:
        reasons.append(f"{rejected} rejected, see table rechazos")
    if (today - published).days > STALE_DAYS:
        reasons.append(f"nothing published for {(today - published).days} days")
    for row in rows:
        kpi, value = row["kpi"], row["valor"]
        low, high = sorted((abs(previous.get(kpi, value)), abs(value)))
        if high > MAX_JUMP.get(kpi, 100) * low:
            times = f"x{high / low:.0f}" if low else "from or to zero"
            reasons.append(f"{kpi} jumped {times} at {row['hasta']}")
        previous[kpi] = value
    return reasons


def _es_trimestre(desde, hasta):
    return 80 <= (hasta - desde).days + 1 <= 100


def _fila(h, desde, partes, valor):
    return {
        "kpi": h["kpi"],
        "etiqueta": h["etiqueta"],
        "desde": desde,
        "hasta": h["hasta"],
        "valor": valor,
        "unidad": h["moneda"],
        "moneda": h["moneda"],
        "semanas": round(((h["hasta"] - desde).days + 1) / 7) if desde != h["hasta"] else "",
        "calculado": len(partes) > 1,
        "version": max(p["version"] for p in partes),
        "vigente": True,
        "fecha_publicacion": max(p["fecha_publicacion"] for p in partes),
        "urls": " ".join(p["url"] for p in partes),
        "nota": h["nota"],
    }


def _proponer(elegidos, fila, rango):
    clave = (fila["kpi"], fila["hasta"])
    if clave not in elegidos or rango < elegidos[clave][0]:
        elegidos[clave] = (rango, fila)


def version_codigo():
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"][:12]
    r = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], check=False, capture_output=True,
                       text=True, cwd=AQUI)
    return r.stdout.strip() or "sin-version"


def cargar(con, empresa, bruto, intentos, carga_id):
    """Guarda una descarga en una transaccion. Repetirla no duplica nada."""
    from psycopg.types.json import Jsonb

    hechos, rechazos = extraer(json.loads(bruto), int(empresa["cik"]), empresa["nombre"], empresa["ticker"])
    if not hechos:
        raise ValueError("la descarga no trae ningun hecho util")
    nuevas = 0
    with con.transaction(), con.cursor() as cur:
        for h in hechos:
            cur.execute(
                """INSERT INTO hechos (entidad, kpi, etiqueta, desde, hasta, valor, moneda,
                       fecha_publicacion, documento, formulario, ejercicio, periodo_fiscal, url, carga_id)
                   VALUES (%(entidad)s, %(kpi)s, %(etiqueta)s, %(desde)s, %(hasta)s, %(valor)s, %(moneda)s,
                       %(fecha_publicacion)s, %(documento)s, %(formulario)s, %(ejercicio)s,
                       %(periodo_fiscal)s, %(url)s, %(carga_id)s)
                   ON CONFLICT DO NOTHING""",
                h | {"entidad": empresa["ticker"], "carga_id": carga_id},
            )
            nuevas += cur.rowcount
            if not cur.rowcount:
                # The filing is already stored: the SEC must still give the same value.
                stored = cur.execute(
                    """SELECT valor FROM hechos WHERE entidad = %s AND etiqueta = %s AND desde = %s
                       AND hasta = %s AND moneda = %s AND documento = %s""",
                    (empresa["ticker"], h["etiqueta"], h["desde"], h["hasta"], h["moneda"], h["documento"]),
                ).fetchone()[0]
                if stored != h["valor"]:
                    change = {"tag": h["etiqueta"], "end": str(h["hasta"]), "filing": h["documento"],
                              "stored": str(stored), "received": str(h["valor"])}
                    rechazos.append(("value changed inside the same filing", change))
        for motivo, dato in rechazos:
            cur.execute("INSERT INTO rechazos VALUES (%s, %s, %s)", (carga_id, motivo, Jsonb(dato)))
        cur.execute(
            """UPDATE cargas SET fin = clock_timestamp(), intentos = %s, huella = %s, ultima_publicacion = %s,
                   filas_nuevas = %s, filas_rechazadas = %s WHERE id = %s""",
            (intentos, hashlib.sha256(bruto).hexdigest(), max(h["fecha_publicacion"] for h in hechos),
             nuevas, len(rechazos), carga_id),
        )
    return hechos, nuevas, len(rechazos)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv")
    args = p.parse_args()
    agente = os.environ.get("SEC_USER_AGENT", "").strip()
    # Con un caracter no valido, el error de Python copiaria el contacto en los registros.
    if not agente or not agente.isascii() or not agente.isprintable():
        sys.exit("[STOP] SEC_USER_AGENT falta o tiene caracteres no validos (solo ASCII, en una linea)")
    import psycopg

    fallos, salida = 0, []
    comunes = {"fecha_extraccion": datetime.now(UTC).date(), "licencia": LICENCIA}
    with open(AQUI / "empresas.csv", encoding="utf-8") as f:
        empresas = list(csv.DictReader(f))
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        con.execute((AQUI / "esquema.sql").read_text(encoding="utf-8"))
        for e in empresas:
            carga_id = con.execute(
                "INSERT INTO cargas (fuente, licencia, entidad, version_codigo) VALUES (%s, %s, %s, %s) RETURNING id",
                (FUENTE, LICENCIA, e["ticker"], version_codigo()),
            ).fetchone()[0]
            try:
                bruto, intentos = descargar(int(e["cik"]), agente)
                hechos, nuevas, rechazadas = cargar(con, e, bruto, intentos, carga_id)
                filas = trimestres(hechos)
                salida += [{"entidad": e["ticker"]} | x | comunes for x in filas]
                faltan = huecos(filas)
                latest = max(h["fecha_publicacion"] for h in hechos)
                reasons = review(filas, latest, rechazadas, date.today())
                if reasons:
                    fallos += 1
                    con.execute("UPDATE cargas SET error = %s WHERE id = %s", ("; ".join(reasons), carga_id))
                status = "REVIEW" if reasons else "OK"
                print(f"[{status}] {e['ticker']}: {nuevas} hechos nuevos, {rechazadas} rechazados, {len(faltan)} huecos")
                for reason in reasons:
                    print(f"     {reason}")
                for kpi, dia in faltan:
                    print(f"     falta {kpi} a {dia}")
            except Exception as ex:  # noqa: BLE001 - una empresa que falla no detiene a las demas
                fallos += 1
                con.execute("UPDATE cargas SET fin = clock_timestamp(), error = %s WHERE id = %s", (repr(ex), carga_id))
                print(f"[STOP] {e['ticker']}: {ex}")
            time.sleep(0.2)
    if args.csv and salida:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, salida[0].keys())
            w.writeheader()
            w.writerows(salida)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
