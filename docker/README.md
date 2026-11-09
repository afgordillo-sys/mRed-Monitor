# Imágenes Docker MRED de XoneMonitorCore (una por entorno)

Cada imagen MRED es la imagen genérica de XoneMonitorCore con la configuración del monitor
MRED de un entorno **ya dentro**. Solo llegan aparte los secretos y los datos.

| Entorno (`dist/<entorno>/`) | Tag (`registry.xonefactory.ai/mred/xone-monitor-core:`) | appsettings horneado |
|---|---|---|
| `int` | `<ver>-intg` | `docker/config/int/appsettings.Docker.json` |
| `prod` | `<ver>-prod` | `docker/config/prod/appsettings.Docker.json` |

`<ver>` es la versión de XoneMonitorCore (`M.A.B.C`). `build_image.py` nunca etiqueta `latest` ni
hace push: eso se decide aparte y con OK expreso.

**`latest`** apunta a `<ver>-intg`, como en ITF (`<ver>-itfcore-intg`). Antes apuntaba a la imagen
genérica. Solo se mueve con OK expreso, al sacar una versión. Ahora: `10.1.0.0-intg`, solo en local.

## Qué va dentro y qué fuera

| Dentro de la imagen | Ruta |
|---|---|
| `dist/<entorno>/` (plantillas, png, html) con las rutas de servidor cambiadas a las del contenedor | `/app/Monitor/` |
| `dist/<entorno>/config/monitor_*.json` | `/app/Monitor/config/` (`PathMonitorFile: Monitor/config/`) |
| `docker/config/<entorno>/appsettings.Docker.json` (sin secretos) | `/app/appsettings.Docker.json` |

Las rutas se reescriben en el staging, nunca en `dist/`:

| En `dist/` (servidor) | En la imagen |
|---|---|
| `/var/www/vhosts/<vhost>/core/xonemonitorcore/Monitor/` | `/app/Monitor/` |
| `/var/www/vhosts/<vhost>/xonerepository/` | `/var/xonerepository/` |

| Fuera de la imagen (por despliegue) | Destino en el contenedor |
|---|---|
| Secreto `Configuration__ConnectionStrings__0__ConnectionString` | `/run/secrets/...` (`SECRETS_MOUNT_PATH=/run/secrets`, AddKeyPerFile) |
| Secreto `Configuration__Smtp__SmtpPassword` | ídem |
| Secreto `Configuration__GlobalParameters__IFSPASS` | ídem |
| Secreto `Configuration__GlobalParameters__MREDMONITORAUTH` (**nuevo**, lo usa la llamada a `/api/Profile/UpdateSession`) | ídem |
| Secreto `Configuration__ErrorLog__ConnectionString` (vacío = sin log de errores en BD) | ídem |
| Credencial Firebase `iberdrola-grupoproyectos2-firebase-adminsdk-*.json` | fichero suelto en `/app/Monitor/` |
| `formularios/` (solo int; `GlobalParameters.FORMS`) | `/app/Monitor/formularios` |
| xonerepository (`ReplicaFiles`, `Updates`, `Provisioning`; también `OUT` en int) | `/var/xonerepository` |
| Logs propios / de los demás servicios | `/app/logs`, `/var/core/<servicio>/logs` (`:ro`) |

**Healthz.** `build.py` compone `http://{{HEALTHZ_HOST}}:6060/healthz` (servidor). En la imagen
ese `http://<HEALTHZ_HOST>:6060/` se cambia por `http://<URLMREDAPI>/` del appsettings del
entorno (int: `xonemredapi:8080`; prod: `192.168.1.14:6060`). Se hace al preparar la imagen y
no con `##GP_URLMREDAPI##` porque XoneMonitorCore no sustituye `##GP_` en las `url` de los
checkings `healthCheck` (`HealthCheckScheduledTask` hace `GetAsync(endpoint.url)` tal cual).
Por lo mismo, en la imagen el healthz no cambia si se sobrescribe `URLMREDAPI` por variable de
entorno: habría que reconstruirla.

Cualquier valor del appsettings horneado se puede sobrescribir por variable de entorno
(`Configuration__GlobalParameters__URLMREDAPI=...`), por ejemplo `URLMREDAPI` en AKS.

## Construir

```bash
python -I build.py -e int prod                                          # 1. dist/<entorno>
python -I docker/build_image.py -e int prod --monitor-version 10.1.0.0  # 2. las dos imágenes
python -I docker/build_image.py -e int --monitor-version 10.1.0.0 --no-build   # solo verificar
python -I -m unittest discover -s docker/tests -v                       # tests de la herramienta
```

La imagen genérica `registry.xonefactory.ai/mred/xone-monitor-core:<ver>` tiene que existir en
el Docker local. Se construye desde el repo XoneMonitorCore, sobre un worktree limpio del commit
de entrega `<ver> …`:

