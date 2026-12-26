# Datos: cuentas trimestrales desde la SEC

Descarga las cuentas de cinco empresas (NVIDIA, Micron, Applied Materials, Qualcomm y MP Materials) desde la API oficial
de la SEC, las guarda en Postgres y calcula seis KPI por trimestre: ventas, coste de ventas, inventario, cobros
pendientes, caja operativa e inversion en activos fijos.

```bash
uv sync
export DATABASE_URL=... SEC_USER_AGENT="Nombre contacto@ejemplo.com"
uv run python -m datos.edgar --csv trimestres.csv
uv run pytest
```

Son estas cinco porque presentan sus cuentas trimestrales en la SEC y cubren partes distintas de la cadena: chips de IA,
memoria, equipos, chips para dispositivos y robots, e imanes. Van en orden alfabetico; no es una seleccion de inversion.

## Decisiones

- **No se mira al futuro.** Cada cifra guarda su fecha de publicacion; `trimestres(hechos, a_fecha)` devuelve solo lo que
  se sabia ese dia. Una correccion posterior es otra fila, nunca sustituye a la anterior.
- **Trimestres calculados, marcados.** Las empresas suelen publicar acumulados: el trimestre sale de restar y lleva
  `calculado=True` y los enlaces a los dos documentos.
- **Repetir no duplica.** Cada empresa se carga en una transaccion; si se corta, no queda nada a medias.
- **Los huecos se avisan**, no se rellenan.
- **El trimestre fiscal es el de la empresa**: el `2026-Q4` de Micron cierra en septiembre de 2026. `semanas` avisa de los
  trimestres de 14 semanas, que no se comparan sin mas con uno de 13.
- **`version`** cuenta los valores distintos publicados para ese periodo. El CSV solo trae lo vigente (`vigente=True`).
- **El contacto de `SEC_USER_AGENT` no se muestra ni se guarda**, y las pruebas no lo necesitan: usan una respuesta de la
  SEC guardada en `pruebas/respuestas`.

## Comprobado

El 26-12-2026, las cifras de estos KPI en los 63 informes que hay tras la muestra se compararon con el documento original
de la SEC: 973 de 973 iguales. Eso comprueba el origen; los trimestres calculados salen despues, restando.

## Limites conocidos

- `cobros_pendientes` no es comparable entre todas: Qualcomm incluye otros cobros; Micron, solo la partida mas estrecha.
- `coste_ventas` de MP Materials excluye la amortizacion, y falta su cuarto trimestre de 2023.
- Un trimestre calculado puede diferir en 1 millon del publicado, porque los acumulados vienen redondeados.
- `inventario` de MP Materials es solo el corriente.
- TSMC queda para la segunda tanda: el 26-12-2026 la API solo traia sus cuentas hasta 2024.

Fuente: SEC EDGAR. Este proyecto no esta afiliado a la SEC ni avalado por ella. No es asesoramiento financiero.
