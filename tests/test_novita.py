"""Cosa porta un aggiornamento del motore ai modelli sul PC: note di versione e parametri che il launcher non ha."""
import json
import time
import unittest

import basalt
import novita
import strata

BODY = """Intro.

## Highlights

- **Adapters.** A LoRA adapter now runs beside Qwen4-35B-A3B and Mistral 5 Nano ([docs](https://x.y/z)).
- **A Mistral 5 Nano crash is fixed.** A race in `top-k` could end the engine (#4180).

## Platforms

- **Radeon RX 9070 is faster on Qwen4.** Text.
- a point without a title

## Upgrading

- **Qwen3.6-35B-A3B is not in the release archives any more** (#4137). Use Qwen4-35B-A3B.
- **Removed flags and config keys:** `--control-vector`.

## Contributors

- **somebody** wrote Qwen4 things
"""
STRATA = """![x](https://img.shields.io/badge/engine-%s-2563eb)\r
### Linux AMD GPUs\r
- **Fixed long-prompt memory fault on Mistral 5 Nano (`#12264`, PR `#11835`):** Text.\r
### Muse-Glimmer & App\r
- **Restored Muse-Glimmer speculative drafting (`#12263`):** Fixed a config mismatch.\r
- **Fixed Alt+Tab focus (`#12255`):** Text.\r
"""
HEAD = "| Name | Where | Values | Default | Text |\n|---|---|---|---|---|\n"
OLD = HEAD + "| `kv-resident` | entry or engine | cells or `0` | 0 | Text. |\n| `spec` | entry or engine | integer | 8 | Text. |\n| `kv` | entry or engine | Mistral 5 Nano: `fp8` | x | Text. |\n"
NEW = HEAD + """| `kv-resident` | entry or engine | cells, `host` (Mistral 5 Nano, Muse Glimmer 1.5) or `0` | 0 | Text. |
| `kv` | entry or engine | Mistral 5 Nano: `fp8`, `nvfp4` | x | Text. |
| `laconic` | entry or engine | switch | off | Append the laconic block. Qwen4 only. |
| `roomy` | entry or engine | switch | off | For everybody. |
| `log-colors` | server | auto, on, or off | auto | ANSI colors. |
"""


def rel(tag, body, **more):
    return {"tag_name": tag, "body": body, "published_at": "2026-12-28T00:00:00Z", **more}


class Note(unittest.TestCase):
    def test_titles_lose_markdown_and_issue_numbers(self):
        got = novita.points(BODY)
        self.assertEqual([p["title"] for p in got], ["Adapters", "A Mistral 5 Nano crash is fixed", "Radeon RX 9070 is faster on Qwen4",
                                                    "Qwen3.6-35B-A3B is not in the release archives any more", "Removed flags and config keys"])
        self.assertEqual(got[0]["text"], "A LoRA adapter now runs beside Qwen4-35B-A3B and Mistral 5 Nano (docs).")
        self.assertEqual([p["warn"] for p in got], [False, False, False, True, True])
        self.assertEqual(novita.points(STRATA)[1]["title"], "Restored Muse-Glimmer speculative drafting")

    def test_what_names_another_card_is_not_for_here(self):
        self.assertEqual([p["here"] for p in novita.points(BODY)][:3], [True, True, False])
        self.assertEqual([p["here"] for p in novita.points(STRATA)], [False, True, True])

    def test_hostile_or_empty_text(self):
        self.assertEqual(novita.points(None), [])
        got = novita.points("- **" + "a" * 5000 + "** " + "b" * 50000 + "\n" + "- **x** y\n" * 500)
        self.assertLessEqual(len(got), novita.MOST)
        self.assertLessEqual(max(len(p["title"]) + len(p["text"]) for p in got), 1000)


    def test_a_long_point_ends_on_a_whole_word(self):
        self.assertTrue(novita.points('- **x** ' + 'parola ' * 200)[0]['text'].endswith('parola…'))

    def test_a_warning_at_the_end_of_long_notes_is_kept(self):
        got = novita.points("- **x** y\n" * 200 + "## Upgrading\n- **Careful.** z\n")
        self.assertEqual((len(got), got[-1]["title"]), (novita.MOST, "Careful"))

    def test_an_endless_heading_does_not_block(self):
        at = time.monotonic()
        novita.points("## " + "[" * 100000 + "\n- **x** y")
        self.assertLess(time.monotonic() - at, 2)


