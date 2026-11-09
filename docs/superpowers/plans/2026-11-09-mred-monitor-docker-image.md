# Imágenes Docker MRED de XoneMonitorCore (intg / prod) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generar desde Mred_Monitor una imagen Docker de XoneMonitorCore por entorno
(`<ver>-intg`, `<ver>-prod`) con `dist/<entorno>/` horneado y sin secretos, igual que
`Mred_ITF/docker/build_image.py` hace con ITF.

**Architecture:** `build.py` (sin cambios de código) sigue generando `dist/<entorno>/`.
Un script nuevo, `docker/build_image.py`, copia `dist/<entorno>/` a un staging fuera de
OneDrive, reescribe las rutas de servidor a rutas de contenedor (opción B), verifica y hace
`docker build` de un Dockerfile fino `FROM xone-monitor-core:<ver>` que añade `Monitor/` y un
`appsettings.Docker.json` por imagen. Los secretos llegan en runtime (AddKeyPerFile).

**Tech Stack:** Python 3 (solo librería estándar, `unittest`), Docker, XoneMonitorCore (.NET 10).

**Spec:** no hay documento aparte; las decisiones están en la sección «Decisiones» de abajo
(conversación del 2026-11-09 con el usuario). Referencia del patrón:
`Mred_ITF/docker/build_image.py`, `Mred_ITF/docker/README.md`,
`Mred_ITF/.claude/agents/mred-image-builder.md`.

## Decisiones (spec)

1. **Opción B:** las imágenes son para compose/AKS. Rutas de contenedor: `Monitor/` en
   `/app/Monitor/`, repositorio en `/var/xonerepository/`. Se reescriben en el staging, `dist/`
   no se toca.
2. **Healthz (revisado en la ejecución):** `##GP_URLMREDAPI##` no sirve porque XoneMonitorCore no sustituye `##GP_` en las url de `healthCheck`. La fuente se queda con `{{HEALTHZ_HOST}}` y `build_image.py` cambia `http://<HEALTHZ_HOST>:6060/` por `http://<URLMREDAPI>/` en el staging. Texto original: **Healthz:** la URL `http://{{HEALTHZ_HOST}}:6060/healthz` de `monitor_avisos.json` pasa a
   `http://##GP_URLMREDAPI##/healthz` en la fuente. En servidor resuelve igual
   (`URLMREDAPI` = `localhost:6060` int, `192.168.1.14:6060` prod).
3. **`comands/` y el monitor de xonebd:** fuera de esta versión. `MANAGE-TRANSFORM-MADRUGADA` se apaga en la imagen (revisión final).
4. **Versionado como ITF:** el usuario libera `<ver>` de XoneMonitorCore → se construye la
   genérica `registry.xonefactory.ai/mred/xone-monitor-core:<ver>` desde un worktree limpio
   del commit `^<ver> ` del repo XoneMonitorCore, y encima `<ver>-intg` y `<ver>-prod`.
5. **`I_FILL_EXCEL`:** nuevo flag `I_FILL_EXCEL_ENABLED` (`true` int, `false` prod): en prod
   no existen `FORMS`, `OUT` ni `formularios/`.
6. **Formularios:** no se copian al repo ni a la imagen; se montan en runtime en
   `/app/Monitor/formularios` (solo int).
7. **Appsettings:** uno por imagen, en `docker/config/<env>/appsettings.Docker.json`, sin
   secretos. No en la raíz (build.py lo compilaría y acabaría en el `Monitor/` del servidor).

## Global Constraints

