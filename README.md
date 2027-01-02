<img src="docs/img/icon.svg" width="96" alt="">

# LLM Launcher for Basalt and Strata

English | [Italiano](README.it.md)

A local Windows launcher that picks, downloads, starts and measures models for the [Basalt](https://github.com/jesdga95/basalt) and [Strata](https://github.com/niko1221/strata) engines. Before you download a model, it tells you whether it fits in your graphics card and RAM. When it starts one, it connects the model to Codex, OpenCode, Pi or Claude Code and opens the program you chose.

- [User guide](docs/guide.md)
- [Project specification](docs/specification.md), for rebuilding the launcher or adding to it
- [Open the Dashboard](http://127.0.0.1:47900/) (only works on the PC where the launcher is running)

## Requirements

- 64-bit Windows 11 and an NVIDIA card with its drivers: the launcher reads video memory with `nvidia-smi`.
- At least one engine. [Strata](https://github.com/niko1221/strata/releases/latest) comes with its own installer. [Basalt](https://github.com/jesdga95/basalt/blob/main/docs/install.md) needs an RTX 50 card, driver 580 or later, CUDA 13 cuBLAS and `uv`, which sets it up and updates it from the launcher.
- A coding program, if you want to use the model from there: Codex or OpenCode version 2, as a desktop app or in the terminal, or Pi or Claude Code in the terminal. The launcher finds the ones you have installed, and can start the engine without any of them.
- Python 3.15 and Git, only if you run the launcher from the repository. The installer brings its own copy of Python.

## Installation

### With the installer

1. Install Strata or Basalt. The [guide](docs/guide.md#installation) explains how to set up both engines. You can also do this after the launcher.
2. Download `LLM-Launcher-…-windows-x64-setup.exe` from the [latest release](https://github.com/brianmai79/llm-launcher-for-basalt-and-strata/releases/latest) and open it.
3. The installer is not signed, so Windows may say the publisher is unknown. To go ahead, choose "More info" and then "Run anyway".
4. Choose the language and the folder, then press "Install". It installs for your user only, so Windows doesn't ask for administrator rights.
5. The last page lists what the PC has and what is missing. Most missing items have a button that downloads them or opens the instructions.
6. Open "LLM Launcher for Basalt and Strata" from the desktop icon or the Start menu.

When a new version is out you update from the page, and your settings and test history stay. Version 1.9 doesn't have that button yet, so from there run the installer of the new version.

### From the repository

You need Git and Python 3.15. Download version 1.26:

```powershell
git clone --branch v1.26 https://github.com/brianmai79/llm-launcher-for-basalt-and-strata.git
```

Go into the folder it created:

```powershell
cd llm-launcher-for-basalt-and-strata
```

Start the launcher:

```powershell
py -3.15 launcher.py
```

Updating from the page works here too and uses Git. If you have edited launcher files or have commits of your own, it stops and leaves them as they are.

### Once it is open

The window opens in Edge, or in your default browser if Edge is missing. The launcher uses port 47900 or, if that is taken, the first free one up to 47910. A few seconds after you close the window, the launcher stops the model it started, puts the settings of Codex, OpenCode and Pi back as they were, and shuts down. Engines you started elsewhere stay on.

Basalt and Strata can be in any folder: the launcher looks for them. If it can't find one, type or choose its folder on the page.

The models listed come from the engines' catalogues and their authors' Hugging Face profiles. To add others, type a profile or a repository in "Repositories you follow". If you write your Hugging Face user name at the bottom of the page, the launcher also reads the profiles and organizations you follow there and your likes.

## What it does

The numbers in the screenshots are made up: they show the page and are not benchmarks.

### Start a model and open your coding program

In the Dashboard you choose engine, model and harness: Codex, OpenCode, Pi or Claude Code. The launcher finds which ones are on the PC, including those you install while it is open. The model list only shows what the chosen engine can run, with the models you already have at the top. "Start" loads the model, writes it into the harness configuration file and opens the harness, with each step turning green as it finishes. If another engine is running, the launcher asks before stopping it.

For OpenCode the launcher edits only its own entries in `opencode.jsonc`, leaving your comments and other settings alone, then checks that OpenCode lists the model before opening it. "Local models only" is on by default and blocks OpenCode's own cloud models, because OpenCode can switch to one of them without telling you when it can't find the local model.

Pi and Claude Code open in a new terminal window, already on the running model. For Pi the launcher adds one provider to `models.json`, and your default model stays the same. Claude Code gets a settings file that applies only to that window, so your own settings are not changed.

While the model works, the bar at the top shows how many tokens per second it reads (prefill) and writes, on Basalt and on Strata.

![Bar at the top of the page while the model writes, with the reading and writing speed under "Model loaded"](docs/img/en/speed.png)

The engine parameters are next to the memory the model will use. Defaults are purple, changed values are white, and each name opens an explanation. Context, vision, drafter and reasoning are buttons on both engines. Basalt also has the cache format there, and Strata has Loop and how much room to leave for other programs. "Other settings", the purple bar under the two columns, holds every other parameter the engine accepts for that model, up to about a hundred, grouped by subject. For Strata models, Strata's own functions recalculate the memory after every change, and the page shows the arguments the engine will receive. A missing drafter can be downloaded or prepared from here. For Muse Glimmer, NemoChonk and DeepSeek you can download the image reader too. The reasoning level you choose is also passed to the coding program. The profile saved by Strata is never modified.

![Dashboard with the three steps on the left, and the memory used by the model next to the engine parameters](docs/img/en/dashboard.png)

### Browse the models each engine supports

The list at the top of the Dashboard follows the engine you chose. "Basalt models" has the models your version of Basalt can load, with the official packs and those of the profiles you follow. "Strata models" has the same list as the Strata app, because it is read from Strata itself. Every version shows whether it fits on your PC, how much there is to download and who published it. You can filter by author and keep only the ones you follow or only those that fit. For Strata you also see what each release added or removed. Tick a version and it appears in the model list and in the Map.

You can browse Strata's list before installing it. The launcher then offers to download the official Strata component that contains it, 65 MB from GitHub.

Models that are not in Strata's catalogue are tagged "Unofficial". If the author publishes them ready to use and gives the command that starts them, the launcher can download and start them with those parameters, which you can change. They can also use Qwen4's DFlash 2 drafter if it is already on the PC. [How it works](docs/guide.md#unofficial-strata-versions).

![Strata models, with the model families on the left and the versions of one family on the right, grouped by author](docs/img/en/catalog.png)

### Follow repositories on Hugging Face

"Repositories you follow", at the top of the Dashboard, lists the repositories of each profile with the original model, the engine that runs it and a link to its page. Tick the versions you are interested in and they appear in the model list and in the Map. A profile's Strata models are one click away, in "Strata models". Files that neither engine can use are listed separately with the reason.

![Repositories you follow, with the profiles on the left and the repositories of one profile on the right](docs/img/en/follow.png)

### See what fits in memory

The Map puts the Basalt and Strata models in one list, with the engine that runs each one and the graphics card memory, RAM and SSD it needs. It opens on the models you have on the PC and the versions you ticked. "All" adds the others, divided into those that fit, the slow ones and those that won't run. For models you have not run yet these are estimates. If you change a Strata model's parameters, the Map recalculates the memory of the selected model, as the Dashboard does.

![Map of the models, with a bar for each one split between graphics card, RAM and SSD](docs/img/en/map.png)

### Download models

Before a download you see the free space on each drive, now and afterwards, and you can change the folder. The window also lists what will be downloaded: the model and its drafter, the small model that makes it faster. A drafter may be inside the model file or come as a separate file, in which case its size is counted too. Interrupted downloads resume, and at the end the launcher checks each file and whether the drafter is there. Strata models are downloaded and checked by Strata's own installer. If you delete a model in the Strata app or from Windows Explorer, the launcher notices; when its files are still on the PC, it says how much space they take and lets you reuse or delete them.

If an open issue on GitHub or Hugging Face says that a model doesn't load, a warning appears before you download or start it.

![Download window with the model and its drafter, the folder and the free space on two drives before and after](docs/img/en/download.png)

### Test speed and answers

You choose one or more models, even from both engines, and which drafters, contexts and vision settings to compare. Models are tested one at a time. Each combination runs three speed rounds, and the full test adds 12 questions with known answers. The launcher then says how much each drafter adds on every text and which combination works best, and you can save it for the next start.

![Test window with the choice of models, drafters, contexts and vision, and the estimated time](docs/img/en/run-test.png)

While a test runs, the Test bench shows which model it is on, what it is measuring, the results so far and when it should finish. You can skip a model without stopping the others.

![Test in progress, with the queue of models on the left and the steps of the current one on the right](docs/img/en/progress.png)

### Compare models and engines

The Test bench opens with the Basalt and Strata models together: the ones on your PC and the ones you tested in the past, even if you deleted them. Each card has its engine's colour and shows the correct answers and speed.

![Test bench with one card per model, pink for Basalt and amber for Strata, and the models tested in the past below](docs/img/en/models.png)

Below the cards, one chart plots correct answers against speed for both engines. Each mark is a model with one drafter or without, and a line joins the marks of the same model, so you can see how much speed the drafter adds and whether the answers change. Basalt has filled marks and solid lines, Strata hollow marks and dashed lines. The green zone starts at 10 correct answers out of 12 and 100 tokens per second. The Dashboard has a smaller copy of this chart.

![Chart of accuracy and speed for all models, with one line per model and the target zone in green](docs/img/en/answers.png)

Click a mark to see only that model, with every combination of drafter, context and vision you tested. One more step down shows each test on its own. At both levels the table below has coloured bars for the correct answers and for the speed on each text.

![Detail of one model: the chart with one mark per drafter and context, and the table with coloured bars](docs/img/en/detail.png)

### Keep up with new versions

Once a week, or as often as you choose, the launcher looks for new models, new versions of Basalt, Strata and the launcher, and open issues. It never downloads or installs anything by itself. When an engine has an update, its button is marked, and a table shows what the release notes say about each model on your PC. The update starts only after you confirm.

![Notice of a Basalt update, with a table of what the release notes say about each model on the PC](docs/img/en/update.png)

The launcher's version is next to the title, and clicking it opens the release notes. When a new one is out, a notice appears with "Update the launcher": it updates, reopens and shows what changed.

The page is in English and Italian.

## Data and security

The server only listens on `127.0.0.1`, and every action needs a random code created at startup.

To update itself, the launcher downloads the installer only from this repository's releases, and runs it only if its SHA-256 matches the one GitHub publishes.

Settings, test history and logs are in the `data` folder, which Git ignores. With the installer the folder is `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata\app\data`, and uninstalling keeps it unless you choose to delete it. If you set the Strata API key in the launcher, Windows encrypts it and only your user on this PC can read it. To pass it to Codex, the launcher also writes it to `.codex\.env`, for OpenCode to `strata.key` next to `opencode.jsonc`, for Pi to `models.json` and for Claude Code to `claude-code.json` in the `data` folder. In all these files it is in plain text.

Next to `config.toml`, `.env` and the OpenCode and Pi files the launcher keeps a copy with the settings you had before using it. The name ends in `.backup-engine-launcher`. When you stop the model or close the window, those settings come back and whatever you changed in the meantime stays. Strata profiles are never changed: the engine starts from a copy.

## Code and tests

`launcher.py` has the server and the page's actions. `basalt.py` and `strata.py` describe the two engines, `release.py` finds and installs new versions of the launcher, `codex.py`, `opencode.py` and `terminal.py` (Pi and Claude Code) write the configuration of the harnesses, and `harness.py` finds them, opens them and closes Codex Desktop when needed. The page is in `web`, in plain HTML, CSS and JavaScript. The comments in the code are in Italian. The [specification](docs/specification.md) covers the rest.

This command runs all the tests, which use fake engines and temporary folders:

```powershell
py -3.15 -m unittest
```

The page tests need Node and are skipped without it.

This one creates the installer in `installer/dist`, with the version set in `release.py`. It needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) and downloads Python the first time:

```powershell
py -3.15 installer/build.py
```

## License

The launcher is released under the [MIT](LICENSE) license. Basalt, Strata, Codex, OpenCode, Pi, Claude Code and the models are not included and have their own licenses: check a model's license before you use it, especially for work. The installer includes Python, under its own license.

This is an independent project. It is not affiliated with or endorsed by the authors of Basalt, Strata, OpenCode and Pi, by OpenAI or by Anthropic.
