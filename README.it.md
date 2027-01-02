<img src="docs/img/icon.svg" width="96" alt="">

# LLM Launcher for Basalt and Strata

[English](README.md) | Italiano

Launcher locale per Windows che sceglie, scarica, avvia e misura i modelli dei motori [Basalt](https://github.com/jesdga95/basalt) e [Strata](https://github.com/niko1221/strata). Prima di scaricare un modello dice se entra nella scheda video e nella RAM del PC. Quando lo avvia, lo collega a Codex, OpenCode, Pi o Claude Code e apre il programma che hai scelto.

- [Guida per l'uso](docs/guida.md)
- [Specifiche del progetto](docs/specifiche.md), per rifare il launcher o aggiungere qualcosa
- [Apri il Cruscotto](http://127.0.0.1:47900/) (funziona solo sul PC dove il launcher è acceso)

## Cosa serve

- Windows 11 a 64 bit e una scheda NVIDIA con i suoi driver: il launcher legge la memoria video con `nvidia-smi`.
- Almeno un motore. [Strata](https://github.com/niko1221/strata/releases/latest) si installa con il suo programma. [Basalt](https://github.com/jesdga95/basalt/blob/main/docs/install.md) richiede una scheda RTX 50, il driver 580 o successivo, cuBLAS di CUDA 13 e `uv`, che serve a prepararlo e ad aggiornarlo dal launcher.
- Un programma di coding, se vuoi usare il modello da lì: Codex o OpenCode versione 2, come app o nel terminale, oppure Pi o Claude Code nel terminale. Il launcher trova quelli installati. Senza, accende comunque il motore.
- Python 3.15 e Git, solo se avvii il launcher dal repository. L'installer ha già la sua copia di Python.

## Installazione

### Con l'installer

1. Installa Strata o Basalt. La [guida](docs/guida.md#installare) spiega come preparare i due motori. Puoi farlo anche dopo il launcher.
2. Scarica `LLM-Launcher-…-windows-x64-setup.exe` dall'[ultima versione](https://github.com/brianmai79/llm-launcher-for-basalt-and-strata/releases/latest) e aprilo.
3. L'installer non è firmato e Windows può avvisare che l'autore è sconosciuto. Per continuare scegli «Ulteriori informazioni» e poi «Esegui comunque».
4. Scegli lingua e cartella, poi premi «Installa». L'installazione vale solo per il tuo utente, quindi Windows non chiede i permessi di amministratore.
5. L'ultima pagina elenca cosa c'è sul PC e cosa manca, con un tasto per scaricare quasi tutto quello che manca o per leggere le istruzioni.
6. Apri «LLM Launcher for Basalt and Strata» dall'icona sul desktop o dal menu Start.

Quando esce una versione nuova si aggiorna dalla pagina, e impostazioni e storico delle prove restano. Dalla 1.9, che non ha ancora il tasto, apri l'installer della versione nuova.

### Dal repository

Servono Git e Python 3.15. Scarica la versione 1.26:

```powershell
git clone --branch v1.26 https://github.com/brianmai79/llm-launcher-for-basalt-and-strata.git
```

Entra nella cartella creata:

```powershell
cd llm-launcher-for-basalt-and-strata
```

Accendi il launcher:

```powershell
py -3.15 launcher.py
```

L'aggiornamento dalla pagina funziona anche qui e usa Git. Se hai modificato dei file del launcher o hai commit tuoi, si ferma e li lascia come sono.

### Quando è aperto

La finestra si apre in Edge. Se Edge manca, si apre il browser predefinito. Il launcher usa la porta 47900 o, se è occupata, la prima libera fino a 47910. Pochi secondi dopo che chiudi la finestra, il launcher spegne il modello che ha avviato, rimette le impostazioni di Codex, OpenCode e Pi com'erano e si chiude. I motori che hai avviato altrove restano accesi.

Basalt e Strata possono stare in qualsiasi cartella: il launcher li cerca da solo. Se non li trova, scrivi o scegli la cartella nella pagina.

I modelli in elenco vengono dai cataloghi dei motori e dai profili Hugging Face dei loro autori. Per aggiungerne altri, scrivi un profilo o un repository in «Repository che segui». Se in fondo alla pagina scrivi il tuo nome utente di Hugging Face, il launcher legge anche i profili e le organizzazioni che segui lì e i tuoi «mi piace».

## Cosa fa

I numeri nelle schermate sono inventati: servono a mostrare la pagina e non sono misure.

### Avviare un modello e aprire il programma di coding

Nel Cruscotto scegli motore, modello e harness: Codex, OpenCode, Pi o Claude Code. Il launcher trova da solo quelli presenti sul PC, anche se li installi mentre è aperto. L'elenco dei modelli mostra solo quelli del motore scelto, con in cima quelli che hai già. «Avvia» carica il modello, lo scrive nel file di configurazione dell'harness e apre l'harness; ogni passo diventa verde quando è finito. Se è acceso un altro motore, il launcher chiede prima di spegnerlo.

Per OpenCode il launcher modifica solo le proprie voci di `opencode.jsonc`, senza toccare i tuoi commenti e le altre impostazioni, e prima di aprirlo controlla che il modello sia nel suo elenco. «Solo modelli locali» è attivo di partenza e blocca i modelli cloud di OpenCode: quando non trova il modello locale, OpenCode può passare a uno di quelli senza avvisare.

Pi e Claude Code si aprono in una nuova finestra del terminale, già sul modello acceso. Per Pi il launcher aggiunge un fornitore a `models.json`, e il tuo modello predefinito resta quello. Claude Code riceve un file di impostazioni che vale solo per quella finestra, quindi le tue non cambiano.

Mentre il modello lavora, la barra in alto mostra quanti token al secondo legge (prefill) e quanti ne scrive, con Basalt e con Strata.

![Barra in alto mentre il modello scrive, con le velocità di lettura e di scrittura sotto «Modello caricato»](docs/img/it/speed.png)

I parametri del motore stanno accanto alla memoria che userà il modello: in viola i default, in bianco i valori cambiati. Un clic sul nome apre la spiegazione. Contesto, visione, drafter e ragionamento sono pulsanti con tutti e due i motori. Con Basalt c'è anche il formato della cache, con Strata ci sono Loop e quanto spazio lasciare agli altri programmi. In «Altre impostazioni», la barra viola sotto le due colonne, trovi tutti gli altri parametri che il motore accetta per quel modello, fino a un centinaio, divisi per argomento. Con i modelli di Strata la memoria viene ricalcolata a ogni modifica con le sue funzioni, e la pagina mostra gli argomenti che il motore riceverà. Se il drafter manca, si scarica o si prepara da qui; per Muse Glimmer, NemoChonk e DeepSeek si scarica anche il lettore di immagini. Il livello di ragionamento scelto arriva anche al programma di coding. Il profilo salvato da Strata non viene mai modificato.

![Cruscotto con i tre passi a sinistra, e la memoria usata dal modello accanto ai parametri del motore](docs/img/it/dashboard.png)

### Sfogliare i modelli che ogni motore supporta

L'elenco in alto nel Cruscotto segue il motore scelto. «Modelli di Basalt» ha i modelli che la tua versione di Basalt sa caricare, con i pacchetti ufficiali e quelli dei profili che segui. «Modelli di Strata» ha lo stesso elenco dell'app di Strata, perché lo legge da lì. Di ogni versione dice se entra nel tuo PC, quanto c'è da scaricare e chi l'ha pubblicata. Puoi scegliere un autore e tenere solo quelli che segui o solo le versioni che entrano. Per Strata vedi anche cosa ha aggiunto o tolto ogni release. Le versioni che spunti compaiono nell'elenco dei modelli e nella Mappa.

L'elenco di Strata si può guardare anche prima di installarla. In quel caso il launcher propone di scaricare il componente ufficiale di Strata che lo contiene, 65 MB da GitHub.

I modelli che non sono nel catalogo di Strata hanno l'etichetta «Non ufficiale». Se l'autore li pubblica già pronti e dà il comando per avviarli, il launcher li scarica e li avvia con quei parametri, che puoi cambiare. Possono usare anche il drafter DFlash 2 di Qwen4, se è già sul PC. [Come funziona](docs/guida.md#versioni-di-strata-non-ufficiali).

![Modelli di Strata, con le famiglie a sinistra e le versioni di una famiglia a destra, divise per autore](docs/img/it/catalog.png)

### Seguire i repository su Hugging Face

«Repository che segui», in alto nel Cruscotto, elenca i repository di ogni profilo con il modello di partenza, il motore che lo fa girare e il link alla sua pagina. Spunta le versioni che ti interessano: compaiono nell'elenco dei modelli e nella Mappa. I modelli per Strata di un profilo si aprono con un clic in «Modelli di Strata». I file che nessuno dei due motori può usare stanno a parte, con il motivo.

![Repository che segui, con i profili a sinistra e i repository di un profilo a destra](docs/img/it/follow.png)

### Vedere cosa entra in memoria

La Mappa mette in un elenco solo i modelli di Basalt e di Strata, ognuno con il suo motore e con la memoria della scheda video, la RAM e l'SSD che richiede. Si apre sui modelli che hai sul PC e sulle versioni spuntate. «Tutti» aggiunge gli altri, divisi tra quelli che entrano, quelli lenti e quelli che non girano. Per i modelli mai avviati sono stime. Se cambi i parametri di un modello di Strata, la Mappa ricalcola la memoria del modello scelto, come fa il Cruscotto.

![Mappa dei modelli, con una barra per ognuno divisa tra scheda video, RAM e SSD](docs/img/it/map.png)

### Scaricare i modelli

Prima di scaricare vedi lo spazio libero su ogni disco, adesso e dopo, e puoi cambiare cartella. La finestra elenca anche cosa si scarica: il modello e il suo drafter, il modello piccolo che lo rende più veloce. Il drafter può stare dentro il file del modello o essere un file a parte, e allora si conta anche il suo peso. Un download interrotto riprende da dove era arrivato, e alla fine il launcher controlla i file e se il drafter c'è. I modelli di Strata li scarica e li controlla il suo programma di installazione. Se elimini un modello dall'app di Strata o da Esplora file, il launcher se ne accorge; se i suoi file sono ancora sul PC, dice quanto occupano e ti permette di riusarli o eliminarli.

Se una segnalazione aperta su GitHub o Hugging Face dice che un modello non si carica, un avviso compare prima di scaricarlo o avviarlo.

![Finestra di download con il modello e il suo drafter, la cartella e lo spazio libero su due dischi prima e dopo](docs/img/it/download.png)

### Provare velocità e risposte

Scegli uno o più modelli, anche di tutti e due i motori, e quali drafter, contesti e impostazioni della visione confrontare. I modelli si provano uno alla volta. Ogni combinazione fa tre giri di velocità, e la prova completa aggiunge 12 domande a risposta nota. Alla fine il launcher dice quanto aggiunge ogni drafter su ciascun testo e quale combinazione conviene, e puoi salvarla per il prossimo avvio.

![Finestra della prova con la scelta di modelli, drafter, contesti e visione e il tempo stimato](docs/img/it/run-test.png)

Durante la prova il Banco prova mostra il modello in corso, cosa sta misurando, i risultati già arrivati e l'ora prevista per la fine. Puoi saltare un modello senza fermare gli altri.

![Prova in corso, con la coda dei modelli a sinistra e i passi di quello attuale a destra](docs/img/it/progress.png)

### Confrontare modelli e motori

Il Banco prova si apre con i modelli di Basalt e di Strata insieme: quelli sul PC e quelli provati in passato, anche se li hai eliminati. Ogni scheda ha il colore del suo motore e riporta risposte giuste e velocità.

![Banco prova con una scheda per modello, rosa per Basalt e ambra per Strata, e sotto i modelli provati in passato](docs/img/it/models.png)

Sotto le schede, un solo grafico mostra risposte giuste e velocità per tutti e due i motori. Ogni segno è un modello con un certo drafter, o senza, e una riga unisce i segni dello stesso modello: così vedi quanta velocità aggiunge il drafter e se le risposte cambiano. Basalt ha segni pieni e righe continue, Strata segni vuoti e righe tratteggiate. La zona verde parte da 10 risposte giuste su 12 e 100 token al secondo. Nel Cruscotto c'è una copia più piccola del grafico.

![Grafico di precisione e velocità di tutti i modelli, con una riga per modello e la zona giusta in verde](docs/img/it/answers.png)

Clicca un segno per vedere solo quel modello, con ogni combinazione di drafter, contesto e visione che hai provato. Un altro passo mostra le prove una per una. In tutti e due i livelli la tabella sotto ha barre colorate per le risposte giuste e per la velocità in ogni testo.

![Dettaglio di un modello: il grafico con un segno per drafter e contesto, e la tabella con le barre colorate](docs/img/it/detail.png)

### Seguire le novità

Una volta alla settimana, o con la frequenza che scegli, il launcher cerca modelli nuovi, versioni nuove di Basalt, di Strata e del launcher stesso, e segnalazioni aperte. Non scarica e non installa niente da solo. Quando un motore ha un aggiornamento, il suo tasto lo segnala e una tabella mostra cosa dicono le note di versione di ogni modello che hai sul PC. L'installazione parte solo dopo la tua conferma.

![Avviso di un aggiornamento di Basalt, con la tabella di cosa dicono le note di ogni modello sul PC](docs/img/it/update.png)

La versione del launcher è scritta accanto al titolo, e un clic apre le novità. Quando ne esce una nuova compare un avviso con «Aggiorna il launcher»: si aggiorna, si riapre e mostra cosa è cambiato.

La pagina è in italiano e in inglese.

## Dati e sicurezza

Il server ascolta solo su `127.0.0.1` e ogni azione richiede un codice casuale creato all'avvio.

Per aggiornarsi, il launcher scarica l'installer solo dalle release di questo repository e lo avvia solo se l'impronta SHA-256 è quella pubblicata da GitHub.

Impostazioni, storico delle prove e log stanno nella cartella `data`, esclusa da Git. Con l'installer la cartella è `%LOCALAPPDATA%\Programs\LLM Launcher for Basalt and Strata\app\data`, e la disinstallazione la conserva se non scegli di cancellarla. La chiave API di Strata, se la imposti dal launcher, è cifrata da Windows e si legge solo con il tuo utente su questo PC. Per passarla a Codex, il launcher la scrive anche in `.codex\.env`, per OpenCode in `strata.key` accanto a `opencode.jsonc`, per Pi in `models.json` e per Claude Code in `claude-code.json` nella cartella `data`. In tutti questi file è in chiaro.

Accanto a `config.toml`, a `.env` e ai file di OpenCode e di Pi il launcher tiene una copia con le impostazioni che avevi prima di usarlo: il nome finisce in `.backup-engine-launcher`. Quando spegni il modello o chiudi la finestra, quelle impostazioni tornano e ciò che hai cambiato nel frattempo resta. I profili di Strata si leggono soltanto: il motore parte da una copia.

## Codice e test

`launcher.py` contiene il server e le azioni della pagina. `basalt.py` e `strata.py` descrivono i due motori, `release.py` cerca e installa le versioni nuove del launcher, `codex.py`, `opencode.py` e `terminal.py` (Pi e Claude Code) scrivono la configurazione degli harness, `harness.py` li trova, li apre e, se serve, chiude Codex Desktop. La pagina è in `web`, in HTML, CSS e JavaScript senza framework. Il resto è nelle [specifiche](docs/specifiche.md).

Questo comando esegue tutti i test, che usano motori finti e cartelle temporanee:

```powershell
py -3.15 -m unittest
```

I test della pagina richiedono Node; senza, vengono saltati.

Questo crea l'installer in `installer/dist`, con la versione scritta in `release.py`. Richiede [Inno Setup 6](https://jrsoftware.org/isinfo.php) e la prima volta scarica Python:

```powershell
py -3.15 installer/build.py
```

## Licenza

Il launcher è distribuito con licenza [MIT](LICENSE). Basalt, Strata, Codex, OpenCode, Pi, Claude Code e i modelli non sono inclusi e hanno licenze proprie: controlla quella di un modello prima di usarlo, soprattutto per lavoro. L'installer contiene Python, con la sua licenza.

Questo progetto è indipendente: non è affiliato agli autori di Basalt, Strata, OpenCode e Pi, né a OpenAI o ad Anthropic, e non è approvato da loro.
