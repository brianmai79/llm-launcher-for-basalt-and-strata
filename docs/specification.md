# Project specification

English | [Italiano](specifiche.md)

This document describes what the launcher does, how it is built and which rules it follows, in enough detail to build it again from an empty folder. How to use it is in the [guide](guide.md).

- [Purpose and limits](#purpose-and-limits)
- [Requirements](#requirements)
- [Architecture](#architecture)
- [Server and page API](#server-and-page-api)
- [Engines](#engines)
- [Memory estimate and verdicts](#memory-estimate-and-verdicts)
- [Models: sources and downloads](#models-sources-and-downloads)
- [Starting a model](#starting-a-model)
- [Harnesses](#harnesses)
- [Tests of speed and answers](#tests-of-speed-and-answers)
- [Weekly check](#weekly-check)
- [Saved data](#saved-data)
- [The page](#the-page)
- [Security rules](#security-rules)
- [Installer and updates](#installer-and-updates)
- [Automated tests](#automated-tests)
- [Order of construction](#order-of-construction)
- [How to add an engine or a harness](#how-to-add-an-engine-or-a-harness)

## Purpose and limits

The launcher runs language models on one Windows PC with an NVIDIA card, through two engines written by other people: [Basalt](https://github.com/jesdga95/basalt) and [Strata](https://github.com/niko1221/strata). It answers four questions:

1. Which models can this PC run, and where will they sit in memory?
2. What is the best way to start this model here?
3. How do I use it in my coding program?
4. Which model, drafter and context give correct answers at a good speed?

Rules that hold everywhere:

- Every feature exists for both engines, unless an engine has nothing to offer for it.
- An estimate is called an estimate. A value that has not been measured is shown as "to be measured", never as 0.
- Engine defaults are read from the installed engine, not copied into the launcher. A recommended value always carries its reason.
- Nothing is downloaded, installed, deleted or stopped without a click. If the click has a consequence the user may not expect, the page asks first and says what will happen.
- Files that belong to the user or to an engine are changed only where the launcher's own entries are, after a backup. Strata profiles are never written.
- A state is always an icon and a word. Colour alone never carries a meaning.

Out of scope: Linux, macOS, cards from other makers, several cards at once, access from the network, training, a chat window.

## Requirements

| Part | Version |
|---|---|
| System | Windows 11, 64 bit |
| Card | NVIDIA with `nvidia-smi` |
| Python | 3.15, standard library only |
| Page | plain HTML, CSS and JavaScript, no framework and no build step |
| Browser | Edge in app mode, or the default browser |
| Page tests | Node, any version with `Map.groupBy`; skipped if missing |
| Installer | Inno Setup 6 |

No Python package is installed. The two engines, the harnesses and the models are external programs with their own installers and licenses.

## Architecture

A local web server and a page. The server is a Python process that reads the PC, starts the engines and writes files. The page polls it and draws the state. The engines are separate processes that write to a log file, not to a pipe, so they survive a launcher that is replaced or killed.

Closing. Every page has an identifier, sent with each request, and says goodbye when it is closed. If no page comes back within 10 seconds and no other window is open, the launcher stops the engines it started, restores the harnesses and ends. A download or a test finishes first; a start in progress is cancelled. Without a goodbye, 3 minutes of silence end the launcher only if none of its engines is on or its window no longer exists: browsers freeze minimised pages, and a harness may still be using the model. A launcher update leaves the engines on, uninstalling stops them.

| File | Responsibility |
|---|---|
| `launcher.py` | HTTP server, the `App` class with one method per page action, the start chain, the tests, the main loop |
| `jobs.py` | one long job at a time in a thread, with percentage, text, log, cancel and the plan of a test |
| `basalt.py`, `basalt_data.json` | everything about Basalt; the JSON holds model families, parameter descriptions and recommended values |
| `strata.py`, `strata_params.json`, `strata_data.json` | everything about Strata; the JSONs hold the parameters for each family and the files each release supports |
| `strata_fit.py`, `strata_catalog.py`, `strata_ask.py` | scripts run by Strata's own Python, which call Strata's functions for memory, catalogue and the 12 questions |
| `runner.py` | processes: start, wait for `/health`, port owner, stop, command search, live speed, masking of keys |
| `hw.py` | card, power limit, RAM and drives |
| `files.py` | resumable downloads with SHA-256 and free-space check |
| `hf.py`, `recipe.py`, `support.py` | models on Hugging Face, start commands written by authors, files supported by each Strata release |
| `bugs.py`, `novita.py`, `changes.py` | open issues, release notes, differences since the last run |
| `bench.py`, `history.py` | the parts of a test shared by the engines, saved results and comparison |
| `harness.py` | which harnesses are installed, how they open and close |
| `codex.py`, `opencode.py`, `terminal.py` | the configuration of Codex, of OpenCode, and of Pi and Claude Code |
| `vault.py` | one secret on disk, encrypted by Windows for the current user |
| `release.py`, `prerequisites.py` | launcher version and update, last page of the installer |
| `ssd.ps1` | read speed of a drive, without the Windows cache |
| `web/` | the page |
| `installer/` | build script and Inno Setup script |

`basalt.py` and `strata.py` offer the same functions, so `launcher.py` treats the engines alike and uses `hasattr` for what only one of them has. The common part is: `home`, `move`, `lacks`, `settle`, `search`, `version`, `list_models`, `params`, `check_value`, `command`, `choices`, `pick`, `measure`, `download`, `removable`, `leftover`, `check_update`, `news`, `update`, plus the constant `PORT`. `ALONE` is true for Basalt, whose speed test starts an engine of its own.

The code, its comments and the texts it produces are in Italian. The page translates them, see [Languages](#languages).

## Server and page API

The server listens on `127.0.0.1`, on the first free port from 47900 to 47910. At start it knocks on the busy ports. If the same version from the same folder answers, it opens a window on that one. If the version is different and it is not working, the old one is closed and replaced. A copy from another folder is left alone and the next port is used.

Every request goes through these checks, in this order:

1. The body is read, up to 1 MiB.
2. The `Host` header must be `127.0.0.1:<port>` or `localhost:<port>`.
3. `/ping` answers without a code: application name, version (a hash of all code files), folder hash, whether it is busy.
4. `/api/*` needs the `X-Launcher-Token` header. The token is random, created at start and written into the page.
5. Any other path must be the exact name of a file in `web/`, read into memory at start.

Responses carry `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and a Content Security Policy that allows scripts only from the server itself. Errors are `{"error": "text for the user"}`.

An action that needs a yes answers `{"confirm": "question", "key": "…"}` and does nothing. The page shows the question and sends the same request again with `confirm` set to `key`. The key contains what the user saw, for example the process number or the list of files with their sizes, so a yes does not apply to a situation that has changed.

| Action | What it does |
|---|---|
| `state` | engines, models, verdicts, history, settings: read when `revision` changes |
| `live` | hardware, job, running engines, harness states: every 5 s, every 1 s during a job |
| `speed` | tokens per second of the running engine, every second |
| `params`, `save`, `preview` | parameters of a model, save them, memory and arguments with the current choices |
| `start`, `stop`, `align` | start chain, stop an engine, write the harness configuration again |
| `pick`, `config`, `edit` | chosen harness and OpenCode's "Local models only", show its file, open it in Notepad |
| `choices`, `results`, `bench`, `skip`, `use`, `disk` | what can be tested, results, start a test, skip a model, save the best combination, drive speed |
| `place`, `browse`, `format`, `download`, `extra`, `delete` | folder and free space, Windows folder window, drafter in a published file, download, add a missing file, delete |
| `follow`, `choose`, `scan`, `catalogue` | follow a profile, tick a version, weekly check now, Strata catalogue without Strata |
| `home`, `key`, `settings`, `refresh`, `cancel` | engine folder, Strata API key, settings, read the PC again, stop the job |
| `update`, `upgrade`, `seen` | update an engine, update the launcher, release notes read |

## Engines

| | Basalt | Strata |
|---|---|---|
| Port | 8080 | 47831 |
| Start | `basalt.exe serve --config <file>` | Strata's Python, `strata.py serve --profile <file> --port 47831` |
| Configuration | `data/basalt-run.json`, only the values that differ from the default | `data/strata-run.json`, a copy of the profile with the chosen values |
| Model files | `.basalt` | `.strata`, and `.gguf` for the families it supports |
| Parameters | declared by the installed version, in its documentation and option list | `strata_params.json`, by model family |
| Key | none | `STRATA_API_KEY`, optional |

Both answer on the same paths, which are the only contract the launcher needs from a running engine:

- `/health`: `loaded` is true when the model is ready, `load.percent` while it loads.
- `/v1/models`: identifier, context, input types and reasoning levels of the running model. The two engines use different names for the same fields, and `runner.live_model` makes them equal.
- `/metrics`: live prefill and generation speed, and the last requests.
- `/v1/chat/completions` and `/v1/messages`: the OpenAI and Anthropic formats, used by the harnesses.

Finding the engines. Strata is read from the entry its installer leaves in Windows. Basalt is searched in the user folder and on fixed drives, three levels deep; among several copies the one already prepared wins, then the newest. A folder chosen by the user is never replaced. If the drive of a known folder is missing, the launcher waits for it.

Parameters. Each row has a key, a type (`num`, `bool`, `list`, `text`), a value, a default and an explanation, and only appears if the model accepts it. Values are checked twice: by simple rules in the launcher, then by the engine where it has a function for that. Paths must exist. Parameters for several cards, for the network address and for diagnostics are left out on purpose, and listed under `left` in the JSON files so that a test notices new ones.

A Strata profile is read, copied and changed in the copy, in the same fields the Strata app uses for that family. The key typed in the launcher travels in an environment variable and is never written into the copy.

## Memory estimate and verdicts

A model gets one verdict: fits (`ok`), tight (`limite`), slow (`lento`), to be measured (`?`), does not fit (`no`). The bar splits the size between card, RAM, SSD read for every token, and a table that some models keep on the SSD by design.

For Strata the numbers come from Strata's own functions, called through its Python. For Basalt the launcher estimates, by model type:

| Type | Rule |
|---|---|
| `gpu` | everything must be on the card: file + 1.8 GiB, against card memory − 0.6 GiB; tight with less than 1 GiB left |
| `ram` | what does not fit in card memory − 3 GiB goes to locked RAM, up to 31% of RAM |
| `ssd` | card memory − 3 GiB, then up to 45% of RAM, then SSD; slow up to 65% of the file on the SSD, beyond that it does not fit |

After a start the launcher saves how much card memory and RAM the model really took, and uses that until the engine version, the file, the card or the parameters change.

## Models: sources and downloads

The list joins the files on the PC, the engines' catalogues, and the repositories of the Hugging Face profiles the user follows. For Strata only models in its catalogue are offered as official. A repository that brings a ready pack and a start command on its page is offered as unofficial: the command is read as text, only known options with a valid form are kept, and it is never executed. Its drafter starts off; the Qwen4-35B-A3B DFlash 2 can be chosen if the file is on the PC, in the `dflash2` subfolder of the models folder or of another Qwen4's data folder. MTP is not offered, because it is made from one specific version.

Downloads:

1. The page shows the folder, the files including the drafter, and free space on each drive before and after. At least 5 GiB must stay free on every drive involved.
2. The author's page is read again, because files may have changed since the last check.
3. Each file is written as `<name>.<first 8 characters of the SHA-256>.part` and resumed after an interruption.
4. The file takes its final name only when size and SHA-256 match the published ones. Files without a published SHA-256 are refused.
5. File names from the Internet may contain only letters, digits, `_`, `-` and `.`.

Models in Strata's catalogue are downloaded by Strata's installer. Deleting shows the exact files, keeps those another model needs, and refuses files in use. A Strata model is installed if its profile exists and all its weights do, including the `-0000N-of-` parts that the profile doesn't name; the exception is Qwen4, whose table is named separately. The files of a model that isn't installed are in the `rest` field: `gib` is their size, and `cut` is true if one of them stopped halfway (`.part` or `.joining` without the whole file). The periodic check also rereads the list when one of these files disappears.

## Starting a model

"Start" runs a chain in one job. Steps already done are skipped, and the page draws the same steps before, during and after.

1. Engine. Check that the model fits with the current parameters. If engines are running, or other programs use 3 GiB or more of the card, or open issues say the model does not load, ask. Then stop the running engines, wait until memory stops falling, and start the process.
2. Model. Wait for `/health`, showing the percentage. The process on the port must be a descendant of the one started here. If the engine ends, the error contains its last three lines.
3. Configuration. Read the running model from the engine and write the harness configuration. The engine stays on even if this fails.
4. Harness. Open it, or say it is already open. If the configuration failed, nothing is opened, because the harness would answer with another model.

An engine is "ours" if its process number and its birth time match the saved ones, so it is still recognised after the launcher restarts. Any other process on the port is stopped only after a yes that names it.

## Harnesses

A harness is the coding program that uses the model. Detection runs at every reading of `live`, so a program installed while the launcher is open appears by itself.

| Harness | Detected by | Configuration written | How it opens |
|---|---|---|---|
| Codex Desktop | its Windows package | `config.toml`, a model catalogue, `.env` in `.codex` | from its Windows app entry; closed and reopened, after a yes, if it had the previous model |
| Codex in the terminal | `codex` command | the same | new terminal window |
| OpenCode Desktop | its program folder, version 2 or later | `opencode.jsonc` or `opencode.json`, a key file | its program; it reads the file again by itself |
| OpenCode in the terminal | `opencode` command, version 2 or later | the same | new terminal window |
| Pi | `pi` command that belongs to the `pi-coding-agent` package | one provider in `models.json` in `.pi/agent` | new terminal window with `--provider`, `--model` and, if chosen, `--thinking` |
| Claude Code | `claude` command, or `.local/bin/claude.exe` | none of the user's; `data/claude-code.json` belongs to the launcher | new terminal window with `--settings <file>` |

Command search looks in the absolute folders of `PATH`, both the one the launcher inherited and the one written in Windows now, and accepts only `.exe`, `.cmd` and `.bat`. It never looks in the current folder: the launcher has files called `codex.py` and `opencode.py`, which Windows could take for the programs.

Common rules for writing:

- The input is always the same: identifier, name, context, input types, reasoning levels of the running model, and the engine key.
- The identifier may contain only letters, digits, `_ . : / + -` and spaces, up to 120 characters. The key only letters, digits and `. _ ~ + / = -`.
- The new content is prepared and checked in memory, then written to a temporary file that replaces the old one. If a check fails, the files stay as they were.
- The first time, the user's file is copied next to it with the ending `.backup-engine-launcher`. A version already written by the launcher never replaces that copy.
- Stopping an engine, closing the launcher, and opening it again after an abrupt end restore the files that point to an engine that is off. Only the values written by the launcher are undone, using the copy; the rest of the file stays as it is now. If the copy already pointed to a local engine, the launcher's values are removed. Files the launcher never wrote are not touched.
- A context smaller than the harness instructions gives a warning with the number to use.
- The file shown in the page has `***` in place of keys and of every text the launcher does not recognise.

Codex. The lines before the first table of `config.toml` and the launcher's provider are changed; everything else stays the same, character by character. The catalogue `models` is always a list, input types are only `text`, `image` and `audio`, and the installed Codex is asked to read the catalogue in a separate folder before it is written. The reasoning level the user had before comes back when the model has none. A restore brings back the lines at the top; the provider, the catalogue and the key in `.env` stay, because Codex does not use them without those lines.

OpenCode. The file is edited as text through a parser that keeps comments. "Local models only" adds a policy that denies OpenCode's cloud provider, because a missing local model would be replaced by a cloud one without a message. After writing, OpenCode is asked for its list of models. A restore covers the model, the one that writes the titles, the provider, its key file and the policy.

Pi. `providers.basalt` or `providers.strata` is rewritten in `models.json`; `settings.json` is not touched, so the user's default model stays. Pi is asked for its list of models with `--list-models`, offline. If the engine has no key, the text `local` is written, because Pi hides a model without one.

Claude Code. The settings file contains only `env`: engine address, key, the same local model for every role, context and output limits, reasoning level, and `0` for the three cloud services that would win over the address. An empty `ANTHROPIC_API_KEY` keeps the user's own key from being sent. The options given on the command line win over the user's settings, and only for that window.

State of a harness: closed, ready, to be reopened, open but unknown. For Codex it comes from the birth time of the processes compared with the time of the last write. For Pi and Claude Code only the window opened by the launcher counts, identified by process number and birth time: other windows may be using other models on purpose.

## Tests of speed and answers

The user chooses models, drafters, contexts and vision. Each combination runs alone, with the card free, and is saved as soon as it ends.

1. Three rounds of the engine's own speed test.
2. Three texts common to both engines (conversation, code, prose), three rounds each, measured from the first to the last token. A warm-up round is not counted.
3. Twelve questions with a known answer, marked with Strata's rules on both engines, once for each context: the drafter does not change the answers.
4. With vision on, the time to read new images of two sizes.

The short test runs only point 2. Results show the mean and the range of the three rounds. The power limit is read while the card works, because a laptop changes it at rest.

One combination is declared best only if its slowest round beats the fastest round of all the others, under the same engine version, file, parameters and a power limit within 10%. Otherwise the page says which ones are level. The target zone of the chart starts at 10 correct answers out of 12 and 100 tokens per second.

## Weekly check

Every 7 days, or as often as chosen, or on request: followed profiles, engine catalogues, engine versions and notes, launcher versions, open issues. It only reads, without signing in, and sends no personal data. Each source fails on its own: what does not answer keeps its previous content and date.

Issues are matched to a model by family, quantisation, repository and engine version. Titles are written by strangers, so they only cause a warning and a question. Issues about other cards or systems are ignored.

Before an engine is updated, a table shows what the release notes say about each model on the PC. The new version goes into its own folder and is used only if it passes the checks.

## Saved data

Everything is in `data`, which Git ignores. Files are UTF-8 JSON, written to a temporary file and then renamed. A file that cannot be understood is set aside with a different name before it is rewritten.

| File | Content |
|---|---|
| `settings.json` | language, harness, check interval, followed and ticked entries, engine and model folders, last version read |
| `params.json` | parameters chosen for each model |
| `running.json` | process, birth time, model and values of the engines started here |
| `codex.json` | when each harness was last written, and the window of Pi and Claude Code |
| `claude-code.json` | settings for Claude Code, with the key in plain text |
| `history.json` | one row for each combination tested |
| `measured.json`, `caricati.json`, `ssd.json` | memory really used, models that have started, drive speed |
| `hf.json`, `strata-support.json`, `bugs.json`, `updates.json`, `notes.json`, `releases.json`, `changes.json` | results of the weekly check |
| `chiave-strata.bin` | Strata key encrypted by Windows |
| `basalt-run.json`, `strata-run.json`, `basalt.log`, `strata.log` | last start of each engine |

A history row contains date, engine and its version, model, file size, power limit, drafter, context, vision, parameters, speeds by text, answers, images. Rows are only added.

## The page

Three views, with engine, model and view in the address (`#engine/model/view`):

- Dashboard: three steps on the left (engine, model, harness) and the "Start" button; on the right memory, parameters, results and configuration file. Above, the engine's catalogue and the followed repositories.
- Map: one bar for each model of both engines, with memory divided by place.
- Test bench: cards of tested models; one chart of accuracy and speed with three levels (all models: one mark per model and drafter, vision off; selected model: one mark per drafter, context and vision; single tests), marks and lines that differ by engine, filters for engine, text and context; table of results, with bars in the last two levels; start of a test. The Dashboard has a smaller copy of the first level.

The bar at the top shows card and RAM, the four steps of the chain and the live speed.

### Appearance

Dark theme only. The font is Bahnschrift, then Segoe UI, with figures of equal width. Colours are variables in `style.css`.

| Meaning | Colour |
|---|---|
| Basalt | `#d55181` |
| Strata | `#c98500` |
| Card, RAM, SSD | `#338ced`, `#00a888`, `#e76624` |
| Good, tight, medium, slow, no | `#0aac23`, `#fbb315`, `#ffa733`, `#f18a59`, `#eb6263` |
| Default value | `#b3a6fa` |
| Dashboard, Map, Test bench | `#8fb4dc`, `#83bdb0`, `#cf9fbd`, mixed into backgrounds and titles |

The engine buttons have their engine's colour as a tint, and as a full fill with dark text when chosen. In the chart the colour is the engine (filled marks and solid lines for Basalt, hollow marks and dashed lines for Strata) and the shape is the drafter. Speed bars use the model's colour: one hue per family, one shade per version. Correct answers have three colours: 12 and 11 green, 10 to 8 orange, the rest red.

Buttons are at least 44 pixels high, keyboard focus is always visible, animations stop with the system's reduced-motion setting, and the page works from 420 pixels wide.

### Rules of the code

- Every text that comes from outside goes through `esc` before entering the page.
- The page is not redrawn while the user is typing or has a menu open; the redraw waits.
- An answer that arrives after the choice has changed is thrown away.
- A 403 reloads the page, because the launcher has restarted with a new token.

### Languages

The page and the program write Italian. In English, `lingua.js` translates each text as it enters the page, using the sentences in `en.js`, where `{}` is a variable part. Numbers use a comma in Italian and a point in English. The questions and texts of the tests always stay in Italian, or results would not be comparable. A test extracts every text from the code and fails if one has no English version.

## Security rules

- The server listens only on `127.0.0.1`, checks `Host`, and needs the token for every action.
- Keys never appear in the page, in the log, in the history or in error messages. The engine's log file is masked in place with asterisks of the same length.
- The Strata key is encrypted by Windows. Harnesses need it in plain text, in the file each of them reads; the guide says so.
- Text from the Internet (names, notes, issues, start commands) is data. It is never executed and never chooses a path.
- An executable is downloaded only from the official release of its project and run only if its SHA-256 is the published one.
- The launcher stops only processes it has started, or that the user has confirmed by name and number.
- Requests to the Internet carry a generic `User-Agent` and nothing about the user or the PC.

## Installer and updates

`installer/build.py` downloads the official Python package, checks its SHA-256, removes what is not needed and copies only files tracked by Git, so `data` can never end up inside. Inno Setup produces `LLM-Launcher-<version>-windows-x64-setup.exe`.

The installation is for the current user and needs no administrator rights. The default folder is `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata`, with Python in `python` and the launcher in `app`. A folder that contains other files is refused. The last page lists what is on the PC and what is missing: card, driver, engines, `uv`, harnesses found. Uninstalling asks whether to delete `data`; models and engines stay.

The version number is `NUMBER` in `release.py`, and the release tag is `v` followed by that number. A release has notes in English, a line with `---`, and notes in Italian; the page shows their bullet points. "Update the launcher" uses the installer or Git, depending on how the copy was made. The installer is run only with the SHA-256 published by GitHub. With Git, local changes stop the update.

To publish a version:

1. Change `NUMBER`, and the version in the two README files.
2. Run the tests, build the installer, install it in a temporary folder.
3. Create the commit, the annotated tag and the GitHub release with the installer attached.
4. Check that `release.check()` sees it and that the SHA-256 is right.

## Automated tests

`py -3.15 -m unittest` runs everything, without network, card, engines or harnesses. Engines are replaced by `tests/fake_engine.py`, a small server that can load, fail, stay silent or be slow. Hugging Face, GitHub and harness programs are replaced by functions passed as arguments, and every test writes to temporary folders: the user's real configuration is never read or written. Page code runs in Node with a minimal document.

A behaviour is described by a test before it is written. Tests that check the whole project look for texts without translation, engine parameters nobody handles, and files the installer would miss.

What automated tests cannot tell, and must be tried by hand on a real PC: a start with each engine, each harness answering from the chosen model, a real download, the installer.

## Order of construction

Each step gives something that works on its own.

1. `runner.py`, `hw.py`, `jobs.py` and the server with its checks, tried with the fake engine.
2. One engine: folder, models on the PC, parameters, start and stop.
3. The Dashboard with the live state.
4. The other engine, behind the same functions.
5. Memory estimate and Map.
6. Harnesses, one at a time, starting from the file format each program declares.
7. Hugging Face, downloads, deletion.
8. Tests, history, charts.
9. Weekly check, issues, release notes.
10. Languages, installer, launcher updates.

## How to add an engine or a harness

An engine is a module with the functions listed in [Architecture](#architecture), a free port, and an entry in `TITLES` and `App.engines` in `launcher.py`, `PROVIDERS` in `codex.py`, `ENGINES` in `app.js` and `RING` in `grafici.js`. It must answer `/health` and `/v1/models`.

A terminal harness needs, in `terminal.py`, its name in `TITLES`, how `program` finds it, a function that writes the configuration and returns `(messages, arguments)`, and the reading of that file for the page. Then an entry in `HARNESS` and `TOOLS` in `percorso.js`, its sentences in `en.js`, and tests with a fake program. Before writing the function, find out where the program reads its configuration, what wins over what, which fields it requires, what it does when a model is missing, and how large its first request is.
