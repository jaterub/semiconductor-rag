"""Asistente para crear el Kanban de un proyecto y conectarlo con su check (solo stdlib, usa gh y git).

Uso, desde la carpeta del proyecto y con las piezas ya instaladas:
  python agentic-loop/tools/crear_kanban.py --guia   # solo explica los pasos y qué pedirá cada uno
  python agentic-loop/tools/crear_kanban.py          # los hace, preguntando antes de cada cambio
Se puede repetir: mira qué está hecho y sigue por donde se quedó. Nunca lee ni guarda la clave.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

sys.dont_write_bytecode = True  # no dejar __pycache__ en el repo del proyecto
from blueprint_check_parser import parse_canonical  # noqa: E402
from canonical_config import CONFIG, load_config  # noqa: E402
from canonical_plan import desired_nodes  # noqa: E402

SECRETO, VARIABLE = "CANONICAL_PROJECTS_TOKEN", "CANONICAL_SYNC_ENABLED"
WORKFLOW = "sync-blueprint-all.yml"
REPETIR = "python agentic-loop/tools/crear_kanban.py"
RUTAS = ["agentic-loop", CONFIG, "CONTEXTO.md"] + [".github/workflows/" + w for w in (
    WORKFLOW, "sync-blueprint-parent-project.yml", "guard-canonical-closures.yml", "check-hierarchy-tests.yml")]

# (título, qué hace, qué te va a pedir)
PASOS = [
    ("Herramientas y permisos", "Comprueba git, gh, que tus commits no enseñan tu correo y que tu sesión de GitHub puede crear tableros.",
     "Un «s» si hay que poner tu correo oculto de GitHub en este repo. "
     "Si falta el permiso «project»: un código de 8 letras que verás aquí y que se escribe en el navegador."),
    ("Check", "Valida la sección del check en CONTEXTO.md. No cambia nada.",
     "Nada. Si el formato falla, te dice qué línea corregir."),
    ("Configuración", f"Crea {CONFIG}, que une el repo con su tablero. No lleva claves.",
     "El nombre del tablero (Enter acepta el propuesto)."),
    ("Tablero", "Crea el tablero en GitHub Projects y lo enlaza al repo. Si ya existe, lo reutiliza.",
     "Un «s» antes de crear o enlazar."),
    ("Columnas", "Deja las columnas Backlog, In progress y Done.",
     "Un «s» si el tablero está vacío. Si ya tiene tarjetas, o GitHub no deja, el cambio lo haces tú en la web."),
    ("Clave", f"Guarda en el repo el secreto {SECRETO}, con el que GitHub Actions escribe en el tablero.",
     "Crear la clave en la web (se abre ya rellena; GitHub puede pedirte contraseña o doble factor) y pegarla aquí."),
    ("Pull request", "Sube a una rama solo los archivos del Kanban y abre el PR. No lo fusiona.",
     "Un «s» para subir. Después, que revises y fusiones el PR y repitas este comando."),
    ("Ensayo (modo plan)", "Lanza la sincronización en solo lectura y dice cuántos cambios haría.",
     "Un «s» para lanzarlo. Prueba de verdad que la clave funciona."),
    ("Activación", "Enciende la sincronización y crea las issues y las tarjetas.",
     "Escribir ACTIVAR. Es el único paso que no se deshace con un clic."),
]

CAUSAS = [
    ("missing GitHub Issues or Projects token", f"falta el secreto {SECRETO}: repite el paso de la clave"),
    ("HTTP 401", "la clave no vale o ha caducado: crea otra y guárdala con el comando de abajo"),
    ("GraphQL rejected", "la clave no tiene los permisos necesarios: revisa las casillas de la clave clásica"),
    ("cannot update the configured board", "la clave no puede escribir en el tablero: revisa el permiso «project»"),
    ("open Projects titled", "el tablero no está enlazado al repo, su título no coincide o la clave no lo ve"),
    ("Status option missing", "faltan columnas: deben ser Backlog, In progress y Done"),
    ("unmarked candidate", "ya hay una issue cuyo título empieza por un ID del check: cámbiale el título"),
]

CONSULTA = """query($owner:String!,$name:String!) { repository(owner:$owner,name:$name) {
  projectsV2(first:100) { nodes { id number title closed url
    items(first:1,archivedStates:[ARCHIVED,NOT_ARCHIVED]) { totalCount }
    field(name:"Status") { ... on ProjectV2SingleSelectField { id options { id name color description } } }
} } } }"""
CAMBIAR_COLUMNAS = """mutation($f:ID!,$o:[ProjectV2SingleSelectFieldOptionInput!]) {
  updateProjectV2Field(input:{fieldId:$f,singleSelectOptions:$o}) { projectV2Field { __typename } } }"""


class Stop(Exception):
    pass


def ejecutar(args, cwd, entrada=None, interactivo=False):
    """Única puerta a git y gh. En interactivo hablan directamente con la persona y aquí no se captura nada."""
    try:
        if interactivo:
            return subprocess.run(args, cwd=cwd).returncode, ""
        p = subprocess.run(args, cwd=cwd, input=entrada, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return p.returncode, p.stdout if p.returncode == 0 else p.stderr + p.stdout
    except FileNotFoundError:
        return 127, f"no se encuentra «{args[0]}»"


def columnas_que_faltan(opciones):
    tengo = {o["name"].strip().casefold() for o in opciones}
    return [c for c in ("Backlog", "In progress", "Done") if c.casefold() not in tengo]


def columnas_nuevas(opciones):
    """Renombra Todo a Backlog, conserva el resto y añade lo que falte."""
    out = [{k: o[k] for k in ("id", "name", "color", "description")} for o in opciones]
    if "Backlog" in columnas_que_faltan(out):
        for o in out:
            if o["name"].strip().casefold() == "todo":
                o["name"] = "Backlog"
                break
    colores = {"Backlog": "GRAY", "In progress": "YELLOW", "Done": "GREEN"}
    return out + [{"name": c, "color": colores[c], "description": ""} for c in columnas_que_faltan(out)]


class Asistente:
    def __init__(self, root, run=ejecutar, preguntar=input, abrir=webbrowser.open, dormir=time.sleep):
        self.root, self.run, self.preguntar, self.abrir, self.dormir = Path(root), run, preguntar, abrir, dormir

    # --- utilidades ---
    def cmd(self, *args, entrada=None, error=None):
        codigo, texto = self.run(list(args), self.root, entrada=entrada)
        if codigo:
            raise Stop(f"{error or 'falló ' + ' '.join(args[:3])}\n       {texto.strip()[-600:]}")
        return texto

    def json(self, *args, **kw):
        return json.loads(self.cmd(*args, **kw) or "null")

    def gql(self, consulta, **variables):
        cuerpo = json.dumps({"query": consulta, "variables": variables})
        return self.json("gh", "api", "graphql", "--input", "-", entrada=cuerpo)["data"]

    def si(self, texto):
        if self.preguntar(f"  → {texto} (s/n): ").strip().casefold() not in {"s", "si", "sí"}:
            raise Stop(f"no he cambiado nada en este paso. Para seguir: {REPETIR}")

    def tableros(self):
        dueno, nombre = self.repo.split("/", 1)
        repo = self.gql(CONSULTA, owner=dueno, name=nombre)["repository"]
        return [t for t in repo["projectsV2"]["nodes"]
                if t and not t["closed"] and t["title"] == self.config["project_title"]]

    # --- pasos ---
    def herramientas(self):
        for programa, web in (("git", "https://git-scm.com"), ("gh", "https://cli.github.com")):
            self.cmd(programa, "--version", error=f"instala {programa}: {web}")
        self.cmd("gh", "auth", "status", "-h", "github.com",
                 error="tu sesión de GitHub no está iniciada: ejecuta gh auth login")
        datos = self.json("gh", "repo", "view", "--json", "nameWithOwner,isPrivate,defaultBranchRef")
        self.repo, self.privado = datos["nameWithOwner"], datos["isPrivate"]
        rama = (datos["defaultBranchRef"] or {}).get("name")
        if rama != "main":
            raise Stop(f"la rama principal es «{rama}» y debe ser main: los workflows solo actúan en main")
        if "noreply" not in self.run(["git", "config", "user.email"], self.root)[1]:
            yo = self.json("gh", "api", "user")
            oculto = f"{yo['id']}+{yo['login']}@users.noreply.github.com"
            print("  Tus commits enseñarían tu correo a quien pueda leer el repo.")
            self.si(f"¿Uso en este repo tu correo oculto, {oculto}?")
            self.cmd("git", "config", "user.email", oculto)
        dueno = self.repo.split("/")[0]
        lista = ["gh", "project", "list", "--owner", dueno, "--limit", "1"]
        if self.run(lista, self.root)[0]:
            print("  Falta el permiso «project». Ahora verás un código: cópialo, pulsa Enter y pégalo en el navegador.")
            self.si("¿Lo pido ahora?")
            self.run(["gh", "auth", "refresh", "-h", "github.com", "-s", "project"], self.root, interactivo=True)
            self.cmd(*lista, error="sigue sin permiso para tableros")
        return f"repo {self.repo} ({'privado' if self.privado else 'público'})"

    def check(self):
        ruta = self.root / CONFIG
        self.config = None
        if ruta.exists():
            try:
                self.config = load_config(self.root, self.repo)
            except ValueError as e:
                raise Stop(f"{CONFIG} no es válido: {e}")
        seccion = self.config["section"] if self.config else "Check canónico"
        try:
            self.nodos = desired_nodes(parse_canonical(
                (self.root / "CONTEXTO.md").read_text(encoding="utf-8"), section=seccion))
        except FileNotFoundError:
            raise Stop("no existe CONTEXTO.md en la raíz del proyecto")
        except ValueError as e:
            raise Stop(f"el check no es válido: {e}\n"
                       f"       Formato: título «## {seccion}», bloques P1, tareas P1.1 y al menos una tarea por bloque.")
        tareas = sum("." in n for n in self.nodos)
        return f"{len(self.nodos) - tareas} bloques y {tareas} elementos dentro"

    def configuracion(self):
        if self.config:
            return f"ya existe; tablero «{self.config['project_title']}»"
        propuesto = self.repo.split("/")[1] + " CAN"
        titulo = self.preguntar(f"  → Nombre del tablero [{propuesto}]: ").strip() or propuesto
        datos = {"repository": self.repo, "project_title": titulo, "section": "Check canónico", "marker": "CHECK-ID"}
        ruta = self.root / CONFIG
        ruta.parent.mkdir(exist_ok=True)
        ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        self.config = load_config(self.root, self.repo)
        return f"creado {CONFIG}"

    def tablero(self):
        titulo, dueno = self.config["project_title"], self.repo.split("/")[0]
        hallados = self.tableros()
        nuevo = False
        if not hallados:
            sueltos = [p for p in self.json("gh", "project", "list", "--owner", dueno, "--limit", "1000",
                                            "--format", "json")["projects"] if p["title"] == titulo]
            if len(sueltos) > 1:
                raise Stop(f"hay {len(sueltos)} tableros llamados «{titulo}»: cambia el nombre de los que sobren")
            if sueltos:
                self.si(f"Ya tienes un tablero «{titulo}» sin enlazar. ¿Lo enlazo a {self.repo}?")
                numero = sueltos[0]["number"]
            else:
                self.si(f"¿Creo el tablero «{titulo}» y lo enlazo a {self.repo}?")
                numero = self.json("gh", "project", "create", "--owner", dueno, "--title", titulo,
                                   "--format", "json")["number"]
                nuevo = True
            self.cmd("gh", "project", "link", str(numero), "--owner", dueno, "--repo", self.repo)
            for _ in range(5):  # GitHub tarda unos segundos en mostrar el enlace
                hallados = self.tableros()
                if hallados:
                    break
                self.dormir(2)
        if len(hallados) != 1:
            raise Stop(f"esperaba un tablero abierto «{titulo}» enlazado al repo y veo {len(hallados)}")
        self.board = hallados[0]
        if nuevo:
            print("  Opcional, en la web: «+ New view» → Board, para verlo por columnas. GitHub lo crea como tabla.")
        return self.board["url"]

    def columnas(self):
        campo = self.board.get("field") or {}
        if not campo.get("options"):
            raise Stop("el tablero no tiene el campo Status: créalo en la web (Settings → + New field → Single select)")
        if not columnas_que_faltan(campo["options"]):
            return "Backlog, In progress y Done"
        if self.board["items"]["totalCount"] == 0:
            self.si("El tablero está vacío. ¿Pongo las columnas Backlog, In progress y Done?")
            try:
                self.gql(CAMBIAR_COLUMNAS, f=campo["id"], o=columnas_nuevas(campo["options"]))
            except Stop:
                print("  GitHub no me ha dejado cambiarlas.")
        faltan = columnas_que_faltan(self.tableros()[0]["field"]["options"])
        if faltan:
            print("  Hazlo tú en la web, porque puede haber tarjetas que usan esas columnas:")
            print(f"   1. Abre {self.board['url']}/settings\n   2. A la izquierda, entra en «Status».")
            print(f"   3. Deben existir Backlog, In progress y Done. Falta: {', '.join(faltan)}. «Todo» pasa a «Backlog».")
            self.preguntar("  → Pulsa Enter cuando esté guardado: ")
            faltan = columnas_que_faltan(self.tableros()[0]["field"]["options"])
            if faltan:
                raise Stop(f"todavía falta: {', '.join(faltan)}")
        return "Backlog, In progress y Done"

    def clave(self):
        guardar = ["gh", "secret", "set", SECRETO, "--repo", self.repo]
        def existe():
            return SECRETO in {s["name"] for s in self.json("gh", "secret", "list", "--repo", self.repo, "--json", "name")}
        if existe():
            return f"el secreto ya existe. Para cambiarlo: {' '.join(guardar)}"
        permisos = "repo,project" if self.privado else "project"
        enlace = f"https://github.com/settings/tokens/new?scopes={permisos}&description=CCC%20CAN%20sync%20{self.repo.split('/')[1]}"
        print("  No necesitas un gestor de contraseñas: la clave va de la web a este repo y no se guarda en ningún otro sitio.")
        print(f"  Créala en la web, una por proyecto:\n   1. Abre {enlace}")
        print("   2. GitHub puede pedirte la contraseña o el doble factor.")
        print("   3. Expiration: 90 días. Apunta la fecha: al caducar, el tablero deja de actualizarse.")
        print(f"   4. Casillas: deja solo las que ya vienen marcadas ({permisos.replace(',', ' y ')}).")
        print("   5. «Generate token» y copia la clave. GitHub no la vuelve a enseñar: no cierres la página hasta pegarla aquí.")
        print("  No la pegues en un chat, una nota ni un archivo. Si la pierdes, crea otra; no hace falta recuperarla.")
        if self.privado:
            print("  ⚠️ «repo» abre todos tus repos privados. Hace falta porque este lo es. Si la clave se filtra, bórrala en\n"
                  "     https://github.com/settings/tokens")
        if self.preguntar("  → ¿Abro esa página en el navegador? (s/n): ").strip().casefold() in {"s", "si", "sí"}:
            self.abrir(enlace)
        self.preguntar("  → Pulsa Enter cuando tengas la clave copiada: ")
        print("  Ahora gh te pide la clave. Pégala y pulsa Enter; es normal que no se lea en pantalla.")
        self.run(guardar, self.root, interactivo=True)
        if not existe():
            raise Stop("la clave no se ha guardado")
        return "guardada. Si funciona o no, lo dirá el ensayo"

    def pendientes(self):
        """Archivos del Kanban sin commit; nunca otros archivos del proyecto."""
        rutas = RUTAS + ([".claude/piezas.json"] if self.privado else [])
        salida = self.cmd("git", "status", "--porcelain", "-z", "--no-renames", "-uall", "--", *rutas)
        return [x[3:] for x in salida.split("\0") if x and "__pycache__" not in x]

    def pull_request(self):
        self.cmd("git", "fetch", "origin", "main")
        archivos = self.pendientes()
        distinto = self.run(["git", "diff", "--quiet", "origin/main", "--", *RUTAS], self.root)[0]
        if not archivos and not distinto:
            return "los archivos ya están en main"
        rama = self.cmd("git", "branch", "--show-current").strip()
        if not rama:
            raise Stop("no estás en ninguna rama: ejecuta git switch main")
        if not archivos and self.run(["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"], self.root)[0] == 0:
            raise Stop(f"tu carpeta va por detrás de GitHub: git switch main; git pull --ff-only; {REPETIR}")
        pyproject = self.root / "pyproject.toml"
        if pyproject.exists():
            texto = pyproject.read_text(encoding="utf-8")
            if "[tool.ruff" in texto and "agentic-loop" not in texto:
                print('  Ojo: ruff revisará también las piezas y dará avisos. En [tool.ruff] de pyproject.toml añade:\n'
                      '       extend-exclude = ["agentic-loop"]')
        if archivos:
            print("  Se subirá solo esto:", *archivos, sep="\n    ")
        self.si("¿Subo la rama y abro el PR?")
        if archivos:
            if rama == "main":
                rama = "chore/kanban"
                self.cmd("git", "switch", "-c", rama)
            self.cmd("git", "add", "--", *archivos)
            self.cmd("git", "commit", "-m", "chore: conectar el check con su Kanban", "--", *archivos)
        self.cmd("git", "push", "-u", "origin", rama,
                 error="no se pudo subir. Si habla de «workflow»: gh auth refresh -h github.com -s workflow")
        abiertos = self.json("gh", "pr", "list", "--repo", self.repo, "--head", rama, "--state", "open", "--json", "url")
        url = abiertos[0]["url"] if abiertos else self.cmd(
            "gh", "pr", "create", "--repo", self.repo, "--base", "main", "--head", rama,
            "--title", "Conectar el check con su Kanban",
            "--body", "Instala las piezas check/ficha y check/kanban de CCC y su configuración. "
                      "La sincronización sigue apagada hasta activarla.").strip()
        raise Stop(f"te toca a ti: revisa y fusiona {url}\n"
                   f"       Después: git switch main; git pull --ff-only; {REPETIR}")

    def lanzar(self, modo):
        """Lanza el workflow, espera y devuelve (bien, registro)."""
        def ultimo():
            filas = self.json("gh", "run", "list", "--repo", self.repo, "--workflow", WORKFLOW,
                              "--event", "workflow_dispatch", "--limit", "1", "--json", "databaseId")
            return filas[0]["databaseId"] if filas else None
        antes = ultimo()
        self.cmd("gh", "workflow", "run", WORKFLOW, "--repo", self.repo, "--ref", "main", "-f", f"mode={modo}")
        for _ in range(30):
            self.dormir(2)
            actual = ultimo()
            if actual != antes:
                break
        else:
            raise Stop(f"GitHub no ha arrancado el workflow: mira https://github.com/{self.repo}/actions")
        print(f"  En marcha: https://github.com/{self.repo}/actions/runs/{actual}")
        self.run(["gh", "run", "watch", str(actual), "--repo", self.repo], self.root, interactivo=True)
        fin = self.json("gh", "run", "view", str(actual), "--repo", self.repo, "--json", "status,conclusion")
        if fin["status"] != "completed":
            raise Stop(f"el workflow sigue en marcha: espera a que acabe en GitHub y repite {REPETIR}")
        return fin["conclusion"] == "success", self.run(["gh", "run", "view", str(actual), "--repo", self.repo, "--log"], self.root)[1]

    def fallo(self, registro):
        causa = next((c for texto, c in CAUSAS if texto in registro), "abre el enlace de arriba y mira el paso en rojo")
        return Stop(f"la sincronización ha fallado: {causa}\n"
                    f"       Cambiar la clave: gh secret set {SECRETO} --repo {self.repo}")

    def cambios(self):
        bien, registro = self.lanzar("plan")
        if not bien:
            raise self.fallo(registro)
        hallado = re.search(r"PLAN: (\d+) changes", registro)
        if not hallado:
            raise Stop("el ensayo ha terminado, pero no encuentro el número de cambios en su registro")
        return int(hallado[1])

    def ensayo(self):
        self.si("¿Lanzo el ensayo? No escribe nada")
        self.n = self.cambios()
        return f"la clave funciona; haría {self.n} cambios"

    def activacion(self):
        variables = self.json("gh", "variable", "list", "--repo", self.repo, "--json", "name,value")
        activa = {"name": VARIABLE, "value": "true"} in [{k: v[k] for k in ("name", "value")} for v in variables]
        if activa and self.n == 0:
            return "ya estaba activa y el tablero coincide con el check"
        print(f"  ⚠️ LEER CON CALMA: hará {self.n} cambios para dejar {len(self.nodos)} issues en {self.repo}.")
        if not self.privado:
            print("  El repo es público: cualquiera podrá leer esas issues.")
        print("  Desde entonces, cada cambio del check en main actualiza el tablero solo.")
        if self.preguntar("  → Escribe ACTIVAR para seguir: ").strip() != "ACTIVAR":
            raise Stop(f"no he activado nada. Para seguir: {REPETIR}")
        if not activa:
            self.cmd("gh", "variable", "set", VARIABLE, "--body", "true", "--repo", self.repo)
        bien, registro = self.lanzar("apply")
        if not bien and "detected drift" in registro:
            print("  GitHub aún no mostraba todo lo escrito. Es normal la primera vez: lo repito una vez.")
            bien, registro = self.lanzar("apply")
        if not bien:
            print(f"  La sincronización queda encendida. Para apagarla: gh variable set {VARIABLE} --body false --repo {self.repo}")
            raise self.fallo(registro)
        quedan = self.cambios()
        if quedan:
            raise Stop(f"ha terminado, pero quedan {quedan} cambios por aplicar: repite {REPETIR}")
        return f"tablero al día: {self.board['url']}"

    def todo(self):
        metodos = (self.herramientas, self.check, self.configuracion, self.tablero, self.columnas,
                   self.clave, self.pull_request, self.ensayo, self.activacion)
        for i, metodo in enumerate(metodos, 1):
            cabecera(i)
            print(f"  [OK] {metodo()}")


def cabecera(i):
    titulo, hace, pide = PASOS[i - 1]
    print(f"\nPaso {i} de {len(PASOS)} · {titulo}\n  Qué hace: {hace}\n  Te va a pedir: {pide}", flush=True)


def main(argv=None):
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Crea el Kanban de un proyecto paso a paso")
    ap.add_argument("--guia", action="store_true", help="solo explica los pasos; no hace nada")
    if ap.parse_args(argv).guia:
        for i in range(1, len(PASOS) + 1):
            cabecera(i)
        return 0
    try:
        Asistente(Path(__file__).resolve().parents[2]).todo()
    except Stop as e:
        print(f"  [STOP] {e}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print(f"\n  [STOP] parado a mitad de paso. Para seguir donde estabas: {REPETIR}")
        return 1
    print("\n[OK] Kanban creado y sincronizado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