- Tags: `registry.xonefactory.ai/mred/xone-monitor-core:<ver>-intg` y `:<ver>-prod`; `<ver>` = `M.A.B.C`. Nunca `latest` ni push.
- `dist/int` → sufijo `intg`, `dist/prod` → `prod`.
- Staging en `C:/tmp/mred-monitor-image/<intg|prod>/` (en Linux `/tmp/...`), nunca dentro de OneDrive.
- `config/` y `env/` de Mred_Monitor: solo lectura (CLAUDE.md). `build.py` no se modifica.
- Ningún fichero copiado desde `C:\paco\mred-compose` hacia Mred_Monitor. No leer `secrets/` ni `.monitor.env` de mred-compose.
- Python solo librería estándar; se ejecuta con `python -I`.
- Ficheros de texto: se leen/escriben en bytes (`read_bytes().decode("utf-8")`) para conservar CRLF/LF tal cual. Nada de `sed -i` (ver docs/COMPILACION.md §10).
- Commits: el repo tiene cambios sin commitear del usuario (`build.py`, `docs/COMPILACION.md`, `resources/`, plantillas borradas). No se commitea nada sin OK expreso, y nunca se añaden esos ficheros ajenos a la tarea.

## Review Focus

1. **Ficheros huérfanos en `dist/`** (el build es incremental y no borra): una plantilla que ya no tiene fuente se hornearía. Esperado: error y no se construye. → Task 3, `test_orphan_in_dist_fails`.
2. **Ruta de servidor de otro entorno o con otro vhost** (`/var/www/vhosts/xoneidebd.com/...`, o `xoneideintcore.com` en prod): esperado error, no reescritura silenciosa. → Task 3, `test_unknown_vhost_left_fails` y `test_prod_contains_int_marker_fails`.
3. **`##GP_X##` sin valor en el appsettings de la imagen** solo en checkings activos; uno desactivado (I_FILL_EXCEL en prod) no debe bloquear. → Task 3, `test_gp_coverage_ignores_disabled_checking`.
4. **Ficheros binarios (png)** en el staging: deben copiarse byte a byte y no romper la verificación. → Task 3, `test_binary_copied_untouched`.
5. **Plantilla XML que ya venía mal formada en `dist/`**: no debe bloquear (build.py la tolera); solo es error si la reescritura la rompe. → Task 3, `test_xml_invalid_in_dist_tolerated`.

---

### Task 1: Fuente — healthz por `##GP_URLMREDAPI##` y flag `I_FILL_EXCEL_ENABLED`

**Files:**
- Modify: `monitor_avisos.json` (línea con `"url": "http://{{HEALTHZ_HOST}}:6060/healthz"`)
- Modify: `monitor_otros.json` (el `"enable"` del checking `I_FILL_EXCEL`)
- Modify: `.env.int`, `.env.prod` (quitar `HEALTHZ_HOST`, añadir `I_FILL_EXCEL_ENABLED`)
- Modify: `docs/COMPILACION.md` (tablas de §1 y §3: quitar `HEALTHZ_HOST`, añadir el flag)

**Interfaces:**
- Produces: `dist/int` y `dist/prod` sin `localhost:6060` ni `192.168.1.14`; `I_FILL_EXCEL.enable` = `true` en int y `false` en prod.

- [ ] **Step 1: Edición binaria** (Python, `read_bytes`/`write_bytes`, sin `sed -i`):
  - `monitor_avisos.json`: `"http://{{HEALTHZ_HOST}}:6060/healthz"` → `"http://##GP_URLMREDAPI##/healthz"`.
  - `monitor_otros.json`, checking `I_FILL_EXCEL`: `"enable": true` → `"enable": "{{I_FILL_EXCEL_ENABLED}}"` (con comillas: build.py las quita al generar).
  - `.env.int`: borrar `HEALTHZ_HOST=...`, añadir `I_FILL_EXCEL_ENABLED=true`. `.env.prod`: borrar `HEALTHZ_HOST=...`, añadir `I_FILL_EXCEL_ENABLED=false`, con comentario `# en prod no hay FORMS/OUT ni formularios/`.
