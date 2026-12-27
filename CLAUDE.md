# DOKU

Programma Windows (Python + pywebview) che comanda le luci LED: scene, colori, CS2. Lo usa un amico di Andrea, non un tecnico: testi in italiano semplice.

**Ogni push su `main` arriva da solo sul PC dell'amico**: GitHub (`.github/workflows/pubblica.yml`) crea DOKU.zip, controlla che parta e lo pubblica; `aggiorna.py` lo scarica e lo installa. Il solo commit non basta, serve il push. Prima di fare push:

- **Aggiungi in cima a `novita.json` una voce nuova** (titolo e 1-5 frasi per chi usa DOKU, non per chi programma): DOKU la mostra alla prima apertura dopo l'aggiornamento. Non toccare le voci già pubblicate: si contano. Senza una voce nuova GitHub non pubblica.
- `.venv\Scripts\python.exe prova_aggiorna.py`: gli aggiornamenti funzionano ancora. Se si rompe `aggiorna.py`, l'amico resta fermo e va rimandato lo zip a mano.
- `.venv\Scripts\python.exe pagina_prova.py`: l'interfaccia su http://127.0.0.1:8791, senza toccare le luci.
- `DOKU.bat`: il programma vero, con le luci vere.

Regole:
- Nessun effetto lampeggia più di 3 volte al secondo (epilessia).
- Gli effetti sono scritti due volte, `effetti.py` e `ui/index.html`: vanno cambiati insieme.
- Il repository è pubblico: niente dati personali, password o token.
- La RAM usa la copia di OpenRGB in `Programmi\DOKU` (vedi `permesso.py`): se si cambia `OpenRGB/`, va rifatto il permesso sul PC dell'amico.
- Le MSI RTX 40/50 le comanda `msi.py` (NvAPI, indirizzo 0x68), non OpenRGB. Mai scrivere il registro 0x3F: salva nella memoria della scheda. Al massimo 5 colori al secondo (`RITMO`): a 10 il chip si blocca. Con le scene che scorrono l'onda la fa la scheda (`MOSSE` in `motore.py`).
- `musica.py`: il limite dei lampi sta in `Analisi.senti`. Dopo ogni modifica va riprovato con suoni a raffica: mai più di 3 salti di luce al secondo.
- `schermo.py` comanda lo schermo del ROG RYUO IV. Regole in cima al file: su adb si scrivono solo i file `doku_*`, mai i comandi del firmware, e i messaggi USB si creano solo con `messaggio()` (uno malformato blocca lo schermo).
- Le animazioni di CS2 per il dissipatore stanno in `film/` e le disegna `film_cs2.py` (serve ffmpeg, qualche minuto). Vanno sullo schermo prima della partita: in gioco si cambia solo quale si vede. Niente scritte nei video.
- Le info di CS2 sul dissipatore le disegna `info/Info.java`, un programmino temporaneo lanciato via adb (non installa niente, si chiude quando DOKU si stacca). Se lo cambi, ricompilalo con `info/crea_info.py` (Android Studio e fonttools) e provalo su un Android vero o simulato. Se non parte restano le scritte del dissipatore.
- `DOKU.exe.config` serve: senza, .NET rifiuta le librerie scaricate da internet.
- `bolt.py`: mouse Fnatic BOLT, comandi ricavati da Fnatic OP. `SCRIVI` (0x08) salva nella memoria del mouse: mai a tempo con scene, Musica o CS2, solo quando si preme il pulsante. Per seguire le luci c'è `ANTEPRIMA` (0x09), che non salva: al massimo 5 al secondo, e il controllo iniziale sulla memoria non va tolto. I DPI (sezione 5) e il cambio profilo (0x02) si scrivono solo dal pulsante, e solo se la lettura torna come previsto (`_sano`). Non aggiungere altri comandi: alcuni avviano l'aggiornamento del mouse.
- `tuya.py`: strisce Wi-Fi Tuya. Colori a tempo solo col DP 28 (musica), mai col DP 24. Con una chiave sbagliata non si riprova: la striscia si può bloccare. La chiave non deve mai finire in `stato()`, rapporto, messaggi o repository. Per provare senza striscia: `finta_striscia.py`.
- `giri.py` e `lettore/Giri.cs`: gli RPM li misura la scheda madre, il RYUO IV non li conosce. Il lettore gira da amministratore dalla copia in `Programmi\DOKU\Giri`: se lo cambi, va rifatto il permesso sul PC dell'amico. Legge e basta: mai scrivere registri che cambiano la velocità. Se i giri non si sanno, la scritta va tolta dallo schermo, se no resta il numero di prima. Prove: `lettore/prova.py` (chip finto).
- `gta6.py`: modalità GTA VI. Legge lo schermo (GDI, solo numpy), non tocca il gioco e non salva immagini. Parte solo dopo 12 letture con la barra della vita riconosciuta. È presa da Andryx Live Studio (`gta6-leds`), che va solo letto. I video per il dissipatore li disegna `film_gta.py`.
- `film_neon.py`: lo sfondo "DOKU al neon". `luce <video>` rifà `ui/neon.mp4` (le maschere), senza argomenti rifà i video delle scene in `film/neon/`. Se cambi colori, effetto o velocità di una scena di serie va rilanciato: il nome del file dipende da quelli.
- `mappa.py`: la Mappa. Gli stessi conti stanno anche in `ui/index.html` (`maPunti`, `disegnaMappa`): vanno cambiati insieme. Con la mappa spenta vale l'angolo di ogni luce, che non va mai cancellato.
- `pagina_prova.py [porta]`: se un'altra sessione la sta usando, prendi un'altra porta invece di chiuderla.
- `posta.py`: i messaggi e le GIF che Andrea manda sul dissipatore da Andryx Live Studio (`gta6-leds/messaggi.py`, stessa busta: vanno cambiati insieme). È una sorpresa: mai in `novita.json`, e la finestra non ne parla finché non arriva il primo. Dopo, il pulsante per spegnerli deve restare. Il codice mai in `stato()`, rapporto o repository. Il video arriva già pronto e sotto i 2 MB; si vede con `Schermo.messaggio`, che poi rimette quello di prima.
- `telefono.py` e `telefono/`: l'app Android. In casa DOKU si collega al telefono (così niente avviso del firewall), da fuori passa da ntfy.sh, sempre cifrato; la busta è scritta anche in `telefono/Filo.java`: vanno cambiati insieme. Dal telefono si può fare solo quello che c'è in `Api._comando`: niente file, programmi o altro del PC. Il segreto mai in `stato()`, rapporto o repository. L'app si crea con `python telefono/crea.py` (Android Studio) e `telefono/DOKU.apk` va nel commit: il QR in `ui/index.html` punta lì. La firma sta fuori dal repository, in `../firma-apk`: mai pubblicarla, e senza quella l'app sui telefoni non si aggiorna. Se cambi l'app alza insieme `versionCode` nel manifest e `APP` in `telefono.py`. Se cambi scene o effetti, ricrea l'app: li prende da `ui/index.html`.
