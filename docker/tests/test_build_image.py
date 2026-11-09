"""Tests de docker/build_image.py sobre un Mred_Monitor falso en un directorio temporal."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DOCKER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DOCKER.parent))
sys.dont_write_bytecode = True  # sin __pycache__ en el repo (no esta en .gitignore)
sys.path.insert(0, str(DOCKER))

import build  # noqa: E402
import build_image  # noqa: E402

VHOSTS = {"int": "xoneideintcore.com", "prod": "xoneidecore.com"}
CODES = {"int": "1KEGG99N", "prod": "AAUMWQVC"}
HEALTHZ = {"int": "localhost", "prod": "192.168.1.14"}


def healthcheck(url):
    return {"name": "I_REVISAR_ESTADO_SERVIDOR", "enable": True, "type": "healthCheck",
            "endpoints": {"endpoints": [{"name": "MRED-APi", "url": url}]}}


def monitor_json(checkings):
    return json.dumps({"checkings": checkings}, indent=2)


class Fixture:
    """ROOT falso con .env, fuentes, resources/, dist/<env>/ y docker/ (config + Dockerfile)."""

    def __init__(self, tmp: Path, env: str = "int"):
        self.env = env
        self.root = tmp / "repo"
        self.dist = self.root / "dist"
        self.docker = self.root / "docker"
        self.staging_root = tmp / "staging"
        self.root.mkdir()
        for e, vhost in VHOSTS.items():
            (self.root / f".env.{e}").write_text(f"VHOST={vhost}\nHEALTHZ_HOST={HEALTHZ[e]}\n",
                                                 encoding="utf-8")
        self.gp = {"MonitorPath": "/app/Monitor/", "URLMREDAPI": "x:1"}
        self.monitor = monitor_json([healthcheck(f"http://{HEALTHZ[env]}:6060/healthz")])
        mon = f"/var/www/vhosts/{VHOSTS[env]}/core/xonemonitorcore/Monitor/"
        self.template = f"<t><img src='{mon}logo.png'/></t>"
        self.png = bytes(range(256))
        (self.docker / "config" / env).mkdir(parents=True)
        (self.docker / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")

    def write(self):
        """Escribe fuentes, resources, dist y appsettings con el estado actual del fixture."""
        (self.root / "monitor_otros.json").write_text(self.monitor, encoding="utf-8")
        (self.root / "TemplateA.xml").write_text(self.template, encoding="utf-8")
        (self.root / "resources").mkdir(exist_ok=True)
        (self.root / "resources" / "logo.png").write_bytes(self.png)
        d = self.dist / self.env
        (d / "config").mkdir(parents=True, exist_ok=True)
        (d / "config" / "monitor_otros.json").write_text(self.monitor, encoding="utf-8")
        (d / "TemplateA.xml").write_text(self.template, encoding="utf-8")
        (d / "logo.png").write_bytes(self.png)
        settings = {"Configuration": {"GlobalParameters": self.gp}}
        (self.docker / "config" / self.env / "appsettings.Docker.json").write_text(
            json.dumps(settings), encoding="utf-8")

    def patches(self):
        return [
            mock.patch.object(build, "ROOT", self.root),
            mock.patch.object(build, "DIST", self.dist),
            mock.patch.object(build, "RESOURCES", self.root / "resources"),
            mock.patch.object(build_image, "DOCKER_DIR", self.docker),
            mock.patch.object(build_image, "STAGING_ROOT", self.staging_root),
        ]


class BuildImageTestCase(unittest.TestCase):
    env = "int"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.fx = Fixture(Path(self._tmp.name), self.env)
        for p in self.fx.patches():
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)

    def run_pipeline(self):
        self.fx.write()
        build_image.check_dist(self.env)
        staging = build_image.stage(self.env)
        build_image.verify(staging, self.env)
        return staging


class RewriteTest(unittest.TestCase):
    def test_rewrite_paths(self):
        mon = "'/var/www/vhosts/xoneidecore.com/core/xonemonitorcore/Monitor/logo.png'"
        repo = "/var/www/vhosts/xoneidecore.com/xonerepository/ReplicaFiles/AAUMWQVC/x"
        self.assertEqual(build_image.rewrite_paths(mon, "xoneidecore.com"), "'/app/Monitor/logo.png'")
        self.assertEqual(build_image.rewrite_paths(repo, "xoneidecore.com"),
                         "/var/xonerepository/ReplicaFiles/AAUMWQVC/x")

    def test_rewrite_keeps_crlf(self):
        text = "a /var/www/vhosts/h/xonerepository/b\r\nc\r\n"
        self.assertEqual(build_image.rewrite_paths(text, "h").count("\r"), 2)


class PipelineTest(BuildImageTestCase):
    def test_happy_path(self):
        staging = self.run_pipeline()
        tpl = (staging / "Monitor" / "TemplateA.xml").read_text(encoding="utf-8")
        self.assertIn("/app/Monitor/logo.png", tpl)
        self.assertTrue((staging / "Monitor" / "config" / "monitor_otros.json").is_file())
        self.assertTrue((staging / "appsettings.Docker.json").is_file())
        self.assertTrue((staging / "Dockerfile").is_file())

    def test_orphan_in_dist_fails(self):
        self.fx.write()
        (self.fx.dist / self.env / "Viejo.xml").write_text("<a/>", encoding="utf-8")
        with self.assertRaisesRegex(build_image.ImageError, "Viejo.xml"):
            build_image.check_dist(self.env)

    def test_missing_in_dist_fails(self):
        self.fx.write()
        (self.fx.dist / self.env / "TemplateA.xml").unlink()
        with self.assertRaisesRegex(build_image.ImageError, "build.py -e"):
            build_image.check_dist(self.env)

    def test_unknown_vhost_left_fails(self):
        self.fx.template = "<t>/var/www/vhosts/xoneidebd.com/core/x</t>"
        with self.assertRaisesRegex(build_image.ImageError, "/var/www/vhosts"):
            self.run_pipeline()

    def test_firebase_rejected(self):
        self.fx.write()
        for base in (self.fx.root / "resources", self.fx.dist / self.env):
            (base / "x-firebase-adminsdk-y.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(build_image.ImageError, "adminsdk"):
            build_image.verify(build_image.stage(self.env), self.env)

    def test_gp_missing_fails(self):
        self.fx.monitor = monitor_json([{"name": "C1", "enable": True, "v": "##GP_NOEXISTE##"}])
        with self.assertRaisesRegex(build_image.ImageError, "NOEXISTE"):
            self.run_pipeline()

    def test_gp_coverage_ignores_disabled_checking(self):
        self.fx.monitor = monitor_json([{"name": "I_FILL_EXCEL", "enable": False,
                                         "template": "##GP_FORMS##/x.xlsx"}])
        self.run_pipeline()

    def test_gp_case_insensitive(self):
        self.fx.template = "<t>##GP_MONITORPATH##logo.png</t>"
        self.run_pipeline()

    def test_unresolved_placeholder_fails(self):
        self.fx.template = "<t>{{NO_RESUELTO}}</t>"
        with self.assertRaisesRegex(build_image.ImageError, "NO_RESUELTO"):
            self.run_pipeline()

    def test_password_value_fails(self):
        self.fx.template = "<t a='Server=x;Password=secreto;'/>"
        with self.assertRaisesRegex(build_image.ImageError, "password"):
            self.run_pipeline()

    def test_binary_copied_untouched(self):
        staging = self.run_pipeline()
        self.assertEqual((staging / "Monitor" / "logo.png").read_bytes(), self.fx.png)

    def test_healthz_host_rewritten_to_urlmredapi(self):
        staging = self.run_pipeline()
        text = (staging / "Monitor" / "config" / "monitor_otros.json").read_text(encoding="utf-8")
        self.assertIn("http://x:1/healthz", text)
        self.assertNotIn("localhost", text)

    def test_localhost_url_fails(self):
        self.fx.template = "<t>http://localhost:9999/api</t>"
        with self.assertRaisesRegex(build_image.ImageError, "localhost"):
            self.run_pipeline()

    def test_gp_in_healthcheck_endpoint_fails(self):
        self.fx.monitor = monitor_json([healthcheck("http://##GP_URLMREDAPI##/healthz")])
        with self.assertRaisesRegex(build_image.ImageError, "healthCheck"):
            self.run_pipeline()

    def test_stale_dist_fails(self):
        self.fx.write()
        (self.fx.root / "TemplateA.xml").write_text("<t>nuevo</t>", encoding="utf-8")
        with self.assertRaisesRegex(build_image.ImageError, "desactualizado.*TemplateA.xml"):
            build_image.check_dist(self.env)

    def test_stale_resource_fails(self):
        self.fx.write()
        (self.fx.root / "resources" / "logo.png").write_bytes(b"otro")
        with self.assertRaisesRegex(build_image.ImageError, "desactualizado.*logo.png"):
            build_image.check_dist(self.env)

    def send_command_checking(self, name):
        script = f"/var/www/vhosts/{VHOSTS[self.env]}/core/xonemonitorcore/Monitor/comands/x.sh"
        return {"name": name, "enable": True, "type": "groupby",
                "actions": {"actions": [{"name": "send-command", "value": f"{script} -a ##ROW_X##"},
                                        {"name": "executequery", "value": "UPDATE t SET PROCESADO = 1"}]}}

    def test_send_command_missing_script_fails(self):
        self.fx.monitor = monitor_json([self.send_command_checking("OTRO")])
        with self.assertRaisesRegex(build_image.ImageError, "send-command.*comands/x.sh"):
            self.run_pipeline()

    def test_docker_disabled_checking_is_disabled(self):
        self.fx.monitor = monitor_json([self.send_command_checking("MANAGE-TRANSFORM-MADRUGADA")])
        staging = self.run_pipeline()
        data = json.loads((staging / "Monitor" / "config" / "monitor_otros.json").read_text(encoding="utf-8"))
        self.assertIs(data["checkings"][0]["enable"], False)

    def test_xml_invalid_in_dist_tolerated(self):
        self.fx.template = "<t><sin-cerrar></t>"
        self.run_pipeline()


class ProdPipelineTest(BuildImageTestCase):
    env = "prod"

    def test_prod_contains_int_marker_fails(self):
        self.fx.template = "<t>1KEGG99N</t>"
        with self.assertRaisesRegex(build_image.ImageError, "1KEGG99N"):
            self.run_pipeline()


class MainTest(BuildImageTestCase):
    def test_bad_version_returns_2(self):
        self.assertEqual(build_image.main(["-e", "int", "--monitor-version", "10.1"]), 2)

    def test_no_build_returns_0(self):
        self.fx.write()
        with mock.patch.object(build_image.subprocess, "run") as run:
            self.assertEqual(build_image.main(["-e", "int", "--monitor-version", "10.1.0.0", "--no-build"]), 0)
        run.assert_not_called()

    def test_missing_base_image_returns_1(self):
        self.fx.write()
        with mock.patch.object(build_image.subprocess, "run") as run:
            run.return_value.returncode = 1
            self.assertEqual(build_image.main(["-e", "int", "--monitor-version", "10.1.0.0"]), 1)
        self.assertEqual(run.call_args_list[0].args[0][:3], ["docker", "image", "inspect"])

    def test_build_tags_without_latest(self):
        self.fx.write()
        with mock.patch.object(build_image.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(build_image.main(["-e", "int", "--monitor-version", "10.1.0.0"]), 0)
        cmd = run.call_args_list[-1].args[0]
        self.assertEqual(cmd[:2], ["docker", "build"])
        self.assertIn(f"{build_image.REPO}:10.1.0.0-intg", cmd)
        self.assertNotIn("latest", " ".join(cmd))
        self.assertNotIn("push", " ".join(cmd))


if __name__ == "__main__":
    unittest.main()