- [ ] **Step 2: Validar** — `python -I build.py --check`. Esperado: `Terminado sin errores.`, sin aviso «clave definida y no usada».
- [ ] **Step 3: Compilar** — `python -I build.py`. Esperado: `~ config/monitor_avisos.json` y `~ config/monitor_otros.json` en ambos entornos; línea `[prod] sin comillas: I_FILL_EXCEL_ENABLED=false en monitor_otros.json:<n>`.
- [ ] **Step 4: Comprobar salida**

```bash
grep -rn "6060/healthz" dist/*/config/monitor_avisos.json   # ambos: http://##GP_URLMREDAPI##/healthz
grep -rEn "localhost:6060|192\.168\.1\.14" dist/            # vacío
python -I -c "import json;[print(e,[c['enable'] for c in json.load(open(f'dist/{e}/config/monitor_otros.json',encoding='utf-8'))['checkings'] if c['name']=='I_FILL_EXCEL']) for e in ('int','prod')]"
# int [True]   prod [False]
```
- [ ] **Step 5: Actualizar `docs/COMPILACION.md`** (tabla «Lo que realmente cambia», «Estado actual», «Claves disponibles», tabla de flags + `I_FILL_EXCEL`).
- [ ] **Step 6: Commit (solo con OK del usuario)** — `git add monitor_avisos.json monitor_otros.json .env.int .env.prod docs/COMPILACION.md`; mensaje `Healthz por ##GP_URLMREDAPI## y flag I_FILL_EXCEL_ENABLED`.

> Aviso para el despliegue en servidor: estos dos JSON cambian también para el despliegue
> clásico. En prod `I_FILL_EXCEL` aparece como checking nuevo **desactivado**.

---

### Task 2: Appsettings por imagen

**Files:**
- Create: `docker/config/int/appsettings.Docker.json`
- Create: `docker/config/prod/appsettings.Docker.json`
- Test: `docker/tests/test_appsettings.py`

**Interfaces:**
- Produces: `Configuration.GlobalParameters` con las claves que consume Task 3 (comparación sin distinguir mayúsculas con `##GP_<CLAVE>##`).

Estructura: la de `Configuration` de XoneMonitorCore (`Url`, `ApplicationName`, `MultipleFiles`,
`PathMonitorFile`, `Interval`, `Broker`, `WaitTime`, `UseUTCInCronExpression`, `GlobalParameters`,
`DefaultValues`, `ErrorLog`, `Smtp`, `ConnectionStrings[0]`). Escribir de cero, no copiar de mred-compose.

| Clave | int | prod |
|---|---|---|
| `Url` | `http://0.0.0.0:8080` | igual |
| `ApplicationName` | `XoneMonitorCore INT` | `XoneMonitorCore` |
| `PathMonitorFile` | `Monitor/config/` | igual |
| `MultipleFiles` / `Interval` / `Broker` / `WaitTime` / `UseUTCInCronExpression` | `true` / `"60"` / `false` / `60` / `false` | igual |
| `GP.MonitorPath` | `/app/Monitor/` | igual |
| `GP.ReplicaFiles` | `/var/xonerepository/ReplicaFiles/1KEGG99N/` | `/var/xonerepository/ReplicaFiles/AAUMWQVC/` |
| `GP.CLEANUPDATEPATHAPP` | `/var/xonerepository/Updates/1KEGG99N` | `.../Updates/AAUMWQVC` |
| `GP.PROVISIONINGPATH` | `/var/xonerepository/Provisioning/1KEGG99N` | `.../Provisioning/AAUMWQVC` |
| `GP.URLIFS` | `iberdrola-fsm-tst.ifs.cloud` | `iberdrola-fsm-prd.ifs.cloud` |
| `GP.IFSUSER` | `INT_MOVILIDAD` | `INT_MOVILIDAD` |
| `GP.ENV` | `MRED INTEGRACIÓN` | `MRED PRODUCCIÓN` |
| `GP.URLMREDAPI` | `xonemredapi:8080` (servicio compose) | `192.168.1.14:6060` |
| `GP.FORMS` / `GP.OUT` | `/app/Monitor/formularios` / `/var/xonerepository/ReplicaFiles/1KEGG99N` | ausentes |
| `GP.LOGS*PATH` (las 12: MONITOR, API, MANAGER, ITF, ITF2, LIVE, WEBCORE, IDS, PROVISIONING, REPLICASELECT, REPLICA, GEOMAPDEALER) | `/var/core/<servicio>/logs` (`LogFiles` para provisioningcore, xonerepserver, xonerepserverselect), mismos nombres que el appsettings de servidor | igual |
| `Smtp` | `smtp.gmail.com`, puerto `587`, `StartTls`, `Tls12;Tls13`, `UserName` `MonitorMred_INT`, `MailFrom` el actual | `UserName` `MonitorMred` |
| `ConnectionStrings[0]` | `Name` `default`, `ProviderName` `MySql.Data.MySqlClient`, `MidNumber` `9999`, `FormatDate` `yyyy/MM/dd`, `RowidFieldName` `ROWID`, `SqlFieldName` `CGSSQL` | igual |