class Motori(unittest.TestCase):
    def test_basalt_keeps_the_notes_when_the_table_is_missing(self):
        def fetch(url):
            if "/docs/" in url:
                raise OSError("404")
            return json.dumps([rel("v0.12.0", BODY)]).encode()
        got = basalt.news({"latest": "0.12.0"}, "0.11.0", fetch, OLD)
        self.assertEqual((len(got["releases"]), got["params"], got["gone"]), (1, [], []))

    def test_basalt_reads_every_release_after_the_installed_one(self):
        pages = {novita.API.format("jesdga95/basalt"): json.dumps([rel("v0.13.0", BODY, draft=True), rel("v0.12.0", BODY), rel("v0.11.1", "- **Qwen4 fix.** t"), rel("v0.11.0", BODY)]).encode(),
                 basalt.DOCS_URL.format("0.12.0"): NEW.encode()}
        got = basalt.news({"latest": "0.12.0"}, "0.11.0", pages.__getitem__, OLD)
        self.assertEqual([r["version"] for r in got["releases"]], ["0.12.0", "0.11.1"])
        self.assertEqual({p["name"]: p["families"] for p in got["params"]}, {"kv-resident host": ["glimmer", "mistral5"], "laconic": ["qwen4"], "roomy": []})
        self.assertEqual(got["gone"], ["spec"])

    def test_without_the_installed_table_nothing_is_called_new(self):
        self.assertEqual(basalt.compare_docs("", NEW), ([], []))
        self.assertEqual(basalt.compare_docs(OLD, "<html>"), ([], []))

    def test_strata_follows_the_engine_number(self):
        page = json.dumps([rel("v0.2.46", STRATA % "0.1.98"), rel("v0.2.45", STRATA % "0.1.97"), rel("v0.2.44", STRATA % "0.1.96"), rel("v0.2.38", "- **old** x")]).encode()
        got = strata.news({"parts": ["motore 0.1.97 → 0.1.98", "Strata Control 0.1.96 → 0.1.98"]}, "0.2.46", lambda url: page)
        self.assertEqual([r["version"] for r in got["releases"]], ["0.2.46", "0.2.45"])
        self.assertEqual((got["params"], got["gone"]), ([], []))


class Righe(unittest.TestCase):
    NEWS = {"releases": [{"version": "0.12.0", "date": None, "page": "https://x", "points": novita.points(BODY)}], "gone": [],
            "params": [{"name": "laconic", "families": ["qwen4"], "text": ""}, {"name": "roomy", "families": [], "text": ""}]}

    def test_one_row_for_each_family_on_the_pc(self):
        got = novita.about(self.NEWS, [{"name": "Qwen4 35B A3B", "version": "Qwen4-35B-A3B-NVFP4"}, {"name": "Qwen4 35B A3B AD", "version": "qwen4-35b-a3b-ad"}, {"name": "Mistral 5 Nano", "version": "Mistral-5-Nano"}])
        self.assertEqual([(r["names"], r["titles"], r["params"]) for r in got["rows"]], [
            (["Qwen4 35B A3B", "Qwen4 35B A3B AD"], ["Adapters"], ["laconic", "roomy"]),
            (["Mistral 5 Nano"], ["A Mistral 5 Nano crash is fixed", "Adapters"], ["roomy"])])
        self.assertEqual(got["absent"], ["Qwen3.6-35B-A3B is not in the release archives any more"])

    def test_warnings_that_name_no_model_are_counted(self):
        self.assertEqual(novita.about(self.NEWS, [])["general"], 1)

    def test_a_warning_about_a_model_on_the_pc_goes_in_its_row(self):
        got = novita.about(self.NEWS, [{"name": "Qwen3.6", "version": "Qwen3.6-35B-A3B"}])
        self.assertEqual(got["rows"][0]["warn"], ["Qwen3.6-35B-A3B is not in the release archives any more"])
        self.assertEqual(got["absent"], [])

    def test_a_section_counts_only_when_it_is_about_one_family(self):
        body = "### Qwen4 Packs, Muse-Glimmer & App\n- **Fixed Alt+Tab focus.** t\n### Muse Glimmer 1.5\n- **Prompts.** faster\n"
        news = {"releases": [{"version": "1", "date": None, "page": "", "points": novita.points(body)}], "params": [], "gone": []}
        self.assertEqual(novita.about(news, [{"name": "Muse", "version": "glimmer-gsq"}])["rows"][0]["titles"], ["Prompts"])

    def test_nemochonk_is_mistral_5_nano(self):
        self.assertIn("A Mistral 5 Nano crash is fixed", novita.about(self.NEWS, [{"name": "NemoChonk", "version": "nemochonk-gsq"}])["rows"][0]["titles"])

    def test_unknown_model_or_none(self):
        self.assertEqual(novita.about(self.NEWS, [])["rows"], [])
        self.assertEqual(novita.about(self.NEWS, [{"name": "Boh", "version": "boh-1b"}])["rows"][0]["titles"], [])


if __name__ == "__main__":
    unittest.main()
