# User guide

English | [Italiano](guida.md)

The page links work on the PC where the launcher is running, if it is using port 47900.

| View | What it is for | Basalt | Strata |
|---|---|---|---|
| Dashboard | Choose a model and start it | [open](http://127.0.0.1:47900/#basalt//cruscotto) | [open](http://127.0.0.1:47900/#strata//cruscotto) |
| Map | See how much memory each model takes | [open](http://127.0.0.1:47900/#basalt//mappa) | [open](http://127.0.0.1:47900/#strata//mappa) |
| Test bench | Measure speed and correct answers | [open](http://127.0.0.1:47900/#basalt//banco) | [open](http://127.0.0.1:47900/#strata//banco) |

The [plain Dashboard link](http://127.0.0.1:47900/) opens on the running model. If you don't have the launcher yet, start from [Installation](#installation).

At the top you can see how much graphics card memory and RAM is used and free. "Refresh" rereads the files on the PC without using the Internet, and Ita / Eng switches the language. The number next to the title is the launcher's version: click it to read what's new.

## Installation

You need 64-bit Windows 11, an NVIDIA card and at least one engine. With an RTX 50 card you can use Basalt, Strata or both; with other NVIDIA cards, use Strata. If you are starting from scratch, Strata takes fewer steps.

### 1. Graphics card drivers

Download the current drivers from the [NVIDIA site](https://www.nvidia.com/drivers/). Basalt needs version 580 or later. This command shows the one you have:

```powershell
nvidia-smi
```

### 2. The engine

You can install the engines in any folder, on any drive: the launcher finds it, or you point to it yourself.

For Strata:

1. From the [releases page](https://github.com/niko1221/strata/releases/latest) download the file that ends in `windows-x64-setup.exe`, open it and choose the folder.
2. Open Strata once: on its first start it downloads the engine for your card.

For Basalt:

1. Install `uv`, then close PowerShell and open it again:

   ```powershell
   winget install --id astral-sh.uv --exact
   ```

2. From the [releases page](https://github.com/jesdga95/basalt/releases/latest) download the `windows-x64` archive and extract it wherever you like, on a drive with room for the models. Don't rename the `basalt-v…-windows-x64` folder you get: the launcher reads the version from its name.
3. Copy `cublas64_13.dll` and `cublasLt64_13.dll` into Basalt's `bin` folder, next to `basalt.exe`. The [Basalt requirements](https://github.com/jesdga95/basalt/blob/main/docs/platforms.md) say where to download them. Skip this step if CUDA 13 is already on your `PATH`.
4. Open PowerShell in the `basalt-v…-windows-x64` folder and set up the engine:

   ```powershell
   uv sync
   ```

5. Check that nothing is missing:

   ```powershell
   .\bin\basalt.exe doctor
   ```

You don't need any models yet: you download them from the launcher. Basalt's go in the `models` folder next to `basalt-v…-windows-x64`, unless you choose another one.

#### How the launcher finds the engines

When it opens, it looks for Strata where its installer registered it. It looks for Basalt in your user folder and on the fixed drives, up to three levels deep: `E:\Programs\AI\Basalt` is fine, for example. If it finds several copies of Basalt, it uses the one already set up with `uv sync`, then the newest.

If an engine is not found, its folder appears at the top of the page and you have three options:

- type the path, or paste it from the Windows "Copy as path" command;
- choose it with "Browse…";
- press "Search this PC", if you have just installed or moved it.

Once the engine is found, the same box is at the bottom of the page and you can change it. The launcher never replaces a folder you chose. If it found the engine itself and the drive is later disconnected, it waits for the drive to come back.

### 3. The launcher

1. Download `LLM-Launcher-…-windows-x64-setup.exe` from the [latest release](https://github.com/brianmai79/llm-launcher-for-basalt-and-strata/releases/latest) and open it.
2. If Windows says the publisher is unknown, choose "More info" and then "Run anyway". This happens because the installer is not signed.
3. Choose the language and the folder, then press "Install". You don't need administrator rights. If you change the folder, pick an empty one.
4. Read the "What this PC has" page. "Missing" marks what you need to fix, "Optional" what you can do without. The buttons download the item or open its instructions.

From then on you open the launcher from the desktop icon or the Start menu. If you don't want the icon, untick it during installation. To use the model in a coding program, install [Codex](https://openai.com/codex/), [OpenCode](https://opencode.ai/), [Pi](https://pi.dev) or [Claude Code](https://code.claude.com/docs) too. OpenCode must be version 2 or later.

If you would rather run it from the repository with Python, follow the [README](../README.md#from-the-repository).

### 4. Your first model

1. Open the launcher and wait until it has read the models.
2. Choose the engine and a model marked "Fits", then press "Download". The files are tens of GiB: the window shows how much space is left on each drive.
3. When the download is done, press "Start".

### Move from the repository to the installer

The installed copy starts with its own settings. To bring yours over, close the launcher and wait about half a minute for it to shut down. Then copy the repository's `data` folder into `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata\app`, replacing the one there.

### Uninstall

Open Windows Settings, then Apps and Installed apps, and uninstall "LLM Launcher for Basalt and Strata". It asks whether to delete the settings, the test history and the Strata API key as well; if you answer No, they stay for a new installation. Models and engines stay on the PC either way. The model started by the launcher is stopped, and Codex, OpenCode and Pi go back to the settings you had before.

## Start a model

The left column of the [Dashboard](http://127.0.0.1:47900/) has three steps:

1. Engine: Basalt or Strata, with the version you have installed.
2. Model: the ones on the PC come first, then the versions you ticked in "Repositories you follow". "Everything else" opens the rest. The list follows the engine you chose. If you have models for the other engine, a row says how many and switches to them.
3. Harness, the program that will use the model: Codex or OpenCode, as a desktop app or in the terminal, or Pi or Claude Code, which only run in the terminal. The launcher finds the ones you have, even if you install them while it is open, and lists the others under "Not found on this PC". It remembers your choice.

"Start" blinks green when everything is ready to go. Under the button is the list of what it will do: stop the running engine, load the model, align the configuration file, open the harness. Steps that are already done are left out. If it has to interrupt an engine or close Codex Desktop, the launcher asks first. It never closes OpenCode or anything running in the terminal.

While the model loads, the line on the left turns green one step at a time. At the end the button stays green and says "Started".

Use "Stop" to free the memory. Closing the launcher window does the same after about 10 seconds, so reloading the page does not stop anything. Requests still running are interrupted. If a download or a test is running, it finishes first; a model that is still loading is cancelled. Minimising the window changes nothing, and an engine started by another program stays on. The button is red while a model is loaded.

### Going back to your own account

When you press "Stop" or close the window, the launcher undoes what it wrote in Codex, OpenCode and Pi. The model you used before comes back, for example the one of your subscription, and any other change you made in those files stays. The next "Start" writes the local model again.

- Codex reads its settings when it starts. If it is open, close it and open it again.
- OpenCode reads the file again by itself: open a new session. The rule of "Local models only" is removed too.
- Pi loses only the provider added by the launcher.
- Claude Code needs nothing, because the launcher never writes in your settings.

If the PC turns off or the launcher is closed abruptly, the settings come back the next time you open it. If Codex was already set to a local model the first time you used the launcher, there is nothing earlier to bring back: the launcher removes its lines and Codex uses the default model of your account.

### See the speed live

Under "Model loaded", in the bar at the top of every section, there are two numbers in tokens per second. They come from the engine and refresh every second.

- "Reading" is the prefill: how fast the model reads the request before it starts to answer. It is an average for that request and leaves out text the engine already had in memory. A short request may finish before the number appears. With Basalt and `max-running` above 1, the number of the previous request can stay on screen if the page was closed while that request ran.
- "Writing" is how fast the answer is coming out right now, reasoning included. If the engine is answering several requests at once, it is their total, but Strata may show nothing while the newest one is still being read.

The dot and the line below show which of the two is happening. When the model is idle you see the averages of the last request it answered. The numbers are hidden during a test, which measures speed on its own.

## Choose a Basalt model

With Basalt selected, open "Basalt models" at the top of the Dashboard with "Show". It lists the models your version of Basalt can load. Pick one on the left to see its packs on the right, grouped by author: the official ones, wherever Basalt's authors publish them, and those of the profiles you follow. Ticked packs go into the model list and the Map, and you download them from there. A model with 0 has no published pack yet.

"Fits" and "Slow" are the launcher's own estimate, worked out from your graphics card and RAM.

## Choose a Strata model

With Strata selected, open "Strata models" at the top of the Dashboard with "Show". The list is the one in the Strata app: the launcher asks the version installed on your PC and reads it again when that version changes. Pick a family on the left to see its versions on the right, grouped by author, with the profiles you follow first. Ticked versions go into the model list and the Map, and you download them from there.

"Fits" and "Slow" are Strata's own verdicts, worked out from your graphics card and all of your RAM. The Strata app counts only the RAM that is free at that moment, so with a model loaded it can call "slow" a version that the launcher says fits. For a model already on your PC, the launcher uses the plan Strata saved when it installed it.

At the bottom, "What changed in" lists the versions added and removed by the latest release, and "All releases" shows the earlier ones. When a newer Strata is out, the list stays that of the installed version until you update, because that is the one that loads the models.

If you don't have Strata, press "Download the list (65 MB)". The launcher downloads Strata's official component from its GitHub releases, checks it against the published hash and keeps it in its `data` folder. It does not install Strata, which you still need to download and run a model. When a new version comes out, the launcher offers the new list and downloads it only if you press the button.

A file you added to Strata yourself is marked "your file". It still starts, but it is not in Strata's catalogue and an update may stop loading it.

## Follow profiles and repositories

Open "Repositories you follow" at the top of the Dashboard with "Show". Pick a profile on the left to see its repositories on the right: the arrow opens the versions, and the ones you tick go into the model list and the Map. A repository's name links to its page on Hugging Face.

To add one, type its name in "Follow a profile or a repository", for example `ukisai` or `ukisai/Swift-Qwen4-35B-A3B-GGUF`, or paste the link to its page. "Stop following" takes a profile's models off the lists, except the ones you have on the PC. The launcher keeps these choices to itself: nothing changes in your Hugging Face account.

Here you tick the Basalt versions. If a profile also publishes models from the Strata catalogue, "Show in Strata models" opens them there. Below are the profile's Strata files that are neither in the catalogue nor ready to start, so they can't be downloaded. If the launcher read the page, it says why. Following a profile does not change which models Strata supports.

At the bottom are the repositories the launcher can't install, with the reason for each one. The authors of the two engines' catalogues are always read and can't be removed.

## Change the parameters

The engine parameters are in the Dashboard, next to the memory the model needs. In the Test bench, open them with "Engine parameters". Purple values are defaults and white ones have been changed. Click a name to read what it does.

"Use defaults" resets everything to the engine's values. With Basalt there is also "Use recommended", with values chosen for a PC with a 16 GB card and 32 GB of RAM. With Strata, "Use my profile" goes back to the ones in Strata Desktop.

Changes apply from the next start. If the model is running, the page says "Parameters changed" and "Start" reloads it.

"Other settings", the purple bar under the two columns, holds every other parameter the engine accepts for that model. They are grouped by subject, and a closed group still shows how many settings it has and how many you changed. The names are the engine's own, so you can look them up in its documentation. When a setting has no effect with your other choices, it is disabled and the page says why: with the drafter off, for example, the drafter's settings are.

Some parameters are left out on purpose: the ones for several graphics cards, the network address, and the engines' diagnostics.

### Basalt models

The main choices are buttons:

- "Context": how much text the model keeps in mind. You can also type a number in "another value".
- "Cache format": smaller formats leave more memory free and lose some precision. The explanation says how much.
- "Drafter": Basalt keeps it inside the model file, so there is nothing to download. Qwen4 has two, DFlash 2 and MTP. The other models have one, named next to the title, and you turn it on or off.
- "Vision": with "When needed" the image reader uses the graphics card only while it looks at a picture. Models that can't read images don't have this choice.
- "Reasoning": the level used when a request doesn't ask for one. "Model" leaves it to the model. "Start" also passes the level you chose to the coding program.

### Strata models

You only see the choices the model has:

- "Context": how much text the model keeps in mind. Under it is the memory the cache takes.
- "Vision": off, on the processor, on the graphics card, or "Auto" to let Strata decide. If the profile has no image reader, "Download" puts it next to the model and checks it for Muse Glimmer, NemoChonk and DeepSeek. For Muse Glimmer the file is 1.9 GiB. Then turn vision on here. For the other models, add the reader from the Strata app.
- "Drafter": the ones the model has. If the file is missing, "Download" puts it next to the model and checks it. For Qwen4 models in GGUF format Strata prepares it, either from the model you already have ("Prepare") or after downloading the pieces. Once it is ready, turn it on here. If the page has no button, add the drafter from the Strata app. Qwen4 versions in the same folder share a single drafter, made for the last one installed. The launcher notices, and at the first start it has Strata prepare the drafter for the version you chose: about 0.6 GB next to the model, with no download. Deleting the model from the launcher removes that file too.
- "Reasoning": the levels change with the model family. "Start" also passes the level you chose to the coding program, if the model has a matching one.
- "Loop": only for Qwen4. The model goes over every word twice, so it is slower and answers better. While it is on, Strata keeps the drafter off.
- "Computer use": "Leave room" keeps some memory free for other programs. Only for Qwen4 and NemoChonk. If you set the reserved memory yourself, your number is used.

"Other settings" ends with the API key and "Free arguments", which go to Strata's engine as you write them. Address, port and keys can't be written there. For Qwen4 some drafter settings work only with MTP and others only with DFlash 2, because Strata removes the ones of the drafter that isn't in use.

The memory bars follow your choices, using Strata's own calculation. For Glimmer that calculation leaves out the context cache. The launcher adds it, so the total is an estimate. If the model doesn't fit with the parameters you chose, "Start" stops and says why.

"At the next start" lists what differs from the Strata profile and the arguments the engine will receive. For Qwen4 they can take about 15 seconds to appear. For Ling, Inkling and Hy4, Strata asks the engine whether it can use vision and a drafter. If that engine isn't installed yet, the list leaves those two out and the page says so.

The launcher starts a copy of the profile, so the one in the Strata app stays as it was.

## Check Codex

The "Configuration file" panel shows the path of `config.toml` and the model it points to. "Show the file" opens it in the page, with `***` in place of values that may contain a key. "Align Codex" only rewrites the lines needed for the running model.

Codex reads the file when it starts. If the page says "Needs reopening", Codex is still using the previous model.

Codex sends a reasoning level with every request, and Strata's engine follows it. If you change the level inside Codex, that one is used until the next "Start" or "Align Codex". With a model that has no level here, or with "Reasoning" on "Model" for Basalt, the file goes back to the level you had before.

## Check OpenCode

With OpenCode selected, the "Configuration file" panel shows `opencode.jsonc`, or `opencode.json` if that is the only one you have. The launcher writes the model, its engine and, if you had set a local model for conversation titles, that one too. Everything else in the file stays as it was, comments included. The model list inside the launcher's own providers, `basalt` and `strata`, is rewritten at every start: put models of your own under another provider.

OpenCode reads the file again by itself, so the launcher never closes it. If it was already open, start a new session to use the new model.

"Local models only" blocks OpenCode's own cloud models. Other services you have set up keep working. Untick it to use OpenCode's cloud models too.

After writing the file, the launcher asks OpenCode for its list of models. If the running model isn't there, the page says "OpenCode can't see the model" and OpenCode is not opened, because it could answer with another one.

If conversation titles are written by a cloud model you chose, the page warns you: that service receives the first request of every conversation.

OpenCode's instructions take about 11,000 tokens, more if you have many skills. Use a context of at least 32K.

## Check Pi

The launcher writes the running model into Pi's `models.json`, under a provider of its own called `basalt` or `strata`, and asks Pi for its list of models. Then it opens Pi in a new terminal window, telling it which model and reasoning level to use. Your `settings.json` and your default model stay as they were. If you already had a provider with one of those two names, its previous content is in `models.json.backup-engine-launcher`.

Pi's instructions take about 4,000 tokens without extensions. Use a context of at least 16K.

## Check Claude Code

The launcher writes a file of its own, `claude-code.json` in the `data` folder, and opens Claude Code in a new terminal window with that file. For that window it wins over your settings, which are not changed: every request goes to the local model, for all the roles Claude Code gives to its models. The other windows keep the model they had. Claude Code can still contact Anthropic, for example to look for updates.

Its instructions take about 16,000 tokens, more with extensions. Use a context of at least 64K.

## Pi and Claude Code in the terminal

The window opens in your user folder. To work on a project, go to its folder in the terminal and type the command shown in the "Configuration file" panel.

The page only follows the last window opened by the launcher. If you then change model or parameters, it says "Needs reopening", and "Start" opens a new window. Close the old one yourself.

## Download and delete

Choose a model that is not on the PC and press "Download". The window that opens lists what will be downloaded, shows free space on each drive before and after, and lets you change the folder. For Strata, the models in its catalogue are downloaded by Strata's own installer. Unofficial versions are described below.

Many models have a drafter, which makes them faster. The window says where it comes from:

- "already inside the file": there is nothing else to download. Basalt drafters are always like this.
- "downloaded with the model": it is a separate file. The window shows its size, or says that the total already includes it. If Strata has to prepare it, the window says so.
- "Without a drafter": the file doesn't have one, or Strata doesn't use it on your card.
- "Drafter not confirmed": the launcher can't tell before the download.

When the download ends, the message says whether the drafter is there. A model without its drafter still works, only more slowly.

The download only starts if it leaves at least 5 GiB free. If you interrupt it, it picks up where it stopped. When it finishes, the launcher checks that the file is intact. Strata may also prepare its own copy of the model, in the data folder chosen in its app.

If the engine or model repository has an open issue saying the model doesn't load, you see a warning before downloading or starting it.

"Delete from the PC" removes the files permanently. It lists the files and the space you get back, then asks you to confirm. If an engine or another program is using the files, the launcher says so and deletes nothing.

You can also delete a model in the Strata app or from Windows Explorer, and the launcher updates its list within a few seconds. Strata can remove a model and keep its files. In that case the launcher no longer counts it as installed, tells you how many GiB are still on the PC and offers "Install again" or "Download what's missing", which reuse those files, and "Delete the leftover files". "Resume the download" appears only if a download stopped partway through a file. Basalt has no delete command: a model is gone when its `.basalt` file is.

### Unofficial Strata versions

Some authors publish models that are already converted for Strata but are not in its catalogue. If the repository contains the converted `pack` folder and its page gives the command that starts it, the launcher lists the model with the tag "Unofficial" and lets you download it. This currently works only for models based on Qwen4-35B-A3B, and you need Strata with its Qwen4 engine, which comes with the first Qwen4 model you install from the catalogue.

Before downloading, the window shows where each file comes from:

- the model, from the author's repository;
- the tokenizer and the chat template, from the model it is based on;
- the n-gram table and the image reader, which are reused if another Qwen4 on this PC has them and downloaded otherwise.

The window also shows the parameters taken from the author's command and the parts the launcher does not use. The command itself is never run: the launcher reads only the parameters it knows. The window also lists what the launcher adds when the command leaves it out: a 128K context, an int8 context cache, and `--spec 2` and `--expert-profile`, which the engine needs in order to start. After the download you can change the context, cache, vision and the other parameters as with any other model. These repositories don't include a drafter, but models based on Qwen4-35B-A3B can use its DFlash 2. If the file is already on the PC, for example because another Qwen4 uses it, you can choose it under "Drafter", which starts at "off".

The launcher keeps its own profile for these models and does not change Strata's, so they don't show up in the Strata app. "Delete from the PC" removes the profile and the downloaded files, except those another model needs. Strata doesn't support these versions: they may not load, or may stop loading after an update.

## Measure a model

Press "Test…" in the Dashboard or the Test bench, then choose models, drafters, contexts and vision. You can tick several models, even from both engines: they are tested one at a time, each with the drafters it has. The drafter suggests words ahead and the model confirms them, which changes the speed but not the answers. With Strata you see only the drafters the model already has, because Strata starts without one when the file is missing. To get a missing drafter, press "Download" or "Prepare" in the model's parameters, in the Dashboard. Before starting you see the number of combinations and the estimated time, for each model and in total.

Each combination runs 3 speed rounds. The full test adds 12 questions with known answers; "Model comparison only" just measures speed on three texts shared by all models. If you cancel, finished combinations stay saved. The test asks before stopping a running engine, and leaves it off at the end.

When the test starts, the page moves to the Test bench and shows its progress at the top. On the left are the models with the result of each combination. On the right is the one being tested, with its current step: loading, speed, questions, comparison texts. The finish time is an estimate based on earlier tests. "Skip this model" goes on to the next one, and "Cancel" stops everything. The results stay there until you press "Close".

### Read the results

In the Dashboard, the bar of correct answers has three colours:

| Correct answers out of 12 | Colour | Verdict |
|---|---|---|
| 11 or 12 | green | Reliable |
| 8 to 10 | orange | Some mistakes |
| 7 or fewer | red | Wrong too often |

With 12 questions, a difference of one may be down to chance.

The Test bench starts with the models of both engines. The colour of a card, pink for Basalt and amber for Strata, matches the borders in the charts. "On the PC and tested" also keeps the models you deleted, under "Tested in the past"; "All" adds the ones you never tested. Click a card to see its results below. If a model is no longer in any list, only its test results are left.

"Accuracy and speed" puts every tested model on one chart. Each mark is the average of a model's tests with the same drafter, its shape shows which drafter, and a line joins the marks of the same model. Basalt is pink, with filled marks and a solid line; Strata is amber, with hollow marks and a dashed line. The target zone starts at 10 answers out of 12 and 100 tokens per second. Hover over a mark for the exact numbers, how many tests it covers and the date of the latest one. If the selected model isn't on the chart yet, a line above it says so and offers to test it.

The "Detail" buttons go down one level at a time:

- "All models" leaves out the tests with vision on. Click a mark to open its model.
- "Only this one" shows the selected model, with one mark for each combination of drafter, context and vision.
- "Every test" shows its tests one by one, with the same numbers on the chart and in the table, which adds the date and the power limit.

"Text" and "Context" filter all three levels, "Engine" only the first. In the last two levels the table under the chart has bars. The bar for correct answers has 12 segments: green for 11 or 12, orange from 8 to 10, red below 8. The speed bars share one scale, so you can compare the three texts. A full test measures the answers once per context and uses them for the other drafters too. If only the speed was tested, the answers are the average of the model's other tests. In both cases the bar is dimmed and the table says where the answers come from. The Dashboard has a smaller copy of the first level, which always uses the average of the three texts and all contexts.

In "All models" the selected model is larger and has white labels.

The table of combinations says which one works best. "Use this combination" saves it for the next start. If the rounds of two drafters overlap, the launcher makes no recommendation.

Below the table you can read how much each drafter adds on every text tested. The gain depends on how predictable the text is: with Muse Glimmer, one test gave +29% on code and +2% on conversation. The three shared texts are written at temperature 0, where Muse Glimmer's engine already speeds up repeated passages without a drafter, so the gap looks smaller.

At the bottom of the view, "Measure the drive" reads the speed of the SSD the model is on.

## News and updates

Every week the launcher checks the models published by the engine authors and by the profiles you follow, the Basalt and Strata catalogues and versions, new versions of the launcher, and the open issues in the engine and model repositories. You can change how often with "Check automatically" at the bottom of the page, or run it now with "Check for updates". "What changed" lists the differences.

If you already follow profiles or organizations on Hugging Face, you don't have to add them one by one. To see their models and your likes, write your Hugging Face user name in "Hugging Face user", next to that setting. Any you follow or unfollow on Hugging Face are updated at the next check for updates. The launcher only reads your public profile and needs no password or key. If you leave it empty, you see the models of the engine authors and of the profiles you added yourself.

The launcher never downloads or updates anything by itself. When a new engine version is out, a yellow notice appears with an "Update" button that asks you to confirm. The Basalt or Strata button is marked too, and turns green once the update is done. A new version of Basalt is only used if it passes the checks, and the old one stays on the drive.

### What an engine update changes

The yellow notice has a table with one row for each model family on your PC.

- "From the notes" lists the release note titles that name that model. They are the authors' own words, and up to three are shown. Titles about AMD, Intel or Apple hardware, or about Linux and Mac, are left out.
- "Not in the launcher yet" lists Basalt parameters that the new version adds for that model and that you can't set from the launcher. Strata only describes its parameters and files once it is installed, so this column is missing for Strata.
- A line with an exclamation mark reports something that stops working, such as a model dropped from Basalt. Warnings that name no model are only counted here; the text is in the notes.

"Read the notes" opens the points of every version you would be installing, with a link to the full text on GitHub. Points about other hardware or systems are grey.

The launcher matches notes and models by name. A change that doesn't name your model isn't in its row, so read the notes if you rely on something specific. If the notes can't be read, the notice shows the versions and you can still update.

### Update the launcher

When a new version of the launcher is out, a yellow notice appears. "What's new" shows the changes, including those of any versions you skipped. "Update the launcher" starts right away: it downloads the new version, closes the launcher and reopens it in the same window. Running engines stay on, and the notes appear once after it reopens.

The button is off during a download or a test. If the launcher folder came from neither the installer nor Git, you get a link to the download page instead.

## Troubleshooting

| What you see | What to do |
|---|---|
| The links in this guide don't open | Start the launcher. If port 47900 was taken, use the address of its window. |
| Codex uses another model | Press "Align Codex", then close and reopen Codex. |
| OpenCode uses another model | Press "Align OpenCode", then start a new session. |
| Pi or Claude Code uses another model | Press "Start" and use the new window. Windows you opened yourself don't change. |
| A harness can't be selected | It isn't on this PC, or the launcher can't find its command. Install it, or update OpenCode to version 2: the button turns on by itself. |
| "Start" is disabled | The reason is written below it: the model has to be downloaded, is too big for the PC, or needs a newer engine. |
| The model doesn't load | Open "Details" in the job panel. The full log is in `data\basalt.log` or `data\strata.log`. |
| The installer says the launcher is still working | Wait for the download or test to finish, or cancel it in the launcher window, then run the installer again. |
| "Update" for Basalt fails because `uv` is missing | Install `uv` from the last page of the installer, or with `winget install --id astral-sh.uv --exact`. Then close the launcher window and reopen it after about half a minute, once it has shut down. |
| The launcher can't find Basalt or Strata | Enter its folder at the top of the page. See [How the launcher finds the engines](#how-the-launcher-finds-the-engines). |
| No Basalt models in the list | Check "Basalt folder" at the bottom of the page. |
