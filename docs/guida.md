# Guida per l'uso

[English](guide.md) | Italiano

I link alla pagina funzionano sul PC dove il launcher è acceso, se usa la porta 47900.

| Vista | A cosa serve | Basalt | Strata |
|---|---|---|---|
| Cruscotto | Scegliere un modello e avviarlo | [apri](http://127.0.0.1:47900/#basalt//cruscotto) | [apri](http://127.0.0.1:47900/#strata//cruscotto) |
| Mappa | Vedere quanta memoria occupa ogni modello | [apri](http://127.0.0.1:47900/#basalt//mappa) | [apri](http://127.0.0.1:47900/#strata//mappa) |
| Banco prova | Misurare velocità e risposte giuste | [apri](http://127.0.0.1:47900/#basalt//banco) | [apri](http://127.0.0.1:47900/#strata//banco) |

Il [Cruscotto senza altre indicazioni](http://127.0.0.1:47900/) si apre sul modello acceso. Se non hai ancora il launcher, comincia da [Installare](#installare).

In alto trovi la memoria usata e libera di scheda video e RAM, «Aggiorna», che rilegge i file sul PC senza usare Internet, e il selettore Ita / Eng. Il numero accanto al titolo è la versione del launcher: un clic apre le novità.

## Installare

Servono Windows 11 a 64 bit, una scheda NVIDIA e almeno un motore. Con una scheda RTX 50 puoi usare Basalt, Strata o entrambi; con le altre schede NVIDIA, Strata. Se parti da zero, Strata richiede meno passaggi.

### 1. I driver della scheda

Scarica i driver aggiornati dal [sito NVIDIA](https://www.nvidia.com/drivers/). Basalt richiede la versione 580 o successiva. Questo comando mostra quella che hai:

```powershell
nvidia-smi
```

### 2. Il motore

Puoi installare i motori nella cartella che preferisci, su qualsiasi disco: la trova il launcher, o gliela indichi tu.

Per Strata:

1. Dalla [pagina delle versioni](https://github.com/niko1221/strata/releases/latest) scarica il file che finisce in `windows-x64-setup.exe`, aprilo e scegli la cartella.
2. Apri Strata una volta: al primo avvio scarica il motore adatto alla tua scheda.

Per Basalt:

1. Installa `uv`, poi chiudi e riapri PowerShell:

   ```powershell
   winget install --id astral-sh.uv --exact
   ```

2. Dalla [pagina delle versioni](https://github.com/jesdga95/basalt/releases/latest) scarica l'archivio `windows-x64` ed estrailo dove vuoi, su un disco con spazio per i modelli. Non rinominare la cartella `basalt-v…-windows-x64` che ne esce: il launcher legge la versione dal nome.
3. Copia `cublas64_13.dll` e `cublasLt64_13.dll` nella cartella `bin` di Basalt, accanto a `basalt.exe`. I [requisiti di Basalt](https://github.com/jesdga95/basalt/blob/main/docs/platforms.md) dicono da dove scaricarle. Se hai già CUDA 13 nel `PATH`, salta questo passo.
4. Apri PowerShell nella cartella `basalt-v…-windows-x64` e prepara il motore:

   ```powershell
   uv sync
   ```

5. Controlla che non manchi niente:

   ```powershell
   .\bin\basalt.exe doctor
   ```

I modelli non servono ancora: si scaricano dal launcher. Quelli di Basalt vanno nella cartella `models` accanto a `basalt-v…-windows-x64`, se non ne scegli un'altra.

#### Come il launcher trova i motori

All'avvio cerca Strata dove l'ha registrato il suo installer. Cerca Basalt nelle cartelle dell'utente e dei dischi fissi, fino a tre livelli: per esempio `E:\Programmi\IA\Basalt` va bene. Se trova più copie di Basalt, usa quella già preparata con `uv sync`, poi la più recente.

Se un motore non si trova, in alto nella pagina compare la sua cartella con tre possibilità:

- scrivere il percorso, anche incollato con «Copia come percorso» di Windows;
- sceglierlo con «Sfoglia…»;
- premere «Cerca in questo PC», se l'hai appena installato o spostato.

Quando il motore è a posto, la stessa casella sta in fondo alla pagina e puoi cambiarla. Il launcher non sostituisce mai una cartella che hai scelto tu. Se il motore l'ha trovato lui e poi il disco è scollegato, aspetta che torni.

### 3. Il launcher

1. Scarica `LLM-Launcher-…-windows-x64-setup.exe` dall'[ultima versione](https://github.com/brianmai79/llm-launcher-for-basalt-and-strata/releases/latest) e aprilo.
2. Se Windows avvisa che l'autore è sconosciuto, scegli «Ulteriori informazioni» e poi «Esegui comunque». Succede perché l'installer non è firmato.
3. Scegli la lingua e la cartella, poi premi «Installa». Non servono i permessi di amministratore. Se cambi cartella, scegline una vuota.
4. Leggi la pagina «Cosa c'è su questo PC». «Manca» indica quello che va sistemato, «Facoltativo» quello di cui puoi fare a meno. I tasti scaricano la voce o aprono le istruzioni.

Da lì in poi il launcher si apre dall'icona sul desktop o dal menu Start. Se non vuoi l'icona, togli la spunta durante l'installazione. Per usare il modello in un programma di coding, installa anche [Codex](https://openai.com/codex/), [OpenCode](https://opencode.ai/), [Pi](https://pi.dev) o [Claude Code](https://code.claude.com/docs). OpenCode deve essere alla versione 2 o successiva.

Se preferisci avviarlo dal repository con Python, segui il [README](../README.it.md#dal-repository).

### 4. Il primo modello

1. Apri il launcher e aspetta che finisca di leggere i modelli.
2. Scegli il motore e un modello con «Entra», poi premi «Scarica». I file pesano decine di GiB: la finestra mostra quanto spazio resta su ogni disco.
3. A download finito premi «Avvia».

### Passare dal repository all'installer

La copia installata parte con impostazioni sue. Per portarci le tue, chiudi il launcher e aspetta circa mezzo minuto che si spenga. Poi copia la cartella `data` del repository in `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata\app`, al posto di quella che c'è.

### Disinstallare

Apri Impostazioni di Windows, poi App e App installate, e disinstalla «LLM Launcher for Basalt and Strata». Ti chiede se cancellare anche impostazioni, storico delle prove e chiave API di Strata; se rispondi No restano per una nuova installazione. Modelli e motori restano sul PC in ogni caso. Il modello avviato dal launcher si spegne, e Codex, OpenCode e Pi tornano alle impostazioni che avevi prima.

## Avviare un modello

Nel [Cruscotto](http://127.0.0.1:47900/) la colonna a sinistra ha tre passi:

1. Motore: Basalt o Strata, con la versione che hai installato.
2. Modello: prima quelli sul PC, poi le versioni spuntate in «Repository che segui». «Tutto il resto» apre gli altri. L'elenco segue il motore scelto. Se hai modelli per l'altro motore, una riga dice quanti sono e ti ci porta.
3. Harness, cioè il programma che userà il modello: Codex o OpenCode, come app o nel terminale, oppure Pi o Claude Code, che stanno solo nel terminale. Il launcher trova quelli che hai, anche se li installi mentre è aperto, ed elenca gli altri in «Non trovati su questo PC». Ricorda la tua scelta.

Quando si può partire, «Avvia» lampeggia in verde. Sotto al tasto c'è l'elenco di quello che farà: spegnere il motore acceso, caricare il modello, allineare il file di configurazione, aprire l'harness. I passi già fatti non compaiono. Se deve interrompere un motore o chiudere Codex Desktop, il launcher chiede conferma. OpenCode e i programmi nel terminale non li chiude mai.

Durante il caricamento la linea a sinistra diventa verde un passo alla volta. Alla fine il tasto resta verde e dice «Avviato».

Per liberare la memoria usa «Spegni». Chiudere la finestra del launcher fa lo stesso dopo circa 10 secondi, quindi ricaricare la pagina non spegne niente. Le richieste in corso si interrompono. Se c'è un download o una prova, prima finisce; un modello che si sta ancora caricando si annulla. Ridurre la finestra a icona non cambia nulla, e un motore avviato da un altro programma resta acceso. Il pulsante è rosso quando un modello è caricato.

### Tornare al tuo account

Quando premi «Spegni» o chiudi la finestra, il launcher annulla ciò che ha scritto in Codex, OpenCode e Pi. Torna il modello che usavi prima, per esempio quello del tuo abbonamento, e ogni altra modifica che hai fatto in quei file resta. Il prossimo «Avvia» scrive di nuovo il modello locale.

- Codex legge le impostazioni quando parte. Se è aperto, chiudilo e riaprilo.
- OpenCode rilegge il file da solo: apri una sessione nuova. Se ne va anche la regola di «Solo modelli locali».
- Pi perde solo il fornitore aggiunto dal launcher.
- Per Claude Code non serve niente, perché il launcher non scrive mai nelle tue impostazioni.

Se il PC si spegne o il launcher si chiude di colpo, le impostazioni tornano alla prossima apertura. Se la prima volta che hai usato il launcher Codex indicava già un modello locale, non c'è niente di precedente da rimettere: il launcher toglie le sue righe e Codex usa il modello predefinito del tuo account.

### Vedere la velocità dal vivo

Sotto «Modello caricato», nella barra in alto di ogni sezione, ci sono due numeri in token al secondo. Arrivano dal motore e si aggiornano ogni secondo.

- «Lettura» è il prefill: quanto in fretta il modello legge la richiesta prima di rispondere. È la media di quella richiesta e non conta il testo che il motore aveva già in memoria. Una richiesta corta può finire prima che il numero compaia. Con Basalt e `max-running` oltre 1 può restare il numero della richiesta precedente, se durante quella la pagina era chiusa.
- «Scrittura» è la velocità con cui sta uscendo la risposta, ragionamento compreso. Se il motore risponde a più richieste insieme, è la somma; Strata però può non dare il numero mentre legge la più recente.

Il pallino e la riga sotto indicano quale delle due è in corso. A riposo vedi le medie dell'ultima richiesta a cui ha risposto. Durante una prova i numeri non si vedono, perché la prova misura la velocità per conto suo.

## Scegliere un modello per Basalt

Con Basalt selezionato, apri «Modelli di Basalt», in alto nel Cruscotto, con «Mostra». Ci sono i modelli che la tua versione di Basalt sa caricare. Scegline uno a sinistra per vedere a destra i suoi pacchetti, divisi per autore: quelli ufficiali, ovunque gli autori di Basalt li pubblichino, e quelli dei profili che segui. I pacchetti spuntati vanno nell'elenco dei modelli e nella Mappa, e da lì si scaricano. Un modello con 0 non ha ancora un pacchetto pubblicato.

«Entra» e «Lento» sono una stima del launcher, calcolata sulla tua scheda video e sulla RAM.

## Scegliere un modello per Strata

Con Strata selezionata, apri «Modelli di Strata», in alto nel Cruscotto, con «Mostra». L'elenco è quello dell'app di Strata: il launcher lo chiede alla versione installata sul PC e lo rilegge quando questa cambia. Scegli una famiglia a sinistra per vedere a destra le sue versioni, divise per autore, con i profili che segui per primi. Le versioni spuntate vanno nell'elenco dei modelli e nella Mappa, e da lì si scaricano.

«Entra» e «Lento» sono giudizi di Strata, calcolati sulla tua scheda video e su tutta la RAM. L'app di Strata conta solo la RAM libera in quel momento, quindi con un modello caricato può dare per lenta una versione che per il launcher entra. Per un modello già sul PC il launcher usa il piano che Strata ha salvato quando l'ha installato.

In fondo, «Cosa è cambiato nella» elenca le versioni aggiunte e tolte dall'ultima release, e «Tutte le release» mostra anche le precedenti. Quando esce una Strata più recente l'elenco resta quello della versione installata finché non la aggiorni, perché è quella che carica i modelli.

Se non hai Strata, premi «Scarica l'elenco (65 MB)». Il launcher scarica il componente ufficiale dalle release di Strata su GitHub, lo controlla con l'impronta pubblicata e lo tiene nella sua cartella `data`. Non installa Strata, che serve comunque per scaricare e avviare un modello. Quando esce una versione nuova il launcher propone l'elenco nuovo, e lo scarica solo se premi il tasto.

Un file che hai aggiunto tu a Strata è segnato «tuo file». Si avvia ancora, ma non è nel catalogo di Strata e un aggiornamento potrebbe smettere di caricarlo.

## Seguire profili e repository

Apri «Repository che segui», in alto nel Cruscotto, con «Mostra». Scegli un profilo a sinistra per vedere a destra i suoi repository: la freccia apre le versioni, e quelle che spunti vanno nell'elenco dei modelli e nella Mappa. Il nome di un repository porta alla sua pagina su Hugging Face.

Per aggiungerne uno scrivi il nome in «Segui un profilo o un repository», per esempio `ukisai` o `ukisai/Swift-Qwen4-35B-A3B-GGUF`, oppure incolla il link alla sua pagina. «Smetti di seguire» toglie dagli elenchi i modelli di quel profilo, tranne quelli che hai sul PC. Sono scelte che restano nel launcher: nel tuo account Hugging Face non cambia niente.

Qui si spuntano le versioni per Basalt. Se un profilo pubblica anche modelli del catalogo di Strata, «Mostra in «Modelli di Strata»» li apre lì. Più in basso ci sono i suoi file per Strata che non sono nel catalogo né pronti da avviare, e che quindi non si possono scaricare. Se il launcher ha letto la pagina, dice il motivo. Seguire un profilo non cambia i modelli che Strata supporta.

In fondo ci sono i repository che il launcher non sa installare, con il motivo di ognuno. Gli autori dei cataloghi dei due motori si leggono sempre e non si possono togliere.

## Cambiare i parametri

I parametri del motore sono nel Cruscotto, accanto alla memoria che serve al modello. Nel Banco prova si aprono con «Parametri del motore». Un valore viola è il default, uno bianco è stato cambiato; un clic sul nome mostra la spiegazione.

«Usa i default» riporta tutto ai valori del motore. Con Basalt c'è anche «Usa i consigliati», con valori scelti per un PC con scheda da 16 GB e 32 GB di RAM; con Strata, «Usa il mio profilo» riprende quelli di Strata Desktop.

Le modifiche valgono dal prossimo avvio. Se il modello è acceso, la pagina scrive «Parametri cambiati» e «Avvia» lo ricarica.

In «Altre impostazioni», la barra viola sotto le due colonne, ci sono tutti gli altri parametri che il motore accetta per quel modello. Sono divisi per argomento, e un gruppo chiuso dice comunque quante voci ha e quante ne hai cambiate. I nomi sono quelli del motore, così li ritrovi nella sua documentazione. Se una voce non ha effetto con le altre scelte è disattivata, e la pagina dice perché: succede per esempio a quelle del drafter quando il drafter è spento.

Alcuni parametri mancano di proposito: quelli per più schede video, l'indirizzo di rete e la diagnostica dei motori.

### Modelli di Basalt

Le scelte principali sono pulsanti:

- «Contesto»: quanto testo il modello tiene a mente. Puoi anche scrivere un numero in «un altro valore».
- «Formato della cache»: i formati più piccoli lasciano libera più memoria e perdono un po' di precisione. Quanta, lo dice la spiegazione.
- «Drafter»: in Basalt è dentro il file del modello, quindi non c'è niente da scaricare. Qwen4 ne ha due, DFlash 2 e MTP. Gli altri modelli ne hanno uno, scritto accanto al titolo, che accendi o spegni.
- «Visione»: con «Quando serve» il lettore di immagini usa la scheda solo mentre guarda una figura. I modelli che non leggono immagini non hanno questa scelta.
- «Ragionamento»: il livello usato quando la richiesta non ne chiede uno. «Modello» lascia decidere al modello. «Avvia» passa il livello scelto anche al programma di coding.

### Modelli di Strata

Vedi solo le scelte che il modello ha:

- «Contesto»: quanto testo il modello tiene a mente. Sotto c'è la memoria che occupa la cache.
- «Visione»: spenta, sul processore, sulla scheda, oppure «Auto» per far decidere a Strata. Se il profilo non ha il lettore di immagini, per Muse Glimmer, NemoChonk e DeepSeek «Scarica» lo mette accanto al modello e lo controlla. Per Muse Glimmer il file è di 1,9 GiB. Poi accendi la visione qui. Per gli altri modelli il lettore si aggiunge dall'app di Strata.
- «Drafter»: quelli che il modello ha. Se il file manca, «Scarica» lo mette accanto al modello e lo controlla. Per i Qwen4 in formato GGUF lo prepara Strata: a volte dal modello che hai già, con «Prepara», a volte dopo aver scaricato i pezzi. Quando è pronto lo accendi qui. Se la pagina non ha il pulsante, il drafter si aggiunge dall'app di Strata. Più versioni di Qwen4 nella stessa cartella si dividono un solo drafter, quello dell'ultima installata. Il launcher se ne accorge e, al primo avvio, fa preparare a Strata quello della versione che hai scelto: circa 0,6 GB accanto al modello, senza download. Se elimini il modello dal launcher, sparisce anche quello.
- «Ragionamento»: i livelli cambiano con la famiglia del modello. «Avvia» passa il livello scelto anche al programma di coding, se il modello ne ha uno equivalente.
- «Loop»: solo per Qwen4. Il modello rilegge ogni parola due volte, quindi va più piano e risponde meglio. Finché è acceso, Strata tiene spento il drafter.
- «Uso del computer»: «Lascia spazio» tiene libera un po' di memoria per gli altri programmi. Solo per Qwen4 e NemoChonk. Se la memoria riservata l'hai scritta tu, vale il tuo numero.

In fondo ad «Altre impostazioni» ci sono la chiave API e gli «Argomenti liberi», che arrivano al motore di Strata come li scrivi. Indirizzo, porta e chiavi lì non si possono scrivere. Per Qwen4 alcune voci del drafter valgono solo con MTP e altre solo con DFlash 2, perché Strata toglie quelle del drafter che non è in uso.

Le barre della memoria seguono le tue scelte con il conto di Strata. Per Glimmer quel conto non comprende la cache del contesto: la aggiunge il launcher, quindi il totale è una stima. Se con i parametri scelti il modello non entra, «Avvia» si ferma e dice perché.

«Al prossimo avvio» elenca le differenze dal profilo di Strata e gli argomenti che il motore riceverà. Per Qwen4 possono volerci circa 15 secondi. Per Ling, Inkling e Hy4 Strata chiede al motore se sa usare visione e drafter: se quel motore non è ancora installato le due voci mancano dall'elenco, e la pagina lo scrive.

Il launcher avvia una copia del profilo: quello dell'app di Strata resta com'era.

## Controllare Codex

Il riquadro «File di configurazione» mostra il percorso di `config.toml` e il modello che indica. «Mostra il file» lo apre nella pagina, con `***` al posto dei valori che possono contenere una chiave. «Allinea Codex» riscrive solo le righe che servono al modello acceso.

Codex legge il file quando parte. Se la pagina dice «Da riaprire», sta ancora usando il modello di prima.

Codex manda un livello di ragionamento con ogni richiesta, e il motore di Strata segue quello. Se lo cambi dentro Codex, vale il livello di Codex fino al prossimo «Avvia» o «Allinea Codex». Con un modello che qui non ha un livello, o con «Ragionamento» su «Modello» per Basalt, nel file torna quello che avevi prima.

## Controllare OpenCode

Con OpenCode selezionato, il riquadro «File di configurazione» mostra `opencode.jsonc`, oppure `opencode.json` se hai solo quello. Il launcher scrive il modello, il suo motore e, se avevi scelto un modello locale per i titoli delle conversazioni, anche quello. Il resto del file rimane com'era, commenti compresi. L'elenco dei modelli dentro i fornitori del launcher, `basalt` e `strata`, viene riscritto a ogni avvio: i modelli che aggiungi tu mettili sotto un altro fornitore.

OpenCode rilegge il file da solo, quindi il launcher non lo chiude mai. Se era già aperto, inizia una sessione nuova per usare il modello appena caricato.

«Solo modelli locali» blocca i modelli cloud di OpenCode. Gli altri servizi che hai configurato continuano a funzionare. Togli la spunta se vuoi usare anche i modelli cloud di OpenCode.

Dopo aver scritto il file, il launcher chiede a OpenCode l'elenco dei modelli. Se quello acceso non c'è, la pagina dice «OpenCode non vede il modello» e OpenCode non viene aperto, perché potrebbe rispondere con un altro.

Se i titoli delle conversazioni li scrive un modello cloud che hai scelto tu, la pagina avvisa: quel servizio riceve la prima richiesta di ogni conversazione.

Le istruzioni di OpenCode occupano circa 11.000 token, di più se hai molte skill. Usa un contesto di almeno 32K.

## Controllare Pi

Il launcher scrive il modello acceso nel `models.json` di Pi, sotto un fornitore suo che si chiama `basalt` o `strata`, e chiede a Pi l'elenco dei modelli. Poi apre Pi in una nuova finestra del terminale, indicandogli modello e livello di ragionamento. Il tuo `settings.json` e il modello predefinito restano com'erano. Se avevi già un fornitore con uno di quei due nomi, il contenuto di prima è in `models.json.backup-engine-launcher`.

Le istruzioni di Pi occupano circa 4.000 token senza estensioni. Usa un contesto di almeno 16K.

## Controllare Claude Code

Il launcher scrive un file suo, `claude-code.json` nella cartella `data`, e apre Claude Code con quel file in una nuova finestra del terminale. In quella finestra vince sulle tue impostazioni, che non vengono modificate: ogni richiesta va al modello locale, per tutti i ruoli che Claude Code dà ai suoi modelli. Le altre finestre tengono il modello che avevano. Claude Code può comunque contattare Anthropic, per esempio per cercare aggiornamenti.

Le sue istruzioni occupano circa 16.000 token, di più con le estensioni. Usa un contesto di almeno 64K.

## Pi e Claude Code nel terminale

La finestra si apre nella tua cartella utente. Per lavorare su un progetto, vai nella sua cartella con il terminale e scrivi il comando mostrato nel riquadro «File di configurazione».

La pagina segue solo l'ultima finestra aperta dal launcher. Se poi cambi modello o parametri dice «Da riaprire», e «Avvia» apre una finestra nuova. Quella vecchia chiudila tu.

## Scaricare ed eliminare

Scegli un modello che non è sul PC e premi «Scarica». La finestra che si apre elenca cosa scarica, mostra i dischi con lo spazio libero prima e dopo, e ti lascia cambiare cartella. Per Strata, i modelli del suo catalogo li scarica il suo programma di installazione. Le versioni non ufficiali sono spiegate qui sotto.

Molti modelli hanno un drafter, che li rende più veloci. La finestra dice da dove arriva:

- «già dentro il file»: non c'è altro da scaricare. I drafter di Basalt sono sempre così.
- «scaricato insieme al modello»: è un file a parte. La finestra ne scrive il peso, oppure dice che è già compreso nel totale. Se Strata deve prepararlo, la finestra lo scrive.
- «Senza drafter»: il file non ne ha uno, oppure Strata non lo usa sulla tua scheda.
- «Drafter da verificare»: prima del download non si può sapere.

Alla fine del download il messaggio dice se il drafter c'è. Senza, il modello funziona lo stesso ma va più piano.

Il download parte solo se dopo restano almeno 5 GiB liberi. Se lo interrompi, riprende da dove era arrivato. Alla fine il launcher verifica che il file sia integro. Strata può preparare anche una copia del modello, nella cartella dei dati scelta nella sua app.

Se nei repository del motore o del modello c'è una segnalazione aperta che dice che non si carica, compare un avviso prima di scaricare o avviare.

«Elimina dal PC» cancella i file per sempre. Prima elenca i file e lo spazio che si libera, e chiede conferma. Se un motore o un altro programma sta usando i file, il launcher lo dice e non elimina niente.

Puoi eliminare un modello anche dall'app di Strata o da Esplora file: il launcher aggiorna l'elenco in pochi secondi. Strata può togliere un modello e tenere i suoi file. In quel caso il launcher non lo conta più tra gli installati, dice quanti GiB sono ancora sul PC e propone «Installa di nuovo» o «Scarica ciò che manca», che riusano quei file, e «Elimina i file rimasti». «Riprendi il download» compare solo se un download si è fermato a metà di un file. Basalt non ha un comando per eliminare: un modello non c'è più quando non c'è più il suo file `.basalt`.

### Versioni di Strata non ufficiali

Alcuni autori pubblicano modelli già convertiti per Strata che non sono nel suo catalogo. Se il repository contiene la cartella `pack` già convertita e la pagina dà il comando per avviarlo, il launcher mette il modello in elenco con l'etichetta «Non ufficiale» e lo lascia scaricare. Per ora vale solo per i modelli nati da Qwen4-35B-A3B. Serve Strata con il suo motore per Qwen4, che arriva con il primo modello Qwen4 installato dal catalogo.

Prima del download la finestra mostra da dove arriva ogni file:

- il modello, dal repository dell'autore;
- il tokenizer e il modello di chat, dal modello da cui nasce;
- la tabella n-gram e il lettore di immagini, che si riusano se un altro Qwen4 di questo PC li ha già, altrimenti si scaricano.

La finestra mostra anche i parametri presi dal comando dell'autore e le voci che il launcher non usa. Il comando non viene mai eseguito: il launcher ne legge solo i parametri che conosce. La finestra elenca anche cosa aggiunge il launcher quando nel comando manca: un contesto di 128K, la cache del contesto in int8, e `--spec 2` ed `--expert-profile`, senza i quali il motore non parte. Dopo il download puoi cambiare contesto, cache, visione e gli altri parametri come per ogni altro modello. Questi repository non danno un drafter, ma i modelli nati da Qwen4-35B-A3B possono usare il suo DFlash 2. Se il file è già sul PC, per esempio perché lo usa un altro Qwen4, lo scegli nella voce «Drafter», che all'inizio è su «off».

Per questi modelli il launcher tiene un profilo suo e non tocca quelli di Strata, quindi nell'app di Strata non compaiono. «Elimina dal PC» toglie il profilo e i file scaricati, tranne quelli che servono a un altro modello. Strata non supporta queste versioni: potrebbero non caricarsi, o smettere di farlo dopo un aggiornamento.

## Misurare un modello

Premi «Prova…» nel Cruscotto o nel Banco prova, poi scegli modelli, drafter, contesti e visione. Puoi spuntare più modelli, anche di tutti e due i motori: si provano uno alla volta, ognuno con i drafter che ha. Il drafter propone parole in anticipo e il modello le conferma: cambia la velocità, non le risposte. Con Strata vedi solo i drafter che il modello ha già, perché se il file manca Strata parte senza. Per averlo, premi «Scarica» o «Prepara» nei parametri del modello, nel Cruscotto. Prima di partire vedi il numero di combinazioni e il tempo stimato, per ogni modello e in tutto.

Ogni combinazione fa 3 giri di velocità. La prova completa aggiunge 12 domande a risposta nota; «Solo confronto tra modelli» misura soltanto la velocità su tre testi uguali per tutti. Se annulli, le combinazioni finite restano salvate. La prova spegne il motore acceso, dopo una conferma, e alla fine lo lascia spento.

Quando la prova parte, la pagina passa al Banco prova e mostra in alto l'avanzamento. A sinistra ci sono i modelli, con il risultato di ogni combinazione. A destra c'è quello in corso, con il passo a cui è arrivato: caricamento, velocità, domande, testi del confronto. L'ora di fine è una stima basata sulle prove precedenti. «Salta questo modello» passa al prossimo, «Annulla» ferma tutto. I risultati restano lì finché non premi «Chiudi».

### Leggere i risultati

Nel Cruscotto la barra delle risposte giuste ha tre colori:

| Risposte giuste su 12 | Colore | Giudizio |
|---|---|---|
| 11 o 12 | verde | Affidabile |
| da 8 a 10 | arancione | Qualche errore |
| 7 o meno | rosso | Sbaglia troppo |

Con 12 domande, una in più o in meno può essere un caso.

Il Banco prova comincia con i modelli dei due motori. Il colore della scheda, rosa per Basalt e ambra per Strata, è lo stesso dei bordi nei grafici. «Sul PC e provati» tiene anche i modelli che hai eliminato, sotto «Provati in passato»; «Tutti» aggiunge quelli mai provati. Con un clic su una scheda vedi sotto i suoi risultati. Di un modello che non è più in nessun elenco restano solo i risultati delle prove.

«Precisione e velocità» mette tutti i modelli provati in un grafico. Ogni segno è la media delle prove di un modello con lo stesso drafter, la forma dice quale, e una riga unisce i segni dello stesso modello. Basalt è rosa, con segni pieni e riga continua; Strata è ambra, con segni vuoti e riga tratteggiata. La zona giusta parte da 10 risposte su 12 e 100 token al secondo. Passa sopra un segno per leggere i numeri esatti, quante prove comprende e la data dell'ultima. Se il modello scelto non è ancora nel grafico, una riga lo dice e propone di provarlo.

Con i pulsanti «Dettaglio» scendi di un livello alla volta:

- «Tutti i modelli» lascia fuori le prove con la visione accesa. Clicca un segno per aprire il suo modello.
- «Solo questo» mostra il modello scelto, con un segno per ogni combinazione di drafter, contesto e visione.
- «Ogni prova» mostra le sue prove una per una, con gli stessi numeri nel grafico e nella tabella, che aggiunge la data e il limite in watt.

«Testo» e «Contesto» filtrano tutti e tre i livelli, «Motore» solo il primo. Negli ultimi due livelli la tabella sotto il grafico ha le barre. Quella delle risposte giuste ha 12 tacche: verde per 11 o 12, arancione da 8 a 10, rossa sotto 8. Le barre della velocità hanno la stessa scala, quindi puoi confrontare i tre testi. Una prova completa misura le risposte una volta per contesto e le usa anche per gli altri drafter. Se è stata misurata solo la velocità, le risposte sono la media delle altre prove del modello. In tutti e due i casi la barra è attenuata e la tabella dice da dove vengono le risposte. Nel Cruscotto c'è una copia più piccola del primo livello, sempre con la media dei tre testi e tutti i contesti.

In «Tutti i modelli» quello scelto è più grande e ha le etichette bianche.

La tabella delle combinazioni dice quale conviene. «Usa questa combinazione» la salva per il prossimo avvio. Se i giri di due drafter si sovrappongono, il launcher non consiglia niente.

Sotto la tabella leggi quanto aggiunge ogni drafter su ciascun testo provato. Il guadagno dipende da quanto il testo è prevedibile: con Muse Glimmer una prova ha dato +29% sul codice e +2% sulla conversazione. I tre testi uguali per tutti si scrivono a temperatura 0, e lì il motore di Muse Glimmer accelera i passaggi ripetuti anche senza drafter: per questo la differenza sembra più piccola.

In fondo alla vista, «Misura il disco» legge la velocità dell'SSD dove sta il modello.

## Novità e aggiornamenti

Il launcher controlla ogni settimana i modelli pubblicati dagli autori dei motori e dai profili che segui, i cataloghi e le versioni di Basalt e Strata, le versioni del launcher e le segnalazioni aperte nei loro repository e in quelli dei modelli. La frequenza si cambia in fondo alla pagina con «Controlla da solo»; «Cerca novità» fa partire il controllo subito. «Cosa è cambiato» elenca le differenze trovate.

Se segui già profili o organizzazioni su Hugging Face, non serve aggiungerli uno per uno. Per vedere i loro modelli e i tuoi «mi piace», scrivi il tuo nome utente in «Utente Hugging Face», accanto a quella voce. Quelli che segui o togli su Hugging Face si aggiornano alla ricerca di novità successiva. Il launcher legge solo il tuo profilo pubblico e non chiede password né chiavi. Se lo lasci vuoto, vedi i modelli degli autori dei motori e dei profili aggiunti da te.

Niente si scarica o si aggiorna da solo. Quando esce una versione nuova di un motore compare un avviso giallo con «Aggiorna», che chiede conferma. Anche il tasto Basalt o Strata lo segnala, e diventa verde quando l'aggiornamento è finito. La versione nuova di Basalt si usa solo se supera i controlli, e la vecchia resta sul disco.

### Cosa cambia aggiornando un motore

L'avviso giallo contiene una tabella con una riga per ogni famiglia di modelli che hai sul PC.

- «Dalle note» elenca i titoli delle note di versione che nominano quel modello. Sono parole degli autori, in inglese, e se ne vedono al massimo tre. Restano fuori quelli su schede AMD, Intel o Apple e quelli su Linux e Mac.
- «Non ancora nel launcher» elenca i parametri di Basalt che la versione nuova aggiunge per quel modello e che dal launcher non puoi impostare. Strata descrive parametri e file solo una volta installata, quindi per Strata questa colonna non c'è.
- Una riga con il punto esclamativo segnala qualcosa che smette di funzionare, per esempio un modello tolto da Basalt. Degli avvisi che non nominano un modello qui c'è solo il numero: il testo è nelle note.

«Leggi le note» apre i punti di tutte le versioni che installeresti, con il link al testo completo su GitHub. In grigio ci sono quelli che riguardano altre schede o altri sistemi.

Il launcher abbina note e modelli in base al nome. Una modifica che non nomina il tuo modello non compare nella sua riga: se dipendi da qualcosa di preciso, leggi le note. Se le note non si riescono a leggere, l'avviso mostra le versioni e puoi aggiornare lo stesso.

### Aggiornare il launcher

Quando esce una versione nuova del launcher compare un avviso giallo. «Leggi le novità» mostra cosa cambia, anche per le versioni che hai saltato. «Aggiorna il launcher» parte subito: scarica la versione nuova, chiude il launcher e lo riapre nella stessa finestra. I motori accesi restano accesi, e alla riapertura le novità compaiono una volta.

Durante un download o una prova il tasto è spento. Se la cartella del launcher non viene né dall'installer né da Git, al suo posto c'è il link alla pagina da cui scaricarlo.

## Se qualcosa non va

| Cosa vedi | Cosa fare |
|---|---|
| I link di questa guida non si aprono | Accendi il launcher. Se la porta 47900 era occupata, usa l'indirizzo della sua finestra. |
| Codex usa un altro modello | Premi «Allinea Codex», poi chiudi e riapri Codex. |
| OpenCode usa un altro modello | Premi «Allinea OpenCode», poi inizia una sessione nuova. |
| Pi o Claude Code usa un altro modello | Premi «Avvia» e usa la finestra nuova. Quelle aperte da te non cambiano. |
| Un harness non si può selezionare | Non è su questo PC, o il launcher non trova il suo comando. Installalo, o aggiorna OpenCode alla versione 2: il tasto si accende da solo. |
| «Avvia» è spento | Il motivo è scritto sotto: modello da scaricare, troppo grande per il PC o motore da aggiornare. |
| Il modello non si carica | Apri «Dettagli» nel riquadro del lavoro. Il registro completo è in `data\basalt.log` o `data\strata.log`. |
| L'installer dice che il launcher sta ancora lavorando | Aspetta la fine del download o della prova, oppure annulla dalla finestra del launcher, poi riapri l'installer. |
| «Aggiorna» per Basalt non riesce perché manca `uv` | Installa `uv` dall'ultima pagina dell'installer o con `winget install --id astral-sh.uv --exact`. Poi chiudi la finestra del launcher e riaprila dopo circa mezzo minuto, quando si è spento. |
| Il launcher non trova Basalt o Strata | Indica la cartella in alto nella pagina. Vedi [Come il launcher trova i motori](#come-il-launcher-trova-i-motori). |
| Nessun modello Basalt in elenco | Controlla «Cartella di Basalt» in fondo alla pagina. |
