# Specifiche del progetto

[English](specification.md) | Italiano

Questo documento descrive cosa fa il launcher, com'è costruito e quali regole segue, con abbastanza dettagli per rifarlo da una cartella vuota. Come si usa è nella [guida](guida.md).

- [Scopo e limiti](#scopo-e-limiti)
- [Requisiti](#requisiti)
- [Architettura](#architettura)
- [Server e azioni della pagina](#server-e-azioni-della-pagina)
- [Motori](#motori)
- [Stima della memoria e giudizi](#stima-della-memoria-e-giudizi)
- [Modelli: da dove vengono e come si scaricano](#modelli-da-dove-vengono-e-come-si-scaricano)
- [Avvio di un modello](#avvio-di-un-modello)
- [Harness](#harness)
- [Prove di velocità e risposte](#prove-di-velocità-e-risposte)
- [Controllo settimanale](#controllo-settimanale)
- [Dati salvati](#dati-salvati)
- [La pagina](#la-pagina)
- [Regole di sicurezza](#regole-di-sicurezza)
- [Installer e aggiornamenti](#installer-e-aggiornamenti)
- [Test automatici](#test-automatici)
- [Ordine di costruzione](#ordine-di-costruzione)
- [Come aggiungere un motore o un harness](#come-aggiungere-un-motore-o-un-harness)

## Scopo e limiti

Il launcher fa girare modelli linguistici su un solo PC Windows con una scheda NVIDIA, usando due motori scritti da altri: [Basalt](https://github.com/jesdga95/basalt) e [Strata](https://github.com/niko1221/strata). Risponde a quattro domande:

1. Quali modelli può far girare questo PC, e dove staranno in memoria?
2. Qual è il modo migliore di avviare qui questo modello?
3. Come lo uso nel mio programma di coding?
4. Quale modello, con quale drafter e contesto, dà risposte giuste a una buona velocità?

Regole che valgono ovunque:

- Ogni funzione c'è per tutti e due i motori, a meno che uno dei due non abbia niente da offrire in quel punto.
- Una stima si chiama stima. Un valore non misurato si mostra come «da misurare», mai come 0.
- I default si leggono dal motore installato e non si copiano nel launcher. Un valore consigliato ha sempre il suo motivo.
- Niente si scarica, si installa, si elimina o si spegne senza un clic. Se il clic ha una conseguenza che l'utente può non aspettarsi, la pagina prima chiede e dice cosa succederà.
- Nei file dell'utente o di un motore si cambiano solo le voci del launcher, dopo averne fatto una copia. I profili di Strata non si scrivono mai.
- Uno stato è sempre un'icona e una parola. Il colore da solo non porta mai un significato.

Fuori dallo scopo: Linux, macOS, schede di altre marche, più schede insieme, accesso dalla rete, addestramento, una finestra di chat.

## Requisiti

| Parte | Versione |
|---|---|
| Sistema | Windows 11 a 64 bit |
| Scheda | NVIDIA con `nvidia-smi` |
| Python | 3.15, solo libreria standard |
| Pagina | HTML, CSS e JavaScript, senza framework e senza passaggi di compilazione |
| Browser | Edge in modalità app, oppure quello predefinito |
| Test della pagina | Node, una versione con `Map.groupBy`; senza, si saltano |
| Installer | Inno Setup 6 |

Non si installa nessun pacchetto Python. I due motori, gli harness e i modelli sono programmi esterni, con i loro installer e le loro licenze.

## Architettura

Un server web locale e una pagina. Il server è un processo Python che legge il PC, avvia i motori e scrive i file. La pagina lo interroga e disegna lo stato. I motori sono processi separati che scrivono su un file di log e non in un tubo, quindi sopravvivono a un launcher sostituito o chiuso di colpo.

Chiusura. Ogni pagina ha un identificativo, che manda con ogni richiesta, e saluta quando si chiude. Se entro 10 secondi non torna nessuna pagina e non c'è un'altra finestra aperta, il launcher spegne i motori che ha avviato, ripristina gli harness e termina. Un download o una prova prima finiscono; un avvio in corso si annulla. Senza saluto, 3 minuti di silenzio chiudono il launcher solo se nessun suo motore è acceso o se la sua finestra non c'è più: i browser congelano le pagine ridotte a icona, e un harness può star usando il modello. L'aggiornamento del launcher lascia accesi i motori, la disinstallazione li spegne.

| File | Compito |
|---|---|
| `launcher.py` | server HTTP, classe `App` con un metodo per ogni azione della pagina, catena di avvio, prove, ciclo principale |
| `jobs.py` | un lavoro lungo alla volta in un thread, con percentuale, testo, log, annullamento e piano della prova |
| `basalt.py`, `basalt_data.json` | tutto ciò che riguarda Basalt; il JSON ha famiglie di modelli, spiegazioni dei parametri e valori consigliati |
| `strata.py`, `strata_params.json`, `strata_data.json` | tutto ciò che riguarda Strata; i JSON hanno i parametri di ogni famiglia e i file supportati da ogni release |
| `strata_fit.py`, `strata_catalog.py`, `strata_ask.py` | script eseguiti con il Python di Strata, che chiamano le sue funzioni per memoria, catalogo e 12 domande |
| `runner.py` | processi: avvio, attesa di `/health`, chi occupa una porta, arresto, ricerca dei comandi, velocità dal vivo, chiavi coperte |
| `hw.py` | scheda, limite di potenza, RAM e dischi |
| `files.py` | download che riprendono, con SHA-256 e controllo dello spazio |
| `hf.py`, `recipe.py`, `support.py` | modelli su Hugging Face, comandi di avvio scritti dagli autori, file supportati da ogni release di Strata |
| `bugs.py`, `novita.py`, `changes.py` | segnalazioni aperte, note di versione, differenze dall'ultima volta |
| `bench.py`, `history.py` | pezzi della prova comuni ai motori, risultati salvati e confronto |
| `harness.py` | quali harness sono installati, come si aprono e si chiudono |
| `codex.py`, `opencode.py`, `terminal.py` | configurazione di Codex, di OpenCode, di Pi e Claude Code |
| `vault.py` | un segreto su disco, cifrato da Windows per l'utente corrente |
| `release.py`, `prerequisites.py` | versione e aggiornamento del launcher, ultima pagina dell'installer |
| `ssd.ps1` | velocità di lettura di un disco, senza la cache di Windows |
| `web/` | la pagina |
| `installer/` | script di creazione e script di Inno Setup |

`basalt.py` e `strata.py` offrono le stesse funzioni, così `launcher.py` tratta i motori allo stesso modo e usa `hasattr` per ciò che ha solo uno dei due. La parte comune è: `home`, `move`, `lacks`, `settle`, `search`, `version`, `list_models`, `params`, `check_value`, `command`, `choices`, `pick`, `measure`, `download`, `removable`, `leftover`, `check_update`, `news`, `update`, più la costante `PORT`. `ALONE` è vero per Basalt, la cui prova di velocità accende un motore suo.

Il codice, i commenti e i testi che produce sono in italiano. La pagina li traduce, vedi [Lingue](#lingue).

## Server e azioni della pagina

Il server ascolta su `127.0.0.1`, sulla prima porta libera da 47900 a 47910. All'avvio bussa alle porte occupate. Se risponde la stessa versione dalla stessa cartella, apre una finestra su quella. Se la versione è diversa e non sta lavorando, la chiude e ne prende il posto. Una copia in un'altra cartella non si tocca, e si passa alla porta seguente.

Ogni richiesta passa questi controlli, in quest'ordine:

1. Si legge il corpo, fino a 1 MiB.
2. L'intestazione `Host` deve essere `127.0.0.1:<porta>` o `localhost:<porta>`.
3. `/ping` risponde senza codice: nome dell'applicazione, versione (un'impronta di tutti i file di codice), impronta della cartella, se sta lavorando.
4. `/api/*` vuole l'intestazione `X-Launcher-Token`. Il codice è casuale, nasce all'avvio e viene scritto nella pagina.
5. Ogni altro percorso deve essere il nome esatto di un file di `web/`, letto in memoria all'avvio.

Le risposte hanno `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` e una Content Security Policy che accetta script solo dal server stesso. Gli errori sono `{"error": "testo per l'utente"}`.

Un'azione che vuole un sì risponde `{"confirm": "domanda", "key": "…"}` e non fa niente. La pagina mostra la domanda e rimanda la stessa richiesta con `confirm` uguale a `key`. La chiave contiene ciò che l'utente ha visto, per esempio il numero del processo o l'elenco dei file con le dimensioni: così un sì non vale per una situazione cambiata nel frattempo.

| Azione | Cosa fa |
|---|---|
| `state` | motori, modelli, giudizi, storico, impostazioni: si rilegge quando cambia `revision` |
| `live` | hardware, lavoro, motori accesi, stato degli harness: ogni 5 s, ogni secondo durante un lavoro |
| `speed` | token al secondo del motore acceso, ogni secondo |
| `params`, `save`, `preview` | parametri di un modello, salvataggio, memoria e argomenti con le scelte attuali |
| `start`, `stop`, `align` | catena di avvio, spegnimento di un motore, riscrittura della configurazione dell'harness |
| `pick`, `config`, `edit` | harness scelto e «Solo modelli locali» di OpenCode, file da mostrare, apertura in Blocco note |
| `choices`, `results`, `bench`, `skip`, `use`, `disk` | cosa si può provare, risultati, avvio di una prova, modello da saltare, combinazione da salvare, velocità del disco |
| `place`, `browse`, `format`, `download`, `extra`, `delete` | cartella e spazio libero, finestra delle cartelle di Windows, drafter di un file pubblicato, download, file mancante da aggiungere, eliminazione |
| `follow`, `choose`, `scan`, `catalogue` | profilo da seguire, versione da spuntare, controllo settimanale adesso, catalogo di Strata senza Strata |
| `home`, `key`, `settings`, `refresh`, `cancel` | cartella di un motore, chiave API di Strata, impostazioni, rilettura del PC, arresto del lavoro |
| `update`, `upgrade`, `seen` | aggiornamento di un motore, aggiornamento del launcher, novità lette |

## Motori

| | Basalt | Strata |
|---|---|---|
| Porta | 8080 | 47831 |
| Avvio | `basalt.exe serve --config <file>` | il Python di Strata, `strata.py serve --profile <file> --port 47831` |
| Configurazione | `data/basalt-run.json`, solo i valori diversi dal default | `data/strata-run.json`, una copia del profilo con i valori scelti |
| File dei modelli | `.basalt` | `.strata`, e `.gguf` per le famiglie che supporta |
| Parametri | dichiarati dalla versione installata, nella sua documentazione e nell'elenco delle opzioni | `strata_params.json`, per famiglia di modelli |
| Chiave | nessuna | `STRATA_API_KEY`, facoltativa |

Tutti e due rispondono agli stessi percorsi, che sono l'unico contratto che serve al launcher da un motore acceso:

- `/health`: `loaded` è vero quando il modello è pronto, `load.percent` mentre si carica.
- `/v1/models`: identificativo, contesto, tipi di ingresso e livelli di ragionamento del modello acceso. I due motori chiamano gli stessi campi in modo diverso, e `runner.live_model` li rende uguali.
- `/metrics`: velocità di lettura e di scrittura dal vivo, e le ultime richieste.
- `/v1/chat/completions` e `/v1/messages`: i formati di OpenAI e di Anthropic, usati dagli harness.

Dove si trovano. Strata si legge dalla voce che il suo installer lascia in Windows. Basalt si cerca nella cartella dell'utente e nei dischi fissi, fino a tre livelli; tra più copie vince quella già preparata, poi la più nuova. Una cartella scelta dall'utente non si sostituisce mai. Se manca il disco di una cartella conosciuta, il launcher aspetta che torni.

Parametri. Ogni riga ha una chiave, un tipo (`num`, `bool`, `list`, `text`), un valore, un default e una spiegazione, e compare solo se il modello la accetta. I valori si controllano due volte: con regole semplici nel launcher, poi con il motore quando ha una funzione per farlo. I percorsi devono esistere. I parametri per più schede, per l'indirizzo di rete e per la diagnostica mancano di proposito, e sono elencati sotto `left` nei file JSON, così un test si accorge di quelli nuovi.

Un profilo di Strata si legge, si copia e si cambia nella copia, negli stessi campi che usa l'app di Strata per quella famiglia. La chiave scritta nel launcher passa in una variabile d'ambiente e non finisce mai nella copia.

## Stima della memoria e giudizi

Un modello ha un solo giudizio: entra (`ok`), al limite (`limite`), lento (`lento`), da misurare (`?`), non entra (`no`). La barra divide il peso tra scheda, RAM, SSD letto a ogni token, e una tabella che alcuni modelli tengono sull'SSD per progetto.

Per Strata i numeri vengono dalle sue funzioni, chiamate con il suo Python. Per Basalt stima il launcher, secondo il tipo di modello:

| Tipo | Regola |
|---|---|
| `gpu` | tutto deve stare sulla scheda: file + 1,8 GiB, contro memoria della scheda − 0,6 GiB; al limite se resta meno di 1 GiB |
| `ram` | ciò che non sta in memoria della scheda − 3 GiB va in RAM bloccata, fino al 31% della RAM |
| `ssd` | memoria della scheda − 3 GiB, poi fino al 45% della RAM, poi SSD; lento fino al 65% del file sull'SSD, oltre non entra |

Dopo un avvio il launcher salva quanta memoria della scheda e quanta RAM ha preso davvero il modello, e usa quei numeri finché non cambiano versione del motore, file, scheda o parametri.

## Modelli: da dove vengono e come si scaricano

L'elenco unisce i file sul PC, i cataloghi dei motori e i repository dei profili Hugging Face che l'utente segue. Per Strata sono ufficiali solo i modelli del suo catalogo. Un repository che porta un pacchetto pronto e un comando di avvio nella sua pagina è offerto come non ufficiale: il comando si legge come testo, se ne tengono solo le opzioni conosciute con una forma valida, e non si esegue mai. Il suo drafter è spento in partenza; si può scegliere il DFlash 2 di Qwen4-35B-A3B se il file è sul PC, nella sottocartella `dflash2` della cartella dei modelli o dei dati di un altro Qwen4. MTP non è offerto, perché nasce da una versione precisa.

Download:

1. La pagina mostra la cartella, i file, drafter compreso, e lo spazio libero su ogni disco prima e dopo. Su ogni disco coinvolto devono restare almeno 5 GiB liberi.
2. Si rilegge la pagina dell'autore, perché i file possono essere cambiati dall'ultimo controllo.
3. Ogni file si scrive come `<nome>.<primi 8 caratteri dello SHA-256>.part` e riprende dopo un'interruzione.
4. Il file prende il nome definitivo solo quando dimensione e SHA-256 sono quelli pubblicati. I file senza uno SHA-256 pubblicato si rifiutano.
5. I nomi dei file che arrivano da Internet possono avere solo lettere, cifre, `_`, `-` e `.`.

I modelli del catalogo di Strata li scarica il suo programma di installazione. L'eliminazione mostra i file esatti, tiene quelli che servono a un altro modello e rifiuta quelli in uso. Un modello di Strata è installato se c'è il suo profilo e ci sono tutti i suoi pesi, comprese le parti `-0000N-of-` che il profilo non nomina; fa eccezione Qwen4, dove la tabella è nominata a parte. I file di un modello non installato sono nel campo `rest`: `gib` è il loro peso, `cut` è vero se uno è fermo a metà (`.part` o `.joining` senza il file intero). Il controllo periodico rilegge l'elenco anche quando uno di questi file sparisce.

## Avvio di un modello

«Avvia» esegue una catena in un solo lavoro. I passi già fatti si saltano, e la pagina disegna gli stessi passi prima, durante e dopo.

1. Motore. Si controlla che il modello entri con i parametri attuali. Se ci sono motori accesi, o altri programmi occupano almeno 3 GiB della scheda, o delle segnalazioni aperte dicono che il modello non si carica, si chiede. Poi si spengono i motori accesi, si aspetta che la memoria smetta di scendere e si avvia il processo.
2. Modello. Si aspetta `/health`, mostrando la percentuale. Il processo sulla porta deve discendere da quello avviato qui. Se il motore si chiude, l'errore riporta le sue ultime tre righe.
3. Configurazione. Si chiede al motore quale modello è acceso e si scrive la configurazione dell'harness. Se questo passo non riesce, il motore resta acceso.
4. Harness. Si apre, o si dice che è già aperto. Se la configurazione non è riuscita non si apre niente, perché l'harness risponderebbe con un altro modello.

Un motore è «nostro» se il numero del processo e il suo istante di nascita sono quelli salvati: così si riconosce anche dopo aver riavviato il launcher. Ogni altro processo sulla porta si spegne solo dopo un sì a una domanda che lo nomina.

## Harness

Un harness è il programma di coding che usa il modello. La ricerca si ripete a ogni lettura di `live`, quindi un programma installato mentre il launcher è aperto compare da solo.

| Harness | Come si trova | Configurazione scritta | Come si apre |
|---|---|---|---|
| Codex Desktop | il suo pacchetto di Windows | `config.toml`, un catalogo dei modelli e `.env` in `.codex` | dalla sua voce tra le app di Windows; se aveva il modello di prima, si chiude e si riapre dopo un sì |
| Codex nel terminale | il comando `codex` | la stessa | nuova finestra del terminale |
| OpenCode Desktop | la cartella del programma, dalla versione 2 | `opencode.jsonc` o `opencode.json`, un file con la chiave | il suo programma; rilegge il file da solo |
| OpenCode nel terminale | il comando `opencode`, dalla versione 2 | la stessa | nuova finestra del terminale |
| Pi | il comando `pi` del pacchetto `pi-coding-agent` | un fornitore in `models.json`, in `.pi/agent` | nuova finestra del terminale con `--provider`, `--model` e, se scelto, `--thinking` |
| Claude Code | il comando `claude`, o `.local/bin/claude.exe` | nessun file dell'utente; `data/claude-code.json` è del launcher | nuova finestra del terminale con `--settings <file>` |

La ricerca dei comandi guarda le cartelle assolute del `PATH`, sia quello ricevuto dal launcher sia quello scritto adesso in Windows, e accetta solo `.exe`, `.cmd` e `.bat`. Non guarda mai la cartella corrente: il launcher ha file chiamati `codex.py` e `opencode.py`, che Windows potrebbe prendere per i programmi.

Regole comuni per scrivere:

- I dati in ingresso sono sempre gli stessi: identificativo, nome, contesto, tipi di ingresso e livelli di ragionamento del modello acceso, più la chiave del motore.
- L'identificativo può avere solo lettere, cifre, `_ . : / + -` e spazi, fino a 120 caratteri. La chiave solo lettere, cifre e `. _ ~ + / = -`.
- Il contenuto nuovo si prepara e si controlla in memoria, poi si scrive in un file temporaneo che sostituisce quello vecchio. Se un controllo non passa, i file restano com'erano.
- La prima volta il file dell'utente si copia lì accanto, con il nome che finisce in `.backup-engine-launcher`. Una versione già scritta dal launcher non sostituisce mai quella copia.
- Spegnere un motore, chiudere il launcher e riaprirlo dopo una chiusura di colpo ripristinano i file che indicano un motore spento. Si annullano solo i valori scritti dal launcher, con l'aiuto della copia; il resto del file rimane com'è adesso. Se la copia indicava già un motore locale, i valori del launcher si tolgono. I file che il launcher non ha mai scritto non si toccano.
- Se il contesto è più piccolo delle istruzioni dell'harness compare un avviso con il numero da usare.
- Il file mostrato nella pagina ha `***` al posto delle chiavi e di ogni testo che il launcher non riconosce.

Codex. Si cambiano le righe prima della prima tabella di `config.toml` e il fornitore del launcher; il resto rimane uguale carattere per carattere. Nel catalogo `models` è sempre un elenco, i tipi di ingresso sono solo `text`, `image` e `audio`, e prima di scriverlo si fa leggere al Codex installato, in una cartella a parte. Il livello di ragionamento che l'utente aveva prima torna quando il modello non ne ha uno. Il ripristino riguarda le righe in cima; fornitore, catalogo e chiave in `.env` restano, perché senza quelle righe Codex non li usa.

OpenCode. Il file si modifica come testo, con un lettore che conserva i commenti. «Solo modelli locali» aggiunge una regola che vieta il fornitore cloud di OpenCode, perché un modello locale mancante verrebbe sostituito senza avviso da uno nel cloud. Dopo la scrittura si chiede a OpenCode l'elenco dei modelli. Il ripristino riguarda il modello, quello che scrive i titoli, il fornitore, il file con la sua chiave e la regola.

Pi. In `models.json` si riscrive `providers.basalt` o `providers.strata`; `settings.json` non si tocca, quindi il modello predefinito dell'utente resta. A Pi si chiede l'elenco dei modelli con `--list-models`, senza rete. Se il motore non ha una chiave si scrive il testo `local`, perché senza Pi nasconde il modello.

Claude Code. Il file di impostazioni contiene solo `env`: indirizzo del motore, chiave, lo stesso modello locale per ogni ruolo, limiti di contesto e di risposta, livello di ragionamento, e `0` per i tre servizi cloud che vincerebbero sull'indirizzo. `ANTHROPIC_API_KEY` vuota evita che parta la chiave dell'utente. Le opzioni date sulla riga di comando vincono sulle impostazioni dell'utente, e solo per quella finestra.

Stato di un harness: chiuso, pronto, da riaprire, aperto ma non si sa. Per Codex si confronta l'istante di nascita dei processi con quello dell'ultima scrittura. Per Pi e Claude Code conta solo la finestra aperta dal launcher, riconosciuta dal numero del processo e dall'istante di nascita: le altre finestre possono usare apposta modelli diversi.

## Prove di velocità e risposte

L'utente sceglie modelli, drafter, contesti e visione. Ogni combinazione gira da sola, con la scheda libera, e si salva appena finisce.

1. Tre giri della prova di velocità del motore.
2. Tre testi comuni ai due motori (conversazione, codice, prosa), tre giri l'uno, misurati dal primo all'ultimo token. Un giro di riscaldamento non si conta.
3. Dodici domande a risposta nota, corrette con le regole di Strata per tutti e due i motori, una volta per contesto: il drafter non cambia le risposte.
4. Con la visione accesa, il tempo per leggere immagini nuove di due dimensioni.

La prova breve fa solo il punto 2. I risultati mostrano la media e l'intervallo dei tre giri. Il limite di potenza si legge mentre la scheda lavora, perché a riposo un portatile lo cambia.

Una combinazione è dichiarata migliore solo se il suo giro più lento batte il più veloce di tutte le altre, con la stessa versione del motore, lo stesso file, gli stessi parametri e un limite di potenza entro il 10%. Altrimenti la pagina dice quali sono alla pari. La zona giusta del grafico parte da 10 risposte giuste su 12 e 100 token al secondo.

## Controllo settimanale

Ogni 7 giorni, o con la frequenza scelta, o a richiesta: profili seguiti, cataloghi dei motori, versioni e note dei motori, versioni del launcher, segnalazioni aperte. Si legge soltanto, senza accesso, e non si manda nessun dato personale. Ogni fonte può non riuscire per conto suo: ciò che non risponde tiene il contenuto e la data di prima.

Le segnalazioni si abbinano a un modello per famiglia, quantizzazione, repository e versione del motore. I titoli li scrivono sconosciuti, quindi provocano solo un avviso e una domanda. Quelle su altre schede o altri sistemi si ignorano.

Prima di aggiornare un motore, una tabella mostra cosa dicono le note di versione di ogni modello sul PC. La versione nuova va in una cartella sua e si usa solo se supera i controlli.

## Dati salvati

Sta tutto in `data`, che Git ignora. I file sono JSON in UTF-8, scritti in un file temporaneo e poi rinominati. Un file che non si capisce si mette da parte con un altro nome prima di riscriverlo.

| File | Contenuto |
|---|---|
| `settings.json` | lingua, harness, frequenza dei controlli, voci seguite e spuntate, cartelle di motori e modelli, ultima versione letta |
| `params.json` | parametri scelti per ogni modello |
| `running.json` | processo, istante di nascita, modello e valori dei motori avviati qui |
| `codex.json` | quando si è scritto l'ultima volta ogni harness, e la finestra di Pi e di Claude Code |
| `claude-code.json` | impostazioni per Claude Code, con la chiave in chiaro |
| `history.json` | una riga per ogni combinazione provata |
| `measured.json`, `caricati.json`, `ssd.json` | memoria usata davvero, modelli già partiti, velocità dei dischi |
| `hf.json`, `strata-support.json`, `bugs.json`, `updates.json`, `notes.json`, `releases.json`, `changes.json` | risultati del controllo settimanale |
| `chiave-strata.bin` | chiave di Strata cifrata da Windows |
| `basalt-run.json`, `strata-run.json`, `basalt.log`, `strata.log` | ultimo avvio di ogni motore |

Una riga dello storico ha data, motore e sua versione, modello, dimensione del file, limite di potenza, drafter, contesto, visione, parametri, velocità per testo, risposte, immagini. Le righe si aggiungono soltanto.

## La pagina

Tre viste, con motore, modello e vista nell'indirizzo (`#motore/modello/vista`):

- Cruscotto: a sinistra tre passi (motore, modello, harness) e il tasto «Avvia»; a destra memoria, parametri, risultati e file di configurazione. Sopra, il catalogo del motore e i repository seguiti.
- Mappa: una barra per ogni modello dei due motori, con la memoria divisa per posto.
- Banco prova: schede dei modelli provati; un grafico di precisione e velocità a tre livelli (tutti i modelli: un segno per modello e drafter, visione spenta; modello scelto: un segno per drafter, contesto e visione; singole prove), segni e righe diversi per motore, filtri per motore, testo e contesto; tabella dei risultati, con le barre negli ultimi due livelli; avvio di una prova. Nel Cruscotto c'è una copia più piccola del primo livello.

La barra in alto mostra scheda e RAM, i quattro passi della catena e la velocità dal vivo.

### Aspetto

Solo tema scuro. Il carattere è Bahnschrift, poi Segoe UI, con cifre della stessa larghezza. I colori sono variabili in `style.css`.

| Significato | Colore |
|---|---|
| Basalt | `#d55181` |
| Strata | `#c98500` |
| Scheda, RAM, SSD | `#338ced`, `#00a888`, `#e76624` |
| Bene, al limite, medio, lento, no | `#0aac23`, `#fbb315`, `#ffa733`, `#f18a59`, `#eb6263` |
| Valore di default | `#b3a6fa` |
| Cruscotto, Mappa, Banco prova | `#8fb4dc`, `#83bdb0`, `#cf9fbd`, mescolati a fondi e titoli |

I tasti dei motori hanno una tinta del colore del motore, che diventa piena con il testo scuro quando il motore è scelto. Nel grafico il colore è il motore (segni pieni e righe continue per Basalt, segni vuoti e righe tratteggiate per Strata) e la forma è il drafter. Le barre della velocità hanno il colore del modello: una tinta per famiglia, un tono per versione. Le risposte giuste hanno tre colori: 12 e 11 verde, da 10 a 8 arancione, il resto rosso.

I tasti sono alti almeno 44 pixel, il fuoco della tastiera si vede sempre, le animazioni si fermano con l'impostazione di sistema per ridurre il movimento, e la pagina funziona da 420 pixel di larghezza.

### Regole del codice

- Ogni testo che viene da fuori passa da `esc` prima di entrare nella pagina.
- La pagina non si ridisegna mentre l'utente scrive o ha un menu aperto: il ridisegno aspetta.
- Una risposta che arriva dopo che la scelta è cambiata si butta.
- Un 403 ricarica la pagina, perché il launcher è ripartito con un codice nuovo.

### Lingue

La pagina e il programma scrivono in italiano. In inglese `lingua.js` traduce ogni testo quando entra nella pagina, con le frasi di `en.js`, dove `{}` è un pezzo variabile. I numeri hanno la virgola in italiano e il punto in inglese. Domande e testi delle prove restano sempre in italiano, altrimenti i risultati non si potrebbero confrontare. Un test estrae ogni testo dal codice e non passa se a uno manca l'inglese.

## Regole di sicurezza

- Il server ascolta solo su `127.0.0.1`, controlla `Host` e vuole il codice per ogni azione.
- Le chiavi non compaiono mai nella pagina, nel log, nello storico o negli errori. Il file di log del motore si copre sul posto, con asterischi della stessa lunghezza.
- La chiave di Strata è cifrata da Windows. Agli harness serve in chiaro, nel file che ognuno legge, e la guida lo dice.
- I testi che arrivano da Internet (nomi, note, segnalazioni, comandi di avvio) sono dati. Non si eseguono e non decidono mai un percorso.
- Un programma si scarica solo dalla release ufficiale del suo progetto e si avvia solo se lo SHA-256 è quello pubblicato.
- Il launcher ferma solo i processi che ha avviato, o quelli che l'utente ha confermato per nome e numero.
- Le richieste a Internet hanno uno `User-Agent` generico e niente che riguardi l'utente o il PC.

## Installer e aggiornamenti

`installer/build.py` scarica il pacchetto ufficiale di Python, ne controlla lo SHA-256, toglie ciò che non serve e copia solo i file seguiti da Git, così `data` non può finirci dentro. Inno Setup produce `LLM-Launcher-<versione>-windows-x64-setup.exe`.

L'installazione vale per l'utente corrente e non chiede permessi di amministratore. La cartella predefinita è `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata`, con Python in `python` e il launcher in `app`. Una cartella che contiene altri file si rifiuta. L'ultima pagina elenca cosa c'è sul PC e cosa manca: scheda, driver, motori, `uv`, harness trovati. La disinstallazione chiede se cancellare `data`; modelli e motori restano.

Il numero di versione è `NUMBER` in `release.py`, e il tag della release è `v` seguito da quel numero. Una release ha le note in inglese, una riga con `---` e le note in italiano; la pagina ne mostra i punti elenco. «Aggiorna il launcher» usa l'installer o Git, secondo come è nata la copia. L'installer si avvia solo con lo SHA-256 pubblicato da GitHub. Con Git, se ci sono modifiche locali l'aggiornamento si ferma.

Per pubblicare una versione:

1. Cambia `NUMBER` e la versione nei due README.
2. Esegui i test, crea l'installer, provalo in una cartella temporanea.
3. Crea il commit, il tag annotato e la release su GitHub con l'installer allegato.
4. Controlla che `release.check()` la veda e che lo SHA-256 sia giusto.

## Test automatici

`py -3.15 -m unittest` esegue tutto, senza rete, scheda, motori o harness. I motori sono sostituiti da `tests/fake_engine.py`, un piccolo server che può caricare, fallire, tacere o essere lento. Hugging Face, GitHub e i programmi degli harness sono sostituiti da funzioni passate come argomenti, e ogni test scrive in cartelle temporanee: la configurazione vera dell'utente non si legge e non si scrive. Il codice della pagina gira in Node con un documento minimo.

Un comportamento si descrive con un test prima di scriverlo. I test che guardano tutto il progetto cercano testi senza traduzione, parametri dei motori che nessuno gestisce e file che mancherebbero nell'installer.

Cosa i test automatici non possono dire, e va provato a mano su un PC vero: un avvio con ogni motore, ogni harness che risponde con il modello scelto, un download intero, l'installer.

## Ordine di costruzione

Ogni passo dà qualcosa che funziona da solo.

1. `runner.py`, `hw.py`, `jobs.py` e il server con i suoi controlli, provati con il motore finto.
2. Un motore: cartella, modelli sul PC, parametri, avvio e spegnimento.
3. Il Cruscotto con lo stato dal vivo.
4. L'altro motore, dietro le stesse funzioni.
5. Stima della memoria e Mappa.
6. Gli harness, uno alla volta, partendo dal formato del file che ogni programma dichiara.
7. Hugging Face, download, eliminazione.
8. Prove, storico, grafici.
9. Controllo settimanale, segnalazioni, note di versione.
10. Lingue, installer, aggiornamento del launcher.

## Come aggiungere un motore o un harness

Un motore è un modulo con le funzioni elencate in [Architettura](#architettura), una porta libera, e una voce in `TITLES` e `App.engines` di `launcher.py`, `PROVIDERS` di `codex.py`, `ENGINES` di `app.js` e `RING` di `grafici.js`. Deve rispondere a `/health` e `/v1/models`.

A un harness da terminale servono, in `terminal.py`, il suo nome in `TITLES`, il modo in cui `program` lo trova, una funzione che scrive la configurazione e restituisce `(messaggi, argomenti)`, e la lettura di quel file per la pagina. Poi una voce in `HARNESS` e `TOOLS` di `percorso.js`, le sue frasi in `en.js` e i test con un programma finto. Prima di scrivere la funzione, scopri dove il programma legge la configurazione, cosa vince su cosa, quali campi pretende, cosa fa con un modello che manca e quanto è grande la sua prima richiesta.
