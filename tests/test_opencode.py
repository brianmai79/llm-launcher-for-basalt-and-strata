import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import opencode

LIVE = {"slug": "m-9b", "name": "M 9B", "context": 131072, "modalities": ["text", "image", "video"], "efforts": ["none", "low", "high"], "effort": None}
RULE = {"action": "provider.use", "resource": "opencode", "effect": "deny"}
MINE = """// le mie impostazioni
{
  "shell": "powershell", // la mia
  /* lasciare
     com'è */
  "providers": {
    "altro": { "name": "Altro", "settings": { "apiKey": "sk-segretissima" } }, // tenere
  },
  "permission": { "bash": "ask" },
}
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "opencode"
        self.home.mkdir()
        self.file = self.home / "opencode.jsonc"
        self.asked = []

    def put(self, text, name="opencode.jsonc"):
        (self.home / name).write_bytes(text.encode("utf-8"))

    def sync(self, engine="strata", key="chiave-strata", local=True, seen=True, **live):
        return opencode.sync(engine, {**LIVE, **live}, self.home, key, "it", local, lambda *a: self.asked.append(a) or seen)

    def got(self, name="opencode.jsonc"):
        return opencode.parse((self.home / name).read_text(encoding="utf-8"))


class Parse(unittest.TestCase):
    def test_commenti_e_virgole(self):
        self.assertEqual(opencode.parse(MINE)["permission"], {"bash": "ask"})
        self.assertEqual(opencode.parse('{"a": "// no", "b": [1, 2.5, true, null,], "c": "\\u00e8\\"" }'), {"a": "// no", "b": [1, 2.5, True, None], "c": 'è"'})

    def test_file_rotti(self):
        for bad in ("", "[]", '{"a": 1', '{"a" 1}', '{"a": 1} x', "{'a': 1}", '{"a": 1,, }', '{"a": tru}', '{"a": "x\ny"}', "/* aperto", "[" * 5000):
            with self.subTest(bad=bad[:20]), self.assertRaises(ValueError):
                opencode.parse(bad)


class Restore(Base):
    def test_torna_com_era_carattere_per_carattere(self):
        for before in (MINE, '{\n  "model": "a/b",\n  "agents": {"title": {"model": "strata/vecchio"}},\n  "policies": [{"action": "x"}]\n}\n', "{}\n"):
            with self.subTest(before[:20]):
                (self.home / "opencode.jsonc.backup-engine-launcher").unlink(missing_ok=True)
                self.put(before)
                self.sync("basalt")
                self.sync("strata")
                self.assertTrue(opencode.restore(self.home, {"basalt", "strata"}))
                self.assertEqual(self.got(), opencode.parse(before))
                self.assertFalse((self.home / "strata.key").exists())
                self.assertFalse(opencode.restore(self.home, {"basalt", "strata"}))
        self.assertIn("// la mia", MINE)

    def test_resta_cio_che_hai_cambiato(self):
        self.put(MINE)
        self.sync()
        self.put(self.file.read_text(encoding="utf-8").replace('"strata/m-9b"', '"altro/mio"', 1).replace("powershell", "bash"))
        opencode.restore(self.home, {"strata"})
        d = self.got()
        self.assertEqual((d["model"], d["shell"], list(d["providers"])), ("altro/mio", "bash", ["altro"]))
        self.assertNotIn("policies", d)  # altrimenti i modelli cloud resterebbero vietati

    def test_un_motore_spento_non_tocca_l_altro(self):
        self.put(MINE)
        self.sync("basalt")
        self.sync("strata")
        opencode.restore(self.home, {"basalt"})
        d = self.got()
        self.assertEqual((d["model"], set(d["providers"]), d["policies"]), ("strata/m-9b", {"altro", "strata"}, [RULE]))

    def test_un_fornitore_tuo_con_lo_stesso_nome_torna(self):
        self.put('{"providers": {"strata": {"name": "Mio"}}}')
        self.sync()
        opencode.restore(self.home, {"strata"})
        self.assertEqual(self.got(), {"providers": {"strata": {"name": "Mio"}}})

    def test_scelto_un_altro_modello_a_motore_acceso_la_copia_resta_pulita(self):
        self.put(MINE)
        self.sync()
        self.put(self.file.read_text(encoding="utf-8").replace('"strata/m-9b"', '"altro/mio"', 1))
        self.sync("basalt")
        opencode.restore(self.home, {"basalt", "strata"})
        self.assertEqual(self.got(), {**opencode.parse(MINE), "model": "altro/mio"})

    def test_senza_file(self):
        self.assertFalse(opencode.restore(self.home, {"strata"}))
        self.sync()
        opencode.restore(self.home, {"strata"})
        self.assertEqual(set(self.got()), {"$schema"})


class Sync(Base):
    def test_crea_il_file(self):
        said = self.sync(effort="high")
        d = self.got()
        self.assertEqual(d["model"], "strata/m-9b")
        p = d["providers"]["strata"]
        self.assertEqual((p["name"], p["package"], p["settings"]), ("Strata (locale)", "@opencode/ai/providers/openai-compatible", {"baseURL": "http://127.0.0.1:47831/v1", "apiKey": "{file:strata.key}"}))
        self.assertEqual(p["models"], {"m-9b": {"name": "M 9B", "capabilities": {"tools": True, "input": ["text", "image"], "output": ["text"], "reasoning": {"supported": True, "effort": ["none", "low", "high"]}},
                                               "compatibility": {"reasoningField": "reasoning_content"}, "limit": {"context": 131072, "output": 32000}, "settings": {"reasoningEffort": "high"}}})
        self.assertEqual(d["policies"], [RULE])
        self.assertEqual((self.home / "strata.key").read_text(), "chiave-strata")
        self.assertNotIn("chiave-strata", self.file.read_text(encoding="utf-8"))
        self.assertEqual(self.asked, [("strata", "m-9b")])
        self.assertIn("sessione nuova", said[-1])

    def test_basalt_senza_chiave(self):
        self.sync("basalt", key="", context=32768, efforts=None, modalities=["text"])
        p = self.got()["providers"]["basalt"]
        self.assertEqual(p["settings"], {"baseURL": "http://127.0.0.1:8080/v1"})
        self.assertEqual(p["models"]["m-9b"]["limit"], {"context": 32768, "output": 8192})
        self.assertNotIn("reasoning", p["models"]["m-9b"]["capabilities"])
        self.assertFalse((self.home / "strata.key").exists())

    def test_il_resto_del_file_non_cambia(self):
        for text in (MINE, MINE.replace("\n", "\r\n"), '{"shell":"x"}', "{}", '{\n\t"a": 1 // fine\n}', '{\n  "a": 1, // fine\n  // coda\n}\n', "\ufeff" + MINE, '{\n  "a": 1 // nota\u00a0\n}\n'):
            with self.subTest(text=text[:12]):
                for f in self.home.iterdir():
                    f.unlink()
                self.put(text)
                self.sync()
                after = self.file.read_bytes().decode("utf-8")
                before, now = opencode.parse(text), opencode.parse(after)
                self.assertEqual(now["model"], "strata/m-9b")
                self.assertEqual({**now, "providers": {k: v for k, v in now["providers"].items() if k != "strata"}}, {**before, "providers": before.get("providers", {}), "model": "strata/m-9b", "policies": [RULE]})
                left = iter(after)  # ogni carattere di prima c'e' ancora, nello stesso ordine
                self.assertTrue(all(c in left for c in text.lstrip("\ufeff")), after)
                if "\r\n" in text:
                    self.assertNotRegex(after, r"[^\r]\n")
                self.assertEqual(self.sync(), ["OpenCode era già allineato."])
                self.assertEqual(self.file.read_bytes().decode("utf-8"), after)

    def test_cambiare_modello_e_motore(self):
        self.put(MINE)
        self.sync()
        self.sync(slug="altro-modello", context=65536)
        self.assertEqual(list(self.got()["providers"]["strata"]["models"]), ["altro-modello"])
        self.sync("basalt", key="")
        d = self.got()
        self.assertEqual((d["model"], list(d["providers"])), ("basalt/m-9b", ["altro", "strata", "basalt"]))
        self.assertIn("// tenere", self.file.read_text(encoding="utf-8"))
        self.assertEqual(d["policies"], [RULE])

    def test_cio_che_l_utente_aggiunge_al_nostro_fornitore_resta(self):
        self.put('{"providers": {"strata": {"name": "Mio", "headers": {"x": "1"}, "settings": {"timeout": 5, "apiKey": "vecchia"}}}}')
        self.sync(key="")
        p = self.got()["providers"]["strata"]
        self.assertEqual((p["name"], p["headers"], p["settings"]), ("Mio", {"x": "1"}, {"timeout": 5, "baseURL": "http://127.0.0.1:47831/v1"}))

    def test_quale_file(self):
        self.put('{"model": "x/y"}', "opencode.json")
        self.sync()
        self.assertEqual(self.got("opencode.json")["model"], "strata/m-9b")
        self.assertFalse(self.file.exists())
        self.put("{}")
        self.sync(slug="b")  # con tutti e due vince .jsonc
        self.assertEqual((self.got()["model"], self.got("opencode.json")["model"]), ("strata/b", "strata/m-9b"))

    def test_la_copia_e_del_file_di_prima(self):
        self.put(MINE)
        self.sync()
        self.sync(slug="b")
        self.assertEqual((self.home / "opencode.jsonc.backup-engine-launcher").read_text(encoding="utf-8"), MINE)

    def test_un_file_che_non_si_legge_non_si_tocca(self):
        for text in ('{"a": 1', "[]", '{"providers": []}', '{"providers": {"strata": 3}}', '{"policies": {}}'):
            with self.subTest(text=text):
                self.put(text)
                with self.assertRaisesRegex(ValueError, "non l[oi] tocco"):
                    self.sync()
                self.assertEqual(self.file.read_text(), text)
        self.file.write_bytes(b"\xff\xfe{}")
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.sync()
        self.assertFalse((self.home / "strata.key").exists())

    def test_dati_del_motore_non_validi(self):
        for bad in ({"slug": 'a", "x": "'}, {"slug": "a#b"}, {"context": 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.sync(**bad)
        with self.assertRaises(ValueError):
            self.sync(key="con spazi\n")
        self.assertFalse(self.file.exists())

    def test_se_opencode_non_vede_il_modello_lo_dice(self):
        with self.assertRaisesRegex(ValueError, "non vede il modello"):
            self.sync(seen=False)
        with self.assertRaisesRegex(ValueError, "non vede il modello"):
            self.sync(seen=False)  # anche se il file era gia' a posto

    def test_contesto_piccolo(self):
        self.assertIn("Attenzione", self.sync(context=16384)[-1])
        self.assertIn("Attenzione", self.sync(context=16384)[-1])
        self.assertNotIn("Attenzione", self.sync(context=32768)[-1])

    def test_titoli_delle_conversazioni(self):
        old = '{"provider": {"llama.cpp": {"options": {"baseURL": "http://127.0.0.1:8080/v1"}}, "nube": {"options": {"baseURL": "https://api.example.com/v1"}}}, "small_model": "%s"}'
        title = lambda: self.got().get("agents", {}).get("title", {}).get("model")
        self.put(old % "llama.cpp/q", "opencode.json")
        self.put("{}")
        said = self.sync()
        self.assertEqual(title(), "strata/m-9b")
        self.assertNotIn("Attenzione", said[-1])
        self.sync("basalt", key="")
        self.assertEqual(title(), "basalt/m-9b")
        self.put(old % "nube/q", "opencode.json")
        self.put("{}")
        said = self.sync()
        self.assertIsNone(title())
        self.assertIn("nube/q", said[-1])
        self.assertIn("Attenzione", said[-1])
        self.put("{}", "opencode.json")
        self.put("{}")
        self.sync()
        self.assertIsNone(title())  # senza una scelta OpenCode usa il modello principale


class Locali(Base):
    def test_spenta_non_scrive_la_regola(self):
        self.sync(local=False)
        self.assertNotIn("policies", self.got())

    def test_si_mette_e_si_toglie_senza_toccare_le_altre(self):
        other = {"action": "tool.use", "resource": "bash", "effect": "deny"}
        self.put('{\n  "policies": [\n    %s // mia\n  ]\n}\n' % json.dumps(other))
        self.sync()
        self.assertEqual(self.got()["policies"], [other, RULE])
        opencode.only_local(self.home, False)
        self.assertEqual(self.got()["policies"], [other])
        self.assertIn("// mia", self.file.read_text())
        opencode.only_local(self.home, True)
        self.assertEqual(self.got()["policies"], [other, RULE])

    def test_una_regola_dopo_che_riapre_il_cloud_non_vince(self):
        allow = {"action": "provider.use", "resource": "*", "effect": "allow"}
        self.put(json.dumps({"policies": [RULE, allow]}))
        self.sync()
        self.assertEqual(self.got()["policies"][-1], RULE)

    def test_la_casella_tiene_una_copia_e_scrive_solo_se_serve(self):
        text = '{"model": "strata/m", "x": 1}'
        self.put(text)
        opencode.only_local(self.home, True)
        self.assertEqual((self.home / "opencode.jsonc.backup-engine-launcher").read_text(), text)
        self.put("\ufeff" + text)
        opencode.only_local(self.home, False)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "\ufeff" + text)

    def test_togliere_la_regola_lascia_i_commenti(self):
        self.put('{"policies": [%s /* perche */, {"action": "z"}]}' % json.dumps(RULE))
        opencode.only_local(self.home, False)
        self.assertIn("/* perche */", self.file.read_text())
        self.assertEqual(self.got()["policies"], [{"action": "z"}])

    def test_prima_del_primo_modello_non_scrive(self):
        opencode.only_local(self.home, True)
        self.assertFalse(self.file.exists())
        self.put(MINE)
        opencode.only_local(self.home, True)
        self.assertEqual(self.file.read_text(encoding="utf-8"), MINE)


class Vista(Base):
    def test_le_chiavi_non_si_vedono(self):
        self.put("""{
  // token sk-nelcommento123
  "model": "x/y",
  "provider": { "x": { "options": { "apiKey": "abc", "baseURL": "https://u:pw@h.example.com/v1?key=zz" }, "headers": { "X-Any": "valore" } } },
  "mcp": { "a": { "command": ["run", "--k", "valore2"], "environment": { "FOO": "valore3" } } },
  /* virgolette " */ "limit": 5 // "token
}""")
        text = "\n".join(x["text"] for x in opencode.view(self.home))
        for secret in ("sk-nel", "abc", "u:pw", "zz", "valore", "token"):
            self.assertNotIn(secret, text)
        for shown in ('"model": "x/y"', '"limit": 5', "h.example.com"):
            self.assertIn(shown, text)
        self.assertFalse(any(x["own"] for x in opencode.view(self.home)))

    def test_si_mostra_solo_cio_che_si_conosce(self):
        self.put(r"""{ "providers": { "strata": { "settings": { "baseURL": "http://user:SECRET01@10.0.0.5:47831/v1?api_key=SECRET02" } }, "x": { "settings": { "baseURL": "https:\/\/user:SECRET03@h.example\/v1?key=SECRET04" } } },
  "model": "strata/m", "pwd": "SECRET05", "plugin": [["p", { "MY_VALUE": "SECRET06" }]], "template": "curl -H 'Authorization: Bearer SECRET07'", "opts": ["--api-key", "SECRET08"],
  "password": 11223344, "altro": 55443322, "permission": { "bash": { "curl -H 'Authorization: Bearer SECRET09' *": "allow" } }, "compaction": { "auto": true, "reserved": 8000 } }""")
        text = json.dumps(opencode.view(self.home)) + str(opencode.read(self.home))
        self.assertNotRegex(text, "SECRET|11223344|55443322")
        for shown in ("strata/m", "8000", "10.0.0.5:47831", "true"):
            self.assertIn(shown, text)

    def test_le_righe_del_launcher(self):
        self.put(MINE)
        self.sync()
        rows = opencode.view(self.home)
        self.assertEqual(len(rows), len(self.file.read_text(encoding="utf-8").splitlines()))
        self.assertEqual([x["n"] for x in rows], list(range(1, len(rows) + 1)))
        own = [x["text"] for x in rows if x["own"]]
        self.assertTrue(any('"model": "strata/m-9b"' in t for t in own))
        self.assertTrue(any("47831" in t for t in own))
        self.assertFalse(any("Altro" in t or "powershell" in t for t in own))

    def test_un_file_rotto_non_mostra_niente(self):
        self.put('{"apiKey": "segreta"\n"x"')
        self.assertEqual([x["text"] for x in opencode.view(self.home)], ["***", "***"])
        self.file.unlink()
        self.assertEqual(opencode.view(self.home), [])

    def test_cosa_c_e_scritto(self):
        self.assertEqual(opencode.read(self.home), {"model": None, "provider": None, "context": None, "url": None, "key": False})
        self.sync()
        self.assertEqual(opencode.read(self.home), {"model": "m-9b", "provider": "strata", "context": 131072, "url": "http://127.0.0.1:47831/v1", "key": True})
        self.put('{"model": {"providerID": "a", "model": "b"}}')
        self.assertEqual(opencode.read(self.home)["provider"], "a")


class Elenco(unittest.TestCase):
    def test_una_versione_non_letta_si_richiede(self):
        exe, outs = Path(tempfile.gettempdir()) / "opencode-che-non-c-e.exe", [opencode.subprocess.TimeoutExpired("x", 1), mock.Mock(stdout="2.6.7")]
        with mock.patch.object(opencode.subprocess, "run", side_effect=outs) as run, mock.patch.object(opencode.time, "monotonic", side_effect=[0, 10, 100, 101]):
            self.assertEqual([opencode._major(exe, 1) for _ in range(4)], [0, 0, 2, 2])
        self.assertEqual(run.call_count, 2)

    def listed(self, *outs):
        outs = list(outs)
        with mock.patch.object(opencode, "program", lambda: Path("C:/x/opencode-cli.exe")), mock.patch.object(opencode, "SECONDS", 0.2), mock.patch.object(opencode, "PAUSE", 0.01), \
                mock.patch.object(opencode.subprocess, "run", side_effect=lambda *a, **k: mock.Mock(stdout=outs.pop(0) if len(outs) > 1 else outs[0], returncode=0)):
            return opencode.listed("strata", "m-9b")

    def test_aspetta_che_opencode_rilegga(self):
        self.assertTrue(self.listed("altro/x\n", "altro/x\nstrata/m-9b\n"))
        self.assertFalse(self.listed("strata/m-9b-altro\n"))

    def test_se_opencode_non_risponde(self):
        with mock.patch.object(opencode, "program", lambda: Path("C:/x")), mock.patch.object(opencode.subprocess, "run", side_effect=opencode.subprocess.TimeoutExpired("x", 1)), self.assertRaisesRegex(ValueError, "non risponde"):
            opencode.listed("strata", "m-9b")
        with mock.patch.object(opencode, "program", lambda: None), self.assertRaisesRegex(ValueError, "non è installato"):
            opencode.listed("strata", "m-9b")


if __name__ == "__main__":
    unittest.main()