Secretos **vacíos** (`""`) en el fichero; llegan por AddKeyPerFile:
`IFSPASS`, `MREDMONITORAUTH`, `Smtp.SmtpPassword`, `ErrorLog.ConnectionString`,
`ConnectionStrings[0].ConnectionString`.

- [ ] **Step 1: Test** `docker/tests/test_appsettings.py` (unittest, recorre `int` y `prod`):
  - `test_parses` — `json.loads` OK.
  - `test_secrets_empty` — los 5 secretos de arriba existen y valen `""`.
  - `test_container_paths` — ningún valor contiene `/var/www/vhosts`.
  - `test_env_markers` — int no contiene `AAUMWQVC` ni `xoneidecore.com`; prod no contiene `1KEGG99N` ni `xoneideintcore`.
  - `test_forms_only_int` — `FORMS` y `OUT` en int, no en prod.
- [ ] **Step 2:** `python -I -m unittest discover -s docker/tests -v` → FAIL (no existen los ficheros).
- [ ] **Step 3:** Crear los dos JSON con la tabla.
- [ ] **Step 4:** Mismo comando → PASS.
- [ ] **Step 5: Commit (solo con OK)** — `git add docker/config docker/tests/test_appsettings.py`.

---

### Task 3: `build_image.py` — staging, reescritura y verificación

**Files:**
- Create: `docker/build_image.py`
- Test: `docker/tests/test_build_image.py`

**Interfaces:**
- Consumes: `build.py` como módulo (`sys.path.insert(0, ROOT)`; `import build`): `build.load_environment(env) -> (dict, set)` (usa `VHOST`), `build.discover_sources()`, `build.discover_resources()`, `build.destination_for(source, env)`, `build.parses_as_xml(text)`, `build.BuildError`.
- Produces (para Task 4):
  - `ENV_TAGS = {"int": "intg", "prod": "prod"}`, `REPO = "registry.xonefactory.ai/mred/xone-monitor-core"`, `STAGING_ROOT`.
  - `class ImageError(Exception)`.
  - `expected_files(env: str) -> set[Path]` — rutas relativas a `dist/<env>/` que build.py produciría (fuentes + recursos).
  - `check_dist(env: str) -> None` — `ImageError` si falta un esperado (mensaje: ejecuta `python build.py -e <env>`) o sobra alguno (huérfano, con su nombre).
  - `rewrite_paths(text: str, vhost: str) -> str` — `/var/www/vhosts/<vhost>/core/xonemonitorcore/Monitor/` → `/app/Monitor/`; `/var/www/vhosts/<vhost>/xonerepository/` → `/var/xonerepository/`.
  - `stage(env: str) -> Path` — limpia `STAGING_ROOT/<tag>/`, copia `dist/<env>/` a `<staging>/Monitor/` (`.xml/.json/.html` reescritos con `rewrite_paths`; resto byte a byte), copia `docker/config/<env>/appsettings.Docker.json` y `docker/Dockerfile`.
  - `verify(staging: Path, env: str) -> None` — junta todos los problemas y lanza un único `ImageError`.