```bash
git -C <repo XoneMonitorCore> log --format=%h -1 --grep="^<ver> "
git -C <repo XoneMonitorCore> worktree add --detach C:/tmp/monitor-img-<ver> <commit>
docker build -t registry.xonefactory.ai/mred/xone-monitor-core:<ver> C:/tmp/monitor-img-<ver>
git -C <repo XoneMonitorCore> worktree remove C:/tmp/monitor-img-<ver>
```

`build_image.py` trabaja en `C:/tmp/mred-monitor-image/<intg|prod>/`, fuera de OneDrive, y
para **sin construir nada** si:
- `dist/<entorno>/` no coincide con las fuentes: falta algo o está desactualizado (ejecuta
  `build.py`), o hay huérfanos del build incremental (bórralos o usa `build.py --clean -e <entorno>`);
- un `send-command` de un checking activo apunta a un script de `/app/Monitor/` que no está en
  la imagen (`SendCommand` no mira el código de salida: las acciones siguientes se ejecutarían
  igual);
- queda alguna ruta `/var/www/vhosts` (otro vhost, o una ruta nueva sin regla);
- queda un `{{CLAVE}}` sin resolver en `.xml`/`.json`, o un JSON no parsea, o un XML que era
  válido en `dist/` deja de serlo;
- queda una URL a `localhost`/`127.0.0.1` (en el contenedor es el propio monitor), o un
  `##GP_` en la `url` de un checking `healthCheck` (el monitor no lo resuelve);
- aparece un dato del otro entorno (`xoneideintcore`/`1KEGG99N` en prod,
  `xoneidecore.com`/`AAUMWQVC` en int);
- aparece la credencial Firebase (`*adminsdk*`, `"private_key"`) o un `password=`/`pwd=` con valor;
- un `##GP_X##` de un checking/maintenance **activo** (o de una plantilla) no tiene clave en
  `GlobalParameters` del appsettings de ese entorno. Los checkings con `"enable": false` no
  cuentan (p.ej. `I_FILL_EXCEL` en prod usa `##GP_FORMS##`, que prod no tiene).

El agente `mred-monitor-image-builder` (`.claude/agents/`) hace todo el proceso: imagen
genérica, dist, imágenes y prueba en mred-compose.

## Probar (intg) en el stack local

`C:\paco\mred-compose`, servicio `xonemonitorcore` (puerto 18070):
1. `image:` → `registry.xonefactory.ai/mred/xone-monitor-core:<ver>-intg`.
2. Quitar los montajes que taparían lo horneado: `./config/monitor/appsettings.Docker.json:/app/appsettings.Docker.json`
   y `./volumes/monitor_config:/app/Monitor/config`.
3. Montar el secreto `MREDMONITORAUTH` si existe. En local **no** se monta la credencial
   Firebase: la BD local es copia de int y los checkings `send-push` (`I_FORZAR_*`) mandarían
   notificaciones reales a dispositivos. Sin ella, esos checkings fallan, que es lo esperado.
   `formularios` tampoco hay en local.
4. `docker compose up -d xonemonitorcore` y comprobar `/healthz` = 200 y que el log no tiene
   `##GP_` sin resolver ni rutas `/var/www/vhosts`.

## Si cambia algo

- **Ruta nueva de servidor:** si cuelga de `Monitor/` o de `xonerepository/` ya se reescribe.
  Otra raíz → añadir la regla en `rewrite_paths()` y su test.
- **`##GP_` nuevo:** añadir la clave a los dos `appsettings.Docker.json` (o solo al del entorno
  donde el checking esté activo).
- **Valor nuevo por entorno en el appsettings:** editar `docker/config/<entorno>/` y pasar
  `docker/tests/test_appsettings.py`.

## Pendiente

- **Secreto `MREDMONITORAUTH`** (`Configuration__GlobalParameters__MREDMONITORAUTH`): falta
  crearlo en `mred-compose/secrets/monitor/` y añadirlo al servicio `xonemonitorcore` (y su
  equivalente en AKS). Sin él, la llamada a `/api/Profile/UpdateSession` recibe 401.

- **`comands/`** (`manage_transform.sh` + plantillas de bajada de ITF): no va en la imagen. El
  script edita los `*_madrugada.xml` de ITF, que ahora van horneados en la imagen de ITF: en
  contenedores no puede funcionar sin rediseño. Por eso `build_image.py` **apaga**
  `MANAGE-TRANSFORM-MADRUGADA` en la imagen (`DOCKER_DISABLED`): si corriera, el `send-command`
  fallaría sin que el monitor lo note y el `executequery` siguiente marcaría como procesadas
  (`PROCESADO = 1`) las filas de `itf_carga_transform_madrugada` sin aplicarlas. En el
  despliegue de servidor sigue activo.
- **Monitor de prod en xonebd** (`/var/www/vhosts/xoneidebd.com/core/xonemonitorcore`): no sale
  de este `dist/`; fuera de esta herramienta.
