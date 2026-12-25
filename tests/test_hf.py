import http.client
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import hf

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 22, 13, 0, tzinfo=timezone.utc)


def fake(url):
    """Le risposte vere di Hugging Face del 22/12/2026, salvate; i repository non salvati danno errore 404."""
    path = url.removeprefix("https://huggingface.co/api/")
    if path.endswith("/following/orgs"):
        return []
    if path.endswith("/following"):
        name = "hf-following.json"
    elif path.endswith("/likes"):
        name = "hf-likes.json"
    elif path.startswith("models?author="):
        name = f"hf-models-{path.split('=')[1].split('&')[0]}.json"
    else:
        name = "hf-repo-" + path.removeprefix("models/").split("?")[0].replace("/", "--") + ".json"
    f = FIX / name
    if not f.exists():
        raise OSError(f"404 {path}")
    return json.loads(f.read_text(encoding="utf-8"))


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "hf.json"

    def scan(self, fetch=fake, now=NOW):
        return hf.scan("qualcuno", self.cache, fetch=fetch, now=now)

    def test_without_a_user_only_the_engine_authors_are_read(self):
        asked = []
        hf.scan("", self.cache, fetch=lambda url: asked.append(url) or fake(url), now=NOW)
        self.assertEqual([u for u in asked if "/users/" in u], [])
        self.assertEqual(hf.load(self.cache)["authors"], hf.OFFICIAL)
        self.assertTrue(hf.load(self.cache)["rows"])

    def versions(self, rows, repo):
        return {r["version"]: r for r in rows if r["repo"] == repo}

    def test_basalt_versions_of_followed_authors(self):
        rows = self.scan()["rows"]
        swift = self.versions(rows, "ukisai/Swift-Qwen4-35B-A3B-Basalt")
        self.assertEqual({v: r["gib"] for v, r in swift.items()},
                         {"Swift-Qwen4-35B-A3B-MXFP8": 57.6, "Swift-Qwen4-35B-A3B-NVFP4": 32.0})
        pi = self.versions(rows, "Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Basalt")
        self.assertEqual(sorted(pi), ["Qwen4-35B-A3B-Pi-Agent-v5-Standard-NVFP4", "Qwen4-35B-A3B-Pi-Agent-v5-Uncensored-NVFP4"])
        self.assertEqual({r["engine"] for r in [*swift.values(), *pi.values()]}, {"basalt"})
        self.assertEqual(pi["Qwen4-35B-A3B-Pi-Agent-v5-Standard-NVFP4"]["author"], "Yanyun233")

    def test_every_file_has_its_checksum(self):
        for r in self.scan()["rows"]:
            for f in r["files"]:
                self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$", f["path"])

    def test_strata_files_and_usable_ggufs(self):
        rows = self.scan()["rows"]
        self.assertIn("Qwen4-35B-A3B-Ultra-Pi-Agent-v3", self.versions(rows, "Yanyun233/Qwen4-35B-A3B-Ultra-Pi-Agent-v3"))
        gguf = self.versions(rows, "Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Mixed-GGUF")
        self.assertEqual(len(gguf), 10)
        self.assertEqual({r["engine"] for r in gguf.values()}, {"strata"})

    def test_fresh_files_of_a_row(self):
        row = self.scan()["rows"][0]
        self.assertEqual(hf.fresh(row, fetch=fake), row["files"])
        with self.assertRaises(ValueError):
            hf.fresh({**row, "files": [{"path": "tolto.basalt"}]}, fetch=fake)

    def test_companion_files_are_not_models(self):
        rows = self.scan()["rows"]
        official = self.versions(rows, "strata-engine/Qwen4-35B-A3B-Strata")
        self.assertEqual(sorted(official), ["Qwen4-35B-A3B-Balanced", "Qwen4-35B-A3B-Balanced-v3", "Qwen4-35B-A3B-Compact",
                                            "Qwen4-35B-A3B-Compact-v3", "Qwen4-35B-A3B-Ultra"])
        self.assertEqual(sorted(self.versions(rows, "strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata")),
                         ["NemoChonk-Nano-95B-A7B-Compact", "NemoChonk-Nano-95B-A7B-Ultra"])

    def test_split_files_are_one_version(self):
        v = self.versions(self.scan()["rows"], "ukisai/Swift-Qwen4-35B-A3B-GGUF")["Swift-Qwen4-35B-A3B-IQ3_S"]
        self.assertEqual((len(v["files"]), v["gib"], v["main_gib"]), (2, 27.8, 17.0))

    def test_ggufs_strata_cannot_run_are_left_out(self):
        repos = {r["repo"] for r in self.scan()["rows"]}
        self.assertFalse([r for r in repos if "Ornith" in r or "Bonsai" in r or "3.8-27" in r or "GLM" in r])

    def test_a_gguf_is_recognised_by_the_model_it_comes_from(self):
        def fetch(url):
            if "models/ukisai/Swift-Inkling-2-" in url:  # nel nome del primo non c'e' "Mini": lo dice il modello di partenza
                return {"id": url.split("models/")[1].split("?")[0], "createdAt": "2026-12-01T00:00:00+00:00", "lastModified": "2026-12-01T00:00:00+00:00",
                        "siblings": [{"rfilename": "Swift-Inkling-2-GSQ-RCO-IQ3_S.gguf", "size": 2 ** 30, "lfs": {"sha256": "a" * 64}}]}
            return fake(url)
        got = self.versions(self.scan(fetch)["rows"], "ukisai/Swift-Inkling-2-GSQ-RCO-GGUF")["Swift-Inkling-2-GSQ-RCO-IQ3_S"]
        self.assertEqual((got["engine"], got["base"]), ("strata", "thinkingmachines/Inkling-2-Mini"))
        self.assertEqual(hf.fresh(got, fetch=fetch), got["files"])

    def test_every_row_says_which_model_it_comes_from(self):
        base = {r["repo"]: r["base"] for r in self.scan()["rows"]}
        for repo in ("ukisai/Swift-Qwen4-35B-A3B-GGUF", "Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Basalt", "Yanyun233/Qwen4-35B-A3B-Ultra-Pi-Agent-v3", "jesdga/Qwen4-35B-A3B-Basalt"):
            self.assertEqual(base[repo], "Qwen/Qwen4-35B-A3B", repo)

    def test_repositories_no_engine_can_run_are_listed_apart(self):
        got = self.scan()
        hidden = {h["repo"]: h for h in got["hidden"]}
        self.assertEqual(hidden["ukisai/Swift-Bonsai-2-GGUF"], {"repo": "ukisai/Swift-Bonsai-2-GGUF", "author": "ukisai", "base": "prism-ml/Ternary-Bonsai-2-27B-gguf", "kind": "GGUF"})
        self.assertEqual(hidden["ukisai/Swift-Qwen4-35B-A3B-MLX-4bit"]["kind"], "MLX")
        self.assertEqual(hidden["ukisai/Swift-Qwen4-35B-A3B-FP8"]["base"], "Qwen/Qwen4-35B-A3B")
        self.assertFalse({r["repo"] for r in got["rows"]} & set(hidden))

        def fetch(url):
            if "author=ukisai" in url:
                raise OSError("tempo scaduto")
            return fake(url)
        self.assertEqual({h["repo"] for h in self.scan(fetch)["hidden"]}, set(hidden))  # chi non risponde resta com'era

    def test_profiles_and_repositories_added_in_the_launcher(self):
        follow = ["Yanyun233", "ukisai/Swift-Qwen4-35B-A3B-Basalt", "ukisai/solo-pesi"]

        def fetch(url):
            if "ukisai/solo-pesi" in url:
                return {"id": "ukisai/solo-pesi", "createdAt": "", "lastModified": "", "tags": ["base_model:a/b"], "siblings": [{"rfilename": "x.safetensors", "size": 1}]}
            return fake(url)
        got = hf.scan("", self.cache, follow, fetch=fetch, now=NOW)
        self.assertEqual(got["authors"], [*hf.OFFICIAL, "Yanyun233"])
        self.assertEqual({r["repo"] for r in got["rows"] if r["author"] == "ukisai"}, {"ukisai/Swift-Qwen4-35B-A3B-Basalt"})
        self.assertIn({"repo": "ukisai/solo-pesi", "author": "ukisai", "base": "a/b", "kind": "safetensors"}, got["hidden"])

    def test_followed_organisations_count_like_people(self):
        def fetch(url):
            if url.endswith("/following"):
                return [{"user": "Yanyun233", "type": "user"}]
            return [{"name": "ukisai", "type": "org"}] if url.endswith("/following/orgs") else fake(url)
        got = self.scan(fetch)
        self.assertEqual((got["authors"], got["errors"]), ([*hf.OFFICIAL, "Yanyun233", "ukisai"], got["errors"]))
        self.assertFalse([e for e in got["errors"] if "organizzazioni" in e])
        self.assertTrue([r for r in got["rows"] if r["author"] == "ukisai"])

        def broken(url):
            if url.endswith("/following/orgs"):
                raise OSError("503")
            return fetch(url)
        later = self.scan(broken)
        self.assertIn("ukisai", later["authors"])  # senza risposta resta quello che si sapeva
        self.assertTrue([e for e in later["errors"] if "organizzazioni seguite" in e])

    def test_tables_and_drafters_are_not_models(self):
        for name in ("Qwen4-35B-A3B-ngram-BF16.gguf", "dspark-Inkling-2-Mini-Q8_0.gguf"):
            self.assertIsNone(hf._engine(name, "ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF", ""), name)

    def test_a_profile_typed_in_another_case_is_found(self):
        asked = []

        def fetch(url):  # come Hugging Face: l'elenco per autore distingue le maiuscole, la pagina del profilo no
            asked.append(url)
            if url.endswith("users/UKISAI/overview"):
                raise OSError("404")
            if url.endswith("organizations/UKISAI/overview"):
                return {"name": "ukisai"}
            return [] if "author=UKISAI" in url else fake(url)
        got = hf.scan("", self.cache, ["UKISAI"], fetch=fetch, now=NOW)
        self.assertEqual(got["authors"], [*hf.OFFICIAL, "ukisai"])
        self.assertTrue([r for r in got["rows"] if r["author"] == "ukisai"])
        asked.clear()
        hf.scan("", self.cache, ["UKISAI"], fetch=fetch, now=NOW)
        self.assertFalse([u for u in asked if "overview" in u])  # il nome giusto ormai si sa
        self.assertTrue(all("limit=1000" in u for u in asked if "author=" in u))

    def test_a_repository_reached_by_two_names_appears_once(self):
        def fetch(url):  # Hugging Face manda al nome vero chi usa altre maiuscole o un nome vecchio
            return fake(url.replace("UKISAI/swift-qwen4-35b-a3b-basalt", "ukisai/Swift-Qwen4-35B-A3B-Basalt"))
        rows = hf.scan("", self.cache, ["UKISAI/swift-qwen4-35b-a3b-basalt", "ukisai/Swift-Qwen4-35B-A3B-Basalt"], fetch=fetch, now=NOW)["rows"]
        self.assertEqual(len([r for r in rows if r["repo"] == "ukisai/Swift-Qwen4-35B-A3B-Basalt"]), 2)

    def test_liked_and_followed_repo_appears_once(self):
        def fetch(url):
            if url.endswith("/likes"):
                return [{"repo": {"name": "ukisai/Swift-Qwen4-35B-A3B-Basalt", "type": "model"}},
                        {"repo": {"name": "qualcuno/dati", "type": "dataset"}}]
            return fake(url)
        rows = self.scan(fetch)["rows"]
        self.assertEqual(len(self.versions(rows, "ukisai/Swift-Qwen4-35B-A3B-Basalt")), 2)
        self.assertEqual(len([r for r in rows if r["repo"] == "ukisai/Swift-Qwen4-35B-A3B-Basalt"]), 2)

    def test_one_author_failing_keeps_the_others_and_the_old_rows(self):
        first = self.scan()

        def fetch(url):
            if "author=ukisai" in url:
                raise OSError("tempo scaduto")
            return fake(url)
        second = self.scan(fetch)
        self.assertTrue([e for e in second["errors"] if "ukisai" in e and "tempo scaduto" in e])
        self.assertEqual({r["repo"] for r in second["rows"]}, {r["repo"] for r in first["rows"]})

    def test_a_strange_answer_costs_only_that_repository(self):
        first = self.scan()
        repo = "models/ukisai/Swift-Qwen4-35B-A3B-Basalt"

        def cut(url):
            raise http.client.IncompleteRead(b"")

        def no_size(url):
            j = fake(url)
            del j["siblings"][0]["size"], j["siblings"][1]["size"]
            for s in j["siblings"]:
                s.pop("size", None)
            return j
        for bad in (cut, no_size, lambda url: {"error": "troppe richieste"}, lambda url: None):
            got = self.scan(lambda url: bad(url) if repo in url else fake(url))
            self.assertEqual(self.ids(got), self.ids(first))
            self.assertEqual(len(got["errors"]), 1 + len(first["errors"]))
            self.assertNotIn("'size'", got["errors"][-1])

    def test_strange_list_of_followed_profiles_keeps_the_saved_list(self):
        first = self.scan()
        got = self.scan(lambda url: {"error": "x"} if url.endswith("/following") else fake(url))
        self.assertEqual((got["rows"], got["checked_at"]), (first["rows"], first["checked_at"]))
        self.assertTrue(got["errors"])

    def test_a_wrong_user_name_still_reads_the_engine_authors(self):
        def fetch(url):
            if "/users/" in url:
                raise OSError("404")
            return fake(url)
        got = self.scan(fetch)
        self.assertEqual({r["author"] for r in got["rows"]}, set(hf.OFFICIAL))
        self.assertEqual(got["checked_at"], NOW.isoformat())
        self.assertTrue(got["errors"])

    def test_without_a_user_no_network_keeps_the_date(self):
        def down(url):
            raise OSError("rete assente")
        good = hf.scan("", self.cache, fetch=fake, now=NOW)
        later = hf.scan("", self.cache, fetch=down, now=NOW + timedelta(days=2))
        self.assertEqual((later["rows"], later["checked_at"]), (good["rows"], good["checked_at"]))

    def test_old_models_of_a_user_added_later_are_not_new(self):
        hf.scan("", self.cache, fetch=fake, now=NOW)
        rows = self.scan(now=NOW + timedelta(days=1))["rows"]
        self.assertFalse([r["repo"] for r in rows if r["repo"] == "ukisai/Swift-Qwen4-35B-A3B-Basalt" and r["is_new"]])

    def ids(self, got):
        return sorted(r["repo"] + "/" + r["version"] for r in got["rows"])

    def test_failed_likes_keep_the_models_found_only_there(self):
        def liked(url):
            if url.endswith("/following"):
                return []
            if url.endswith("/likes"):
                return [{"repo": {"name": "ukisai/Swift-Qwen4-35B-A3B-Basalt", "type": "model"}}]
            return fake(url)

        def down(url):
            if url.endswith("/likes"):
                raise OSError("tempo scaduto")
            return liked(url)
        first = self.scan(liked)
        self.assertTrue([i for i in self.ids(first) if i.startswith("ukisai/")])
        self.assertEqual(self.ids(self.scan(down)), self.ids(first))

    def test_failing_author_with_a_liked_repository_is_never_doubled(self):
        def fetch(url):
            if url.endswith("/likes"):
                return [{"repo": {"name": "ukisai/Swift-Qwen4-35B-A3B-Basalt", "type": "model"}}]
            if "author=ukisai" in url:
                raise OSError("tempo scaduto")
            return fake(url)
        first = self.scan()
        for _ in range(2):
            self.assertEqual(self.ids(self.scan(fetch)), self.ids(first))

    def test_saved_list_of_another_shape_is_ignored(self):
        for text in ("null", "[]", "{}", '{"rows": null}'):
            self.cache.write_text(text, encoding="utf-8")
            self.assertEqual(hf.load(self.cache), {"rows": [], "checked_at": None, "authors": [], "seen": {}}, text)

    def test_no_network_returns_the_saved_list_with_its_date(self):
        def down(url):
            raise OSError("rete assente")
        empty = self.scan(down)
        self.assertEqual((empty["rows"], empty["checked_at"]), ([], None))
        self.assertTrue(empty["errors"])
        good = self.scan()
        later = self.scan(down, NOW + timedelta(days=2))
        self.assertEqual(later["rows"], good["rows"])
        self.assertEqual(later["checked_at"], good["checked_at"])
        self.assertTrue(later["errors"])

    def test_official_authors_are_always_included(self):
        def fetch(url):
            return [] if url.endswith("/following") else fake(url)
        self.assertIn("jesdga/Qwen4-35B-A3B-Basalt", {r["repo"] for r in self.scan(fetch)["rows"]})
        self.assertIn("strata-engine/Qwen4-35B-A3B-Strata", {r["repo"] for r in self.scan(fetch)["rows"]})

    def test_broken_cache_is_ignored(self):
        self.cache.write_text("{rotto", encoding="utf-8")
        self.assertTrue(self.scan()["rows"])

    def test_new_means_first_seen_in_the_last_week(self):
        rows = self.scan()["rows"]
        new = {r["repo"] for r in rows if r["is_new"]}
        self.assertIn("strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata", new)   # creato il 18/12
        self.assertNotIn("ukisai/Swift-Qwen4-35B-A3B-Basalt", new)                  # creato l'11/12

        def fetch(url):
            j = fake(url)
            if "models/ukisai/Swift-Qwen4-35B-A3B-Basalt" in url:
                j["siblings"].append({"rfilename": "Swift-Qwen4-35B-A3B-NVFP4-v2.basalt", "size": 2 ** 35, "lfs": {"sha256": "a" * 64}})
            return j
        later = self.scan(fetch, NOW + timedelta(days=1))["rows"]
        v = self.versions(later, "ukisai/Swift-Qwen4-35B-A3B-Basalt")
        self.assertTrue(v["Swift-Qwen4-35B-A3B-NVFP4-v2"]["is_new"])
        self.assertFalse(v["Swift-Qwen4-35B-A3B-NVFP4"]["is_new"])
        much_later = self.scan(fetch, NOW + timedelta(days=9))["rows"]
        self.assertFalse([r for r in much_later if r["is_new"]])


if __name__ == "__main__":
    unittest.main()