Reglas de `verify` (sobre `<staging>/Monitor/` salvo que se diga):
- queda `/var/www/vhosts` → error (fichero:línea);
- queda `{{[A-Z][A-Z0-9_]*}}` en `.xml`/`.json` → error;
- `.json` que no parsea → error; `.xml` que no parsea **y** el de `dist/` sí → error;
- prod contiene `xoneideintcore|1KEGG99N`, o int contiene `xoneidecore\.com|AAUMWQVC` → error;
- fichero `*adminsdk*.json` o texto `"private_key"` → error (Firebase va montado, nunca horneado);
- `password=`/`pwd=` con valor (misma regex `PASSWORD_VALUE` de Mred_ITF) → error;
- cobertura `##GP_X##`: tokens de `.xml`/`.html` + tokens de cada elemento de `checkings`/`maintenances` de los `monitor_*.json` cuyo `enable` no sea `false` (y lo que haya fuera de esos arrays). Cada `X` debe existir, sin distinguir mayúsculas, en `GlobalParameters` del `appsettings.Docker.json` del staging → si no, error con el nombre del token.
- Solo se leen como texto `.xml/.json/.html`; los binarios no se inspeccionan.

- [ ] **Step 1: Tests** en `docker/tests/test_build_image.py`, con un `dist` y un `ROOT` falsos en `tempfile.TemporaryDirectory` (parchear `build.DIST`, `build.ROOT`, `build.RESOURCES`, `build_image.DIST`, `build_image.STAGING_ROOT`, `build_image.DOCKER_DIR`):
  - `test_rewrite_paths` — `'/var/www/vhosts/xoneidecore.com/core/xonemonitorcore/Monitor/logo.png'` con vhost `xoneidecore.com` → `'/app/Monitor/logo.png'`; `.../xonerepository/ReplicaFiles/AAUMWQVC/x` → `/var/xonerepository/ReplicaFiles/AAUMWQVC/x`.
  - `test_rewrite_keeps_crlf` — un texto con `\r\n` conserva el mismo número de `\r`.
  - `test_orphan_in_dist_fails` — fichero extra `Viejo.xml` en dist → `ImageError` que contiene `Viejo.xml`.
  - `test_missing_in_dist_fails` — falta un esperado → `ImageError` que contiene `build.py -e`.
  - `test_unknown_vhost_left_fails` — `/var/www/vhosts/xoneidebd.com/...` en una plantilla → `ImageError` con `/var/www/vhosts`.
  - `test_prod_contains_int_marker_fails` — `1KEGG99N` en un fichero de prod → `ImageError`.
  - `test_firebase_rejected` — fichero `x-firebase-adminsdk-y.json` en dist → `ImageError`.
  - `test_gp_missing_fails` — `##GP_NOEXISTE##` en checking activo → `ImageError` con `NOEXISTE`.
  - `test_gp_coverage_ignores_disabled_checking` — `##GP_FORMS##` solo en checking con `"enable": false` y sin `FORMS` en appsettings → sin error.
  - `test_gp_case_insensitive` — `##GP_MONITORPATH##` con clave `MonitorPath` → sin error.
  - `test_binary_copied_untouched` — png con bytes arbitrarios (no UTF-8) → copia idéntica y `verify` no falla.
  - `test_xml_invalid_in_dist_tolerated` — XML mal formado igual en dist y staging → sin error.
- [ ] **Step 2:** `python -I -m unittest discover -s docker/tests -v` → FAIL (no existe `build_image`).
- [ ] **Step 3:** Implementar en `docker/build_image.py` las funciones del bloque Interfaces.
- [ ] **Step 4:** Mismo comando → PASS (todos).
- [ ] **Step 5: Prueba real sin build** (requiere Task 4 Step 1 para el CLI; si se hace antes, llamar a `stage`/`verify` desde un `python -I -c`): staging de int y prod sin errores, y `grep -rc "/var/www/vhosts" C:/tmp/mred-monitor-image/` → todo `0`.
- [ ] **Step 6: Commit (solo con OK)** — `git add docker/build_image.py docker/tests/test_build_image.py`.

