#!/usr/bin/env python3
"""Construye las imagenes Docker MRED de XoneMonitorCore: una por entorno.

    python -I build.py -e int prod                                         # 1. dist/<entorno>
    python -I docker/build_image.py -e int prod --monitor-version 10.1.0.0  # 2. imagenes
    python -I docker/build_image.py -e int --monitor-version 10.1.0.0 --no-build

1. Comprueba que dist/<entorno>/ tiene exactamente lo que build.py genera hoy (ni huerfanos
   del build incremental ni ficheros que falten).
2. Lo copia a un staging fuera de OneDrive (<staging>/Monitor/) y cambia las rutas de servidor
   /var/www/vhosts/<vhost>/core/xonemonitorcore/Monitor/ -> /app/Monitor/ y
   /var/www/vhosts/<vhost>/xonerepository/ -> /var/xonerepository/. Los binarios van tal cual.
   Anade docker/config/<entorno>/appsettings.Docker.json y docker/Dockerfile.
3. Verifica el staging (ver verify()). Cualquier problema para el proceso: no se construye nada.
4. docker build -> registry.xonefactory.ai/mred/xone-monitor-core:<ver>-<intg|prod> sobre la
   imagen generica :<ver>, que tiene que existir en el Docker local (se construye desde el repo
   XoneMonitorCore).

Nunca etiqueta latest ni hace push. Los secretos (connstrings, SMTP, IFSPASS, MREDMONITORAUTH,
credencial Firebase) llegan en runtime: ver docker/README.md.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True  # sin __pycache__ junto a build.py (la raiz no lo ignora)
import build  # noqa: E402  (build.py del repo, usado como modulo)

DOCKER_DIR = ROOT / "docker"
STAGING_ROOT = Path("C:/tmp/mred-monitor-image") if sys.platform == "win32" else Path("/tmp/mred-monitor-image")
REPO = "registry.xonefactory.ai/mred/xone-monitor-core"
ENV_TAGS = {"int": "intg", "prod": "prod"}

TEXT_SUFFIXES = {".xml", ".json", ".html"}
# Marcas del OTRO entorno que no pueden aparecer en la imagen de este.
FOREIGN_MARKERS = {"int": re.compile(r"xoneidecore\.com|AAUMWQVC"),
                   "prod": re.compile(r"xoneideintcore|1KEGG99N")}
SERVER_PATH = re.compile(r"/var/www/vhosts")
GP_TOKEN = re.compile(r"##GP_([A-Z0-9_]+)##")
PASSWORD_VALUE = re.compile(r"(?i)\b(?:password|pwd)\s*=\s*(?!<[^>]*>|\$\{|[;\"'\r\n]|$)")
TOGGLED_ARRAYS = ("checkings", "maintenances")
# Dentro del contenedor localhost es el propio monitor: ninguna URL puede apuntar ahi.
LOCAL_URL = re.compile(r"https?://(?:localhost|127\.0\.0\.1)(?![\w.-])")
# Puerto con el que build.py compone la URL del healthz (http://{{HEALTHZ_HOST}}:6060/healthz).
HEALTHZ_PORT = 6060
# Checkings que se apagan en la imagen (siguen activos en el despliegue de servidor).
DOCKER_DISABLED = {
    # send-command no mira el codigo de salida: sin el script, el executequery siguiente marca
    # PROCESADO = 1 en itf_carga_transform_madrugada sin aplicar nada (comands/ no va en la imagen).
    "MANAGE-TRANSFORM-MADRUGADA": "comands/manage_transform.sh no va en la imagen",
}


class ImageError(Exception):
    pass


def expected_files(env: str) -> set[Path]:
    """Rutas (relativas a dist/<env>/) que build.py genera con las fuentes y resources/ actuales."""
    base = build.DIST / env
    files = {build.destination_for(src, env).relative_to(base) for src in build.discover_sources()}
    files |= {rel for _, rel in build.discover_resources()}
    return files


def check_dist(env: str) -> None:
    base = build.DIST / env
    actual = {p.relative_to(base) for p in base.rglob("*") if p.is_file()} if base.is_dir() else set()
    expected = expected_files(env)
    problems = [f"falta {rel.as_posix()}" for rel in sorted(expected - actual)]
    if problems:
        problems.append(f"ejecuta antes 'python -I build.py -e {env}'")
    problems += [f"huerfano (sin fuente): {rel.as_posix()}" for rel in sorted(actual - expected)]
    if not problems:
        problems = [f"desactualizado: {rel}" for rel in stale_files(env)]
        if problems:
            problems.append(f"ejecuta antes 'python -I build.py -e {env}'")
    if problems:
        raise ImageError(f"dist/{env} no coincide con las fuentes:\n  " + "\n  ".join(problems))


def stale_files(env: str) -> list[str]:
    """Ficheros de dist/<env>/ cuyo contenido no es el que build.py generaria hoy."""
    values, _ = build.load_environment(env)
    base = build.DIST / env
    stale = []
    for src in build.discover_sources():
        out = build.render(build.read_source(src), values, src.suffix.lower() == ".json").text
        dest = build.destination_for(src, env)
        if not build.is_unchanged(dest, out):
            stale.append(dest.relative_to(base).as_posix())
    for src, rel in build.discover_resources():
        if not build.is_unchanged(base / rel, src.read_bytes()):
            stale.append(rel.as_posix())
    return sorted(stale)


def disable_for_docker(text: str) -> tuple[str, list[str]]:
    """Pone enable=false a los checkings de DOCKER_DISABLED. Devuelve (texto, nombres apagados)."""
    if not any(name in text for name in DOCKER_DISABLED):
        return text, []
    data = json.loads(text)
    off = []
    for key in TOGGLED_ARRAYS:
        for c in data.get(key, []) if isinstance(data, dict) else []:
            if isinstance(c, dict) and c.get("name") in DOCKER_DISABLED and c.get("enable") is not False:
                c["enable"] = False
                off.append(c["name"])
    if not off:
        return text, []
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n", off


def rewrite_paths(text: str, vhost: str) -> str:
    vh = re.escape(vhost)
    text = re.sub(rf"/var/www/vhosts/{vh}/core/xonemonitorcore/Monitor/", "/app/Monitor/", text)
    return re.sub(rf"/var/www/vhosts/{vh}/xonerepository/", "/var/xonerepository/", text)


def global_parameter(settings: dict, name: str) -> str | None:
    gp = settings.get("Configuration", {}).get("GlobalParameters", {})
    return next((v for k, v in gp.items() if k.upper() == name.upper()), None)


def rewrite_healthz(text: str, healthz_host: str, urlmredapi: str) -> str:
    """http://<HEALTHZ_HOST>:6060/ (servidor) -> http://<URLMREDAPI>/ (contenedor).

    XoneMonitorCore no sustituye ##GP_## en las url de los checkings healthCheck, asi que el
    host se fija aqui, al preparar la imagen, con el URLMREDAPI del appsettings del entorno.
    """
    return text.replace(f"http://{healthz_host}:{HEALTHZ_PORT}/", f"http://{urlmredapi}/")


def stage(env: str) -> Path:
    values, _ = build.load_environment(env)
    vhost = values.get("VHOST")
    if not vhost:
        raise ImageError(f".env.{env} no define VHOST")
    appsettings = DOCKER_DIR / "config" / env / "appsettings.Docker.json"
    dockerfile = DOCKER_DIR / "Dockerfile"
    for needed in (appsettings, dockerfile):
        if not needed.is_file():
            raise ImageError(f"no existe {needed}")
    settings = json.loads(appsettings.read_text(encoding="utf-8-sig"))
    healthz_host = values.get("HEALTHZ_HOST")
    urlmredapi = global_parameter(settings, "URLMREDAPI")
    if healthz_host and not urlmredapi:
        raise ImageError(f"{appsettings}: falta GlobalParameters.URLMREDAPI (sustituye a HEALTHZ_HOST)")
    src = build.DIST / env
    staging = STAGING_ROOT / ENV_TAGS[env]
    if staging.exists():
        shutil.rmtree(staging)
    monitor = staging / "Monitor"
    rewritten = 0
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        out = monitor / f.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        if f.suffix.lower() in TEXT_SUFFIXES:
            raw = f.read_bytes().decode("utf-8")  # conserva BOM y finales de linea
            new = rewrite_paths(raw, vhost)
            if healthz_host:
                new = rewrite_healthz(new, healthz_host, urlmredapi)
            if f.suffix.lower() == ".json":
                new, off = disable_for_docker(new)
                for name in off:
                    print(f"  desactivado en la imagen: {name} ({DOCKER_DISABLED[name]})")
            rewritten += raw != new
            out.write_bytes(new.encode("utf-8"))
        else:
            shutil.copy2(f, out)
    shutil.copy2(appsettings, staging / "appsettings.Docker.json")
    shutil.copy2(dockerfile, staging / "Dockerfile")
    print(f"  {rewritten} fichero(s) con rutas de servidor reescritas")
    return staging


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _active_json(text: str) -> str:
    """El JSON sin los checkings/maintenances con enable=false (no corren: sus ##GP_ no cuentan)."""
    data = json.loads(text)
    if isinstance(data, dict):
        for key in TOGGLED_ARRAYS:
            if isinstance(data.get(key), list):
                data[key] = [c for c in data[key] if not (isinstance(c, dict) and c.get("enable") is False)]
    return json.dumps(data, ensure_ascii=False)


def _actions(c: dict) -> list:
    acts = c.get("actions")
    if isinstance(acts, dict):
        acts = acts.get("actions")
    return acts if isinstance(acts, list) else []


def _missing_commands(data, monitor: Path) -> list[str]:
    """send-command de un checking activo cuyo ejecutable en /app/Monitor/ no esta en la imagen.

    SendCommand no mira el codigo de salida: si el script falta, las acciones siguientes
    (p.ej. un executequery que marca filas como procesadas) se ejecutan igual.
    """
    found = []
    for key in TOGGLED_ARRAYS:
        for c in data.get(key, []) if isinstance(data, dict) else []:
            if not isinstance(c, dict) or c.get("enable") is False:
                continue
            for a in _actions(c):
                if not isinstance(a, dict) or a.get("name") != "send-command":
                    continue
                exe = str(a.get("value", "")).split(" ")[0]
                if exe.startswith("/app/Monitor/") and not (monitor / exe[len("/app/Monitor/"):]).is_file():
                    found.append(f"{c.get('name')}: send-command a {exe}, que no existe en la imagen")
    return found


def _healthcheck_gp(data) -> list[str]:
    """XoneMonitorCore hace GetAsync(endpoint.url) tal cual: un ##GP_## ahi no se resuelve."""
    found = []
    for c in data.get("checkings", []) if isinstance(data, dict) else []:
        if not isinstance(c, dict) or str(c.get("type", "")).lower() != "healthcheck":
            continue
        for ep in (c.get("endpoints") or {}).get("endpoints", []):
            if "##GP_" in str(ep.get("url", "")):
                found.append(f"{c.get('name')}: ##GP_ en la url de un healthCheck (el monitor no lo sustituye)")
    return found


def verify(staging: Path, env: str) -> None:
    problems: list[str] = []
    settings = json.loads((staging / "appsettings.Docker.json").read_text(encoding="utf-8-sig"))
    gp_keys = {k.upper() for k in settings.get("Configuration", {}).get("GlobalParameters", {})}
    monitor = staging / "Monitor"
    missing_gp: dict[str, str] = {}
    for f in sorted(p for p in monitor.rglob("*") if p.is_file()):
        rel = f.relative_to(monitor).as_posix()
        if "adminsdk" in f.name.lower():
            problems.append(f"{rel}: credencial Firebase (adminsdk): se monta en runtime, no se hornea")
        if f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = f.read_bytes().decode("utf-8-sig")
        for m in SERVER_PATH.finditer(text):
            problems.append(f"{rel}:{_line(text, m.start())}: ruta de servidor sin reescribir (/var/www/vhosts)")
        if f.suffix.lower() in (".xml", ".json"):
            for m in build.PLACEHOLDER.finditer(text):
                problems.append(f"{rel}:{_line(text, m.start())}: placeholder sin resolver {m.group(0)}")
        for m in LOCAL_URL.finditer(text):
            problems.append(f"{rel}:{_line(text, m.start())}: URL a localhost (en el contenedor es el propio monitor)")
        for m in FOREIGN_MARKERS[env].finditer(text):
            problems.append(f"{rel}:{_line(text, m.start())}: dato de otro entorno '{m.group(0)}'")
        if '"private_key"' in text:
            problems.append(f"{rel}: contiene \"private_key\"")
        for m in PASSWORD_VALUE.finditer(text):
            problems.append(f"{rel}:{_line(text, m.start())}: password=/pwd= con valor")
        scope = text
        if f.suffix.lower() == ".json":
            try:
                scope = _active_json(text)
                problems += [f"{rel}: {p}" for p in _healthcheck_gp(json.loads(text))]
                problems += [f"{rel}: {p}" for p in _missing_commands(json.loads(text), monitor)]
            except json.JSONDecodeError as e:
                problems.append(f"{rel}: JSON mal formado ({e})")
        elif f.suffix.lower() == ".xml" and not build.parses_as_xml(text):
            original = build.DIST / env / f.relative_to(monitor)
            if original.is_file() and build.parses_as_xml(original.read_bytes().decode("utf-8-sig")):
                problems.append(f"{rel}: XML mal formado tras la reescritura")
        for name in GP_TOKEN.findall(scope):
            if name.upper() not in gp_keys:
                missing_gp.setdefault(name, rel)
    for name, rel in sorted(missing_gp.items()):
        problems.append(f"{rel}: ##GP_{name}## sin valor en GlobalParameters de appsettings.Docker.json")
    if problems:
        raise ImageError("staging no limpio:\n  " + "\n  ".join(problems))
    print("  verificado: sin rutas de servidor, placeholders, secretos ni ##GP_ sin valor")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-e", "--entorno", nargs="+", required=True, choices=sorted(ENV_TAGS))
    ap.add_argument("--monitor-version", required=True, help="version de XoneMonitorCore, p.ej. 10.1.0.0")
    ap.add_argument("--no-build", action="store_true", help="solo comprobacion de dist + staging + verificacion")
    args = ap.parse_args(argv)

    if not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", args.monitor_version):
        print("error: --monitor-version debe ser M.A.B.C", file=sys.stderr)
        return 2
    base = f"{REPO}:{args.monitor_version}"
    built = []
    try:
        if not args.no_build and subprocess.run(["docker", "image", "inspect", base],
                                                capture_output=True).returncode != 0:
            raise ImageError(f"no existe la imagen base {base} en el Docker local")
        for env in args.entorno:
            tag = f"{base}-{ENV_TAGS[env]}"
            print(f"== {env} ({ENV_TAGS[env]})")
            print(f"[1/3] dist/{env} -> staging")
            check_dist(env)
            staging = stage(env)
            print(f"[2/3] verificacion ({staging})")
            verify(staging, env)
            if args.no_build:
                continue
            print(f"[3/3] docker build -> {tag}")
            r = subprocess.run(["docker", "build", "--build-arg", f"MONITOR_VERSION={args.monitor_version}",
                                "--build-arg", f"ENTORNO={ENV_TAGS[env]}", "-t", tag, str(staging)])
            if r.returncode != 0:
                raise ImageError(f"docker build fallo ({env})")
            built.append(tag)
    except (ImageError, build.BuildError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    for tag in built:
        print(f"OK: {tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
