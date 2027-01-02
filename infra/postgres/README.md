# PostgreSQL local con Docker Compose

Propuesta de Plataforma para un piloto local. El origen es el servicio `db` de [PathfinderSRC](https://github.com/jaterub/PathfinderSRC/blob/7235342e929fe15ada1f5be38c034ac92378b98c/compose.yml), con la [evidencia de su puesta en marcha](https://github.com/jaterub/PathfinderSRC/pull/14). En CCC, Compose crea su propia red y volumen a partir del nombre de proyecto. El servicio escucha dentro de la red de Docker y no publica puertos en Windows.

## Arranque

Desde esta carpeta y con Docker Desktop en modo Linux, crea en local el archivo `.postgres-password` con una contraseña aleatoria propia del piloto. Guárdalo sin BOM y mantenlo fuera de Git. Compose monta el archivo en el contenedor. Respeta los permisos del archivo anfitrión.

`POSTGRES_DB` y `POSTGRES_USER` usan `app` por defecto. Cada proyecto puede elegir otros valores. Usa un nombre distinto con `-p` para que cada instalación tenga su propia red y volumen.

Ejemplo para CCC:

```powershell
$env:POSTGRES_DB = 'ccc'
$env:POSTGRES_USER = 'ccc'
docker compose -p ccc-postgres-smoke config --quiet
docker compose -p ccc-postgres-smoke up -d --wait
'SELECT current_database();' | docker compose -p ccc-postgres-smoke exec -T db sh -ec 'PGPASSWORD=$(cat /run/secrets/postgres_password) exec psql -h 127.0.0.1 -U ccc -d ccc -v ON_ERROR_STOP=1'
```

## Criterio de aceptación de la subida

1. Al arrancar el proyecto aislado `ccc-postgres-smoke`, Compose crea su red y volumen y deja el contenedor en `Healthy`.
2. La consulta SQL por TCP, autenticada con el archivo local, devuelve `ccc`. Guarda la salida de arranque y de la consulta como evidencia de la subida.

La persistencia tras recrear el contenedor y la restauración desde una copia se verificarán cuando CCC tenga su primer registro que conservar.

## Retirada del piloto

Retira los contenedores y la red del piloto con `docker compose -p ccc-postgres-smoke down`. El volumen se conserva para poder reanudar. Guarda una copia verificada antes de retirar datos que quieras conservar. Alterar el archivo de contraseña no rota la contraseña de un volumen ya inicializado.

Responsable propuesto: Plataforma. Verificación independiente: Calidad u Operación. Destino propuesto para el borrador de subida: `infra/postgres/` de CCC AI. El piloto crea una base vacía, preparada para recibir el esquema de CCC mediante su propia migración.