---

### Task 4: CLI, Dockerfile, construcción y README

**Files:**
- Modify: `docker/build_image.py` (añadir `main()`)
- Create: `docker/Dockerfile`
- Create: `docker/README.md`

**Interfaces:**
- Consumes: Task 3 (`check_dist`, `stage`, `verify`, `ENV_TAGS`, `REPO`, `ImageError`).
- Produces: CLI `python -I docker/build_image.py -e <int|prod>... --monitor-version M.A.B.C [--no-build]`; imprime `OK: <tag>` por imagen; código 0/1 (2 si la versión no es `M.A.B.C`).

- [ ] **Step 1: `main()`** — `-e/--entorno` (`nargs="+"`, `choices` = `ENV_TAGS`, requerido), `--monitor-version` (requerido, `\d+\.\d+\.\d+\.\d+`), `--no-build`. Si no es `--no-build`: `docker image inspect <REPO>:<ver>` debe existir, si no `ImageError("no existe la imagen base ...")`. Por entorno: `[1/3] check_dist + stage`, `[2/3] verify`, `[3/3] docker build --build-arg MONITOR_VERSION=<ver> --build-arg ENTORNO=<intg|prod> -t <REPO>:<ver>-<tag> <staging>`. Nunca `latest` ni push.
- [ ] **Step 2: `docker/Dockerfile`**

```dockerfile
# syntax=docker/dockerfile:1
ARG MONITOR_VERSION
FROM registry.xonefactory.ai/mred/xone-monitor-core:${MONITOR_VERSION}
ARG MONITOR_VERSION
ARG ENTORNO
LABEL org.opencontainers.image.title="xone-monitor-core-mred" \
      org.opencontainers.image.version="${MONITOR_VERSION}-${ENTORNO}" \
      xone.mred.entorno="${ENTORNO}"
COPY Monitor/ /app/Monitor/
COPY appsettings.Docker.json /app/appsettings.Docker.json
```
  (La base corre como root, sin `USER`: no hace falta `--chown`. `nlog.config` lo trae la base.)
- [ ] **Step 3: Verificar sin build** — `python -I docker/build_image.py -e int prod --monitor-version 10.0.0.10 --no-build` → dos `verificado`, código 0.
- [ ] **Step 4: Build real** con la base que ya existe en local — `python -I docker/build_image.py -e int prod --monitor-version 10.0.0.10` → `OK: ...:10.0.0.10-intg` y `OK: ...:10.0.0.10-prod`. Comprobar: `docker run --rm --entrypoint sh <tag> -c "ls /app/Monitor /app/Monitor/config && grep -c /var/www/vhosts -r /app/Monitor || true"` → listados y ningún recuento > 0.
- [ ] **Step 5: `docker/README.md`** — mismo esquema que `Mred_ITF/docker/README.md`: qué va dentro / fuera, tabla de tags, cómo construir, cuándo para, y la tabla de runtime:

| Fuera de la imagen (por despliegue) | Destino en el contenedor |
|---|---|
| Secreto `Configuration__ConnectionStrings__0__ConnectionString` | `/run/secrets/...` (`SECRETS_MOUNT_PATH=/run/secrets`) |
| Secreto `Configuration__Smtp__SmtpPassword` | ídem |
| Secreto `Configuration__GlobalParameters__IFSPASS` | ídem |
| Secreto `Configuration__GlobalParameters__MREDMONITORAUTH` (**nuevo**) | ídem |
| Secreto `Configuration__ErrorLog__ConnectionString` | ídem |
| Credencial Firebase `iberdrola-grupoproyectos2-firebase-adminsdk-*.json` | fichero en `/app/Monitor/` |
| `formularios/` (solo int) | `/app/Monitor/formularios` |
| xonerepository | `/var/xonerepository` |
| Logs propios / de otros servicios | `/app/logs`, `/var/core/<svc>/logs` (`:ro`) |

  Y la sección «Pendiente»: `comands/` (manage_transform.sh no puede editar los interclients horneados en la imagen de ITF) y el monitor de xonebd.
