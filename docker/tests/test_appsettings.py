"""Comprueba los appsettings.Docker.json horneados en cada imagen (docker/config/<env>/)."""
import json
import unittest
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "config"
ENVS = ("int", "prod")
OTHER_ENV_MARKERS = {"int": ("AAUMWQVC", "xoneidecore.com"), "prod": ("1KEGG99N", "xoneideintcore")}


def load(env):
    return json.loads((CONFIG / env / "appsettings.Docker.json").read_text(encoding="utf-8"))


def all_strings(node):
    if isinstance(node, dict):
        for v in node.values():
            yield from all_strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from all_strings(v)
    elif isinstance(node, str):
        yield node


class AppsettingsTest(unittest.TestCase):
    def test_parses(self):
        for env in ENVS:
            with self.subTest(env=env):
                self.assertIn("Configuration", load(env))

    def test_secrets_empty(self):
        for env in ENVS:
            with self.subTest(env=env):
                c = load(env)["Configuration"]
                self.assertEqual(c["GlobalParameters"]["IFSPASS"], "")
                self.assertEqual(c["GlobalParameters"]["MREDMONITORAUTH"], "")
                self.assertEqual(c["Smtp"]["SmtpPassword"], "")
                self.assertEqual(c["ErrorLog"]["ConnectionString"], "")
                self.assertEqual(c["ConnectionStrings"][0]["ConnectionString"], "")

    def test_container_paths(self):
        for env in ENVS:
            with self.subTest(env=env):
                for s in all_strings(load(env)):
                    self.assertNotIn("/var/www/vhosts", s)

    def test_env_markers(self):
        for env in ENVS:
            with self.subTest(env=env):
                text = (CONFIG / env / "appsettings.Docker.json").read_text(encoding="utf-8")
                for marker in OTHER_ENV_MARKERS[env]:
                    self.assertNotIn(marker, text)

    def test_forms_only_int(self):
        gp_int = load("int")["Configuration"]["GlobalParameters"]
        gp_prod = load("prod")["Configuration"]["GlobalParameters"]
        self.assertEqual(gp_int["FORMS"], "/app/Monitor/formularios")
        self.assertEqual(gp_int["OUT"], "/var/xonerepository/ReplicaFiles/1KEGG99N")
        self.assertNotIn("FORMS", gp_prod)
        self.assertNotIn("OUT", gp_prod)


if __name__ == "__main__":
    unittest.main()