- [ ] **Step 6: Commit (solo con OK)** — `git add docker/build_image.py docker/Dockerfile docker/README.md`.

---

### Task 5: Agente `mred-monitor-image-builder` y prueba en mred-compose (intg)

**Files:**
- Create: `Mred_Monitor/.claude/agents/mred-monitor-image-builder.md` (adaptación de `Mred_ITF/.claude/agents/mred-image-builder.md`)

**Interfaces:**
- Consumes: CLI de Task 4.

Contenido del agente (mismo formato y apartados que el de ITF: Sitios, Pasos, Prohibido, Informe final):
- Entrada: **versión de XoneMonitorCore** (`M.A.B.C`, si falta se pregunta) y entorno (`int`, `prod` o ambos).
- Repo base: `C:\Users\afgor\OneDrive - XOne\Compartir\Visual Studio Projects\XoneMonitorCore` (rama `Actualizacion.Net10`). Commit: `git log --format=%h -1 --grep="^<ver> "`; si no hay, parar y preguntar. Worktree `C:/tmp/monitor-img-<ver>`; `docker build -t registry.xonefactory.ai/mred/xone-monitor-core:<ver> C:/tmp/monitor-img-<ver>` (el Dockerfile está en la raíz del repo); `worktree remove`. Si la imagen ya existe en local, no se reconstruye.
- `python -I build.py -e <env>`; luego `python -I docker/build_image.py -e <env> --monitor-version <ver>`. Si para por un huérfano, un `##GP_*##` sin valor o una ruta sin reescribir: informar y preguntar, no inventar.
- Prueba (solo intg) en `C:\paco\mred-compose`, servicio `xonemonitorcore` (puerto 18070):
  - Backup `docker-compose.yml.bak-<yyyymmdd>` si no existe la de hoy.
  - `image:` → `<ver>-intg`. **Quitar** los montajes `./config/monitor/appsettings.Docker.json:/app/appsettings.Docker.json` y `./volumes/monitor_config:/app/Monitor/config` (taparían lo horneado). Mantener logs, `xonerepository`, nlog.
  - Añadir el montaje del fichero Firebase en `/app/Monitor/<nombre>.json` y, si existe, de `formularios` en `/app/Monitor/formularios`. Añadir el secreto `monitor_mredmonitorauth` → `target: Configuration__GlobalParameters__MREDMONITORAUTH`; **el valor lo pone el usuario** (el agente no lee ni crea ficheros en `secrets/`).
  - `docker compose config -q`, `docker compose up -d xonemonitorcore`.
  - Comprobar: `/healthz` = 200; en el log del día desde el arranque, 0 `##GP_` sin resolver, 0 rutas `/var/www/vhosts`, y que se cargan los 3 `monitor_*.json`; `docker exec mred-xonemonitorcore sh -c "ls /app/Monitor/config"`.
- Prohibido: push, `latest`, commits, leer `.env`/`secrets/` de mred-compose, copiar de mred-compose a Mred_Monitor, tocar `config/`/`env/`.
- Informe: tabla por imagen (tag, ID corto, nº de rutas reescritas, healthz, errores), y pendientes (push, `latest`, prod sin probar, `comands/`).

- [ ] **Step 1:** Escribir el fichero del agente.
- [ ] **Step 2:** Lanzar el agente con `10.0.0.10` e `int` y revisar su informe.
- [ ] **Step 3: Commit (solo con OK)** — `git add .claude/agents/mred-monitor-image-builder.md`.
