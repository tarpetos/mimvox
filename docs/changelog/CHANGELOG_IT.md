# Registro delle modifiche

## Unreleased

* **La dimensione giusta su XFCE:** su un desktop XFCE con la scala delle finestre impostata a 2x, per esempio su uno
  schermo 4K, Mimvox appariva a metà della dimensione. Ora segue questa impostazione.
* **Ortografia americana:** i testi inglesi dell'app, delle guide e del sito usano ora solo l'inglese americano. Il
  comando che carica una licenza su un server è ora `mimvox-server license`; la vecchia forma funziona ancora.
* **Generare di nuovo una parte di un risultato:** quando una frase è venuta male, premi **Parti** sul risultato in
  Parla, spunta ciò che suona male o cambia il testo e premi **Genera di nuovo**. Viene rifatto solo quello, con la
  voce, il modello e le impostazioni del risultato. Ascolta le nuove versioni, scegli le migliori e premi **Salva come
  nuovo risultato**; il primo risultato resta com’era. Le versioni che non hai ancora salvato ci sono anche dopo un
  riavvio. Funziona con i risultati creati sul tuo computer da questa versione in poi.
* **Normox legge anche ciò che scrivi mentre legge:** con **Mentre scrivo** attivo, un numero scritto mentre Normox
  leggeva ancora il testo restava com’era. Ora viene letto anche quello.
* **Il parlato si conserva quando non si può creare il suo file:** su un computer senza FFmpeg, un risultato andava
  perso quando doveva essere salvato in MP3 o in un altro formato e l’operazione non riusciva. Ora resta in WAV.
* **Un risultato di Parla eliminato da un altro programma sparisce subito:** dopo l’eliminazione tramite API o MCP, la
  sua scheda restava finché non riaprivi Parla. Ora sparisce subito.
* **Per programmi e assistenti IA:** il nuovo evento `outputs.deleted` indica i risultati appena eliminati nell’app o
  tramite l’API, così il tuo elenco resta aggiornato, e `voices.changed` arriva ora anche dopo una modifica alle
  registrazioni o alla clip di riferimento di una voce. Il nuovo `sha256` in `outputs.list` e `tts.done` dice se il file
  di un risultato di Parla è cambiato da quando è stato creato, e `takes` in `outputs.list` quante delle sue parti hanno
  nuove versioni, che vengono eliminate con lui. `tts.generate` accetta, accanto a `spoken`, `spoken_pieces`, cioè i
  `pieces` che `text.normox` restituisce: le parti del risultato mostrano allora il testo com’è scritto, non come viene
  detto.
* **Il tag «AI-generated» e la modalità commerciale:** al WAV che Mimvox crea dopo un riavvio per riprodurre un
  risultato salvato in MP3 o in un altro formato poteva mancare questo tag, che ora c’è sempre, e la modalità
  commerciale chiede da dove viene una voce quando l’elenco delle sue registrazioni non si può leggere, invece di
  considerarle tue.

## 0.15.0

* **Il cloud di Mimvox:** schede grafiche a noleggio possono ora creare per te un testo lungo, un libro, un doppiaggio o
  l'addestramento di una voce, mentre il tuo computer resta libero. Scegli **Cloud** in **Dove crearlo**, accanto a
  **Genera** o su una riga in attesa della **Coda**. Prima di inviare qualcosa vedi il prezzo in crediti e quanto ci
  vuole all'incirca, per un massimo di tre velocità. Funziona in modalità commerciale, con una licenza dal [nostro
  sito](https://hevlich.com/mimvox/commercial) e crediti prepagati, per testi di almeno 2.000 caratteri e doppiaggi di
  almeno un minuto. Ogni licenza riceve 300 crediti gratuiti per provare il cloud. La versione del Mac App Store non ce
  l'ha.
* **Decidi tu che cosa va nel cloud:** tutto viene creato sul tuo computer, a meno che tu non invii un lavoro al cloud.
  In quel caso il testo, il file o le registrazioni di quel lavoro e la sua voce vanno a server che Mimvox noleggia. Lì
  vengono eliminati quando il lavoro finisce, e il risultato quando il tuo computer lo ha ricevuto, o dopo un giorno. La
  [pagina sulla privacy](https://hevlich.com/mimvox/privacy) spiega tutto. I tuoi crediti sono solo riservati finché il
  lavoro non inizia, e tornano se nessuna scheda grafica si libera in tempo.
* **I doppiaggi fatti nel cloud non hanno ancora la musica di sottofondo:** per mantenerla, fai il doppiaggio sul tuo
  computer. Nel cloud un doppiaggio non ha bisogno né di un modello vocale né del modulo **Traduzione** sul tuo
  computer, e per un doppiaggio in ucraino **Auto** prende dots.tts.
* **Vedi a che punto è un lavoro inviato al cloud:** finché non arriva il risultato, è la prima riga di **Risultati** in
  **Parla** e **Modifica**, e per i libri sta sopra **I tuoi libri**. La riga mostra il suo stato, i crediti bloccati e
  l'avanzamento. Mentre lo stesso testo o file è già in viaggio, il pulsante dice **Invia di nuovo**, perché verrebbe
  creato e pagato due volte.
* **ZONOS3-Small, un modello vocale per schede grafiche molto grandi:** parla tutte le 70 lingue secondo il suo
  produttore e funziona in modalità commerciale. Richiede Linux e una scheda grafica di classe NVIDIA H100, quindi la
  maggior parte dei computer non può eseguirlo, ma il cloud sì. Dove non può funzionare, negli elenchi appare in grigio.
  È l'ultimo dell'elenco **Modello**, con l'indicazione **Molto pesante**, e **Auto** non lo sceglie sul tuo computer.
  La scelta **Modello** ora appare anche quando è installato un solo modello.
* **Nessuna finestra di errore se Mimvox viene chiuso presto:** se lo chiudevi mentre stava ancora misurando le
  dimensioni delle sue parti, Windows poteva mostrare un errore di `uv.exe`. Ora non succede più.
* **dots.tts respira più piano:** spesso prendeva fiato rumorosamente tra due frasi. Ora Mimvox abbassa questi respiri;
  uno leggero può ancora sentirsi.
* **dots.tts legge fino alla fine in ucraino e in finlandese:** spesso tralasciava le ultime parole di un brano più
  lungo. Ora Mimvox gli dà brani più brevi in queste lingue.
* **L'avviso sulla lingua funziona in modalità commerciale:** **Parla** non avvisava che un testo è in una lingua
  diversa da quella scelta quando nessun modello vocale installato poteva leggere quella lingua per uso commerciale. Ora
  avvisa in ogni modalità. Viene riconosciuto anche un libro in una lingua simile.
* **Tutte le frasi hanno lo stesso volume:** alcuni modelli leggevano una frase molto più piano di un'altra, o la voce
  si spegneva poco a poco in una lunga. Ora «Parla» e «Libro» portano tutto il parlato allo stesso volume, con ogni
  modello. Solo una frase con il punto esclamativo è un po' più forte, `[shout]` resta forte e `[whisper]` resta
  piano.
* **Meno parole saltate:** a volte un modello vocale si fermava molto prima della fine del testo e a un doppiaggio
  mancavano alcune frasi. Ora Mimvox se ne accorge e crea di nuovo quel pezzo, se serve frase per frase. Se il parlato
  resta troppo breve per il suo testo, un messaggio e la voce nella coda indicano i punti, per i risultati di questo
  computer e del cloud. Anche in un libro quel pezzo viene creato di nuovo, ma nessun messaggio indica il punto.
  OmniVoice non viene controllato.
* **Una voce creata da una registrazione di meno di dieci secondi parla subito:** Mimvox la diceva pronta, ma poi
  avvisava che non aveva ancora nessuna registrazione. Ora bastano tre secondi di parlato. Una voce già creata così
  funziona appena la scegli e apri **Gestisci voci**.
* **Un doppiaggio senza lunghi vuoti e con lo stesso volume:** quando la voce parlava più veloce dell'originale, dopo
  una parte di più frasi restavano a volte alcuni secondi di silenzio. Ora quel tempo va nelle pause tra le frasi, che
  così iniziano più vicino all'originale. Anche il volume è lo stesso in tutte le parti e `[whisper]` resta piano.
* **Un avviso prima che ZONOS3-Mini legga un testo in modo incomprensibile:** può succedere quando la voce parla una
  lingua diversa da quella del testo, come una voce inglese con un testo ucraino. **Parla** e **Modifica** ora lo
  segnalano e propongono una clip di riferimento nella lingua del testo o un altro modello.
* **Una nuova installazione occupa meno spazio:** tra i modelli di clonazione vocale ora all'inizio è selezionato solo
  OmniVoice; seleziona gli altri nello stesso punto o installali più tardi. Ciò che è già installato resta. In
  quell'elenco OmniVoice e “Parlato ucraino” ora indicano che sono solo per uso non commerciale. Se il parlato deve
  crearlo solo il cloud, seleziona **Per ora nessun modello vocale**.
* **Chatterbox si ferma dopo l'ultima parola:** spesso, dopo una frase, continuava fino a tre secondi con rumore o
  parole inventate. Ora Mimvox taglia il parlato alla pausa che segue l'ultima parola e rifà la frase quando quella
  pausa manca.
* **ZONOS3-Mini suona meno ovattato:** una frase poteva essere chiara e la successiva ovattata. Ora le frasi suonano
  molto più simili, soprattutto quando la registrazione della voce è nella lingua del testo. Una voce che legge un'altra
  lingua, come nella maggior parte dei doppiaggi, può ancora cambiare un po' nei toni più acuti.
* **A una voce da un file non si chiede più di leggere un testo:** quando un file conteneva meno di dieci secondi di
  parlato, Mimvox consigliava di leggere tutto il testo per il risultato migliore. Ora lo dice solo per ciò che registri
  nell'app.
* **Aprire l'installazione non fa più installare un Python a Windows:** su un computer con il gestore di installazione
  di Python ma senza Python, Windows ne installava uno appena si apriva l'installazione. A Mimvox non serve: porta il
  suo.
* **Un doppiaggio segue la lingua che parla:** quando in **Modifica** c'era ancora una trascrizione in un'altra lingua,
  era quella a decidere quale modello vocale parlava e se Normox leggeva i numeri. Ora decide la lingua in cui doppi.
* **Nessun falso errore su OmniVoice in modalità commerciale:** OmniVoice non viene usato in modalità commerciale, e
  l'app lì lo mostrava come guasto o mancante. Ora non più.
* **Il file di licenza ha una sua icona:** un file `.mvxlic` ora appare come una pagina con l'icona di Mimvox e un
  sigillo dorato. Un doppio clic lo apre in Mimvox, come prima.
* **Una coda più corta:** ogni riga mostra una sola riga del suo testo, e premendo il testo lo vedi tutto. I lavori
  completati sono raggruppati per il giorno in cui sono finiti, prima i più recenti.
* **I pulsanti restano al loro posto:** **Autoplay** mantiene la sua larghezza quando lo cambi. In **Parla**, **Libro**
  e **Modifica** i pulsanti stanno accanto al loro testo e passano sotto solo in una finestra piccola.
* **Per programmi e assistenti IA:** `book.take` mette in un libro il file di un capitolo finito, e `book.settings`
  accetta `skip`, i capitoli da tralasciare. `hello` elenca i modelli vocali non installati e dice se questo computer
  può eseguirli. Un errore `not_ready` indica la parte che manca, per esempio `whisper_missing`.

## 0.14.1

* **Una frase che scrivi nella trascrizione resta nei sottotitoli:** una frase nuova aggiunta a una riga in
  **Modifica** mancava spesso nei sottotitoli salvati e nel video con sottotitoli. Ora compare accanto alla sua riga, e
  ciò che è stato detto davvero resta al suo posto.
* **Un risultato modificato in un altro programma si sente com'è ora:** dopo aver modificato o sostituito il file di un
  risultato, si sentiva ancora il vecchio audio fino al riavvio di Mimvox. Ora viene riprodotto il file nuovo.
* **Per programmi e assistenti IA:** `outputs.play` riproduceva il capitolo sbagliato quando due libri avevano un file
  di capitolo con lo stesso nome, e `text.import` dava un tempo di lettura troppo breve per un intero libro in cinese o
  giapponese. Ora entrambi sono corretti.
* **Le nuove voci da API e MCP compaiono subito:** una voce creata, rinominata o eliminata da un altro programma
  cambiava nel menu delle voci solo dopo aver aperto le tue voci. Ora il menu si aggiorna subito.
* **La coda aspetta la tua licenza commerciale:** quando la licenza era stata spostata, era terminata o non si poteva
  confermare, il resto della coda veniva creato solo per uso personale. Ora ciò che hai aggiunto in modalità commerciale
  aspetta, indica il motivo nella sua riga e viene creato da solo appena la modalità commerciale è di nuovo attiva;
  tutto il resto prosegue. I lavori dell'API e degli assistenti IA fanno lo stesso.
* **Normox cambia anche un testo scritto di nuovo:** con **Mentre scrivo** su **Sostituisci**, i numeri di un testo
  cancellato e scritto un’altra volta restavano com’erano. Ora vengono di nuovo sostituiti.
* **Ripara in Impostazioni > Moduli:** quando qualcosa non funziona, un pulsante ricompone il motore vocale e i moduli
  installati e scarica solo ciò che è danneggiato o manca. Le tue voci, i libri, i risultati e le impostazioni restano
  come sono, e il vecchio motore viene sostituito solo quando il nuovo funziona.
* **La configurazione fa pulizia dopo di sé:** dopo un aggiornamento elimina i pacchetti scaricati che solo una versione
  precedente di Mimvox poteva usare. Occupavano fino a diversi GB nella cartella dei dati.
* **Normox legge bene le unità inglesi alla fine di una frase:** «The film runs 90 min. Then came 3 guests.» veniva
  letto con «ninety minute»; ora è «ninety minutes». Lo stesso vale per km, kg e altre unità. Dopo questo aggiornamento
  l'app chiede di eseguire una volta l'installazione: ora è lei a installare Normox.

## 0.14.0

* **Niente più falso «RAM libera insufficiente» su Linux:** un modello veniva fermato durante il caricamento quando un
  altro programma aspettava memoria, anche con molta memoria libera. Ora Mimvox ferma un modello solo quando è Mimvox
  stesso ad aspettare memoria.
* **VoxCPM2 richiede metà della RAM per caricarsi:** su Windows occupava per un momento circa 16 GB e si fermava per
  mancanza di memoria quando altri programmi ne usavano molta. Ora ne occupa circa 8 GB.
* **Qwen3-TTS, un altro modello vocale:** clona la tua voce in dieci lingue (tedesco, inglese, spagnolo, francese,
  italiano, giapponese, coreano, portoghese, russo e cinese) e in Design crea nuove voci con parole tue. Se è
  installato anche dots.tts, quelle voci parlano tutte le 70 lingue. Funziona in modalità commerciale. Si installa in
  **Impostazioni** > **Moduli**.
* **Meno sezioni nelle Impostazioni:** **Controlla un file** ora è in **Licenza commerciale** e la cartella dei dati
  in **Generali**.
* **Stile mostra solo ciò che funziona:** Espressività e Qualità non compaiono più per un modello vocale che non li usa.
* **I risultati possono aspettare Riproduci:** disattiva **Riproduci i risultati appena creati** in **Impostazioni** >
  **Generali**, e Parla e Design creano i risultati in silenzio; aspettano finché non premi Riproduci.
* **Design legge fino a 30 secondi:** in un testo più lungo la voce cambiava e i modelli aggiungevano suoni propri. Ora
  Design chiede un testo più breve; Parla legge i testi lunghi con la voce che tieni.
* **Design con dots.tts legge fino a 12 secondi:** in un testo più lungo dots.tts spesso si fermava prima della fine.
  Dove dots.tts legge la lingua, Design ora chiede un testo di al massimo 12 secondi di parlato.
* **Linux su ARM64:** un AppImage e un .deb per i computer ARM a 64 bit, come schede ARM e server. Lì Mimvox gira sul
  processore; con una scheda NVIDIA, l'installazione mette la build CUDA di PyTorch per ARM, provata su una NVIDIA GB10:
  voce, traduzione e addestramento della voce.
* **RX 6700, 6600 e 6500 su Linux:** queste schede ora eseguono i modelli sulla scheda grafica; la build di PyTorch per
  Linux contiene codice solo per il chip delle RX 6800 e 6900, che anche le altre RX 6000 eseguono. Non ancora provato
  su una di queste schede.
* **Scheda AMD accanto a un processore con grafica AMD:** i modelli vocali potevano avviarsi sul chip grafico del
  processore e fermarsi subito. Ora usano solo la scheda trovata dall'installazione.
* **Sottotitoli nei video fatti in Docker:** all'immagine Docker mancavano i font e una libreria di sistema, quindi un
  video doppiato usciva senza sottotitoli sullo schermo e l'esportazione di un video con sottotitoli non riusciva. Ora
  funzionano entrambi.
* **I segni d'accento nel testo ucraino e russo con ZONOS3-Mini:** un segno d'accento (un + prima della vocale accentata
  o un accento acuto) arrivava a ZONOS3-Mini come maiuscola, che spesso ignorava. Ora gli arriva come accento acuto dopo
  la vocale, che segue più spesso.
* **La riproduzione riprende dopo un cambio del dispositivo audio:** se l'uscita audio spariva mentre una traccia era in
  pausa (il computer andava in sospensione, le cuffie venivano scollegate), Riproduci e la barra spaziatrice nella barra
  del lettore non facevano nulla. Ora il lettore riapre l'uscita e riprende dallo stesso punto.
* **Spazio tenuto premuto conta una volta sola:** tenendo premuto Spazio la registrazione partiva e si fermava di
  continuo, quindi poteva essere ferma mentre leggevi, e il lettore passava senza sosta da riproduzione a pausa.
* **Senza rumore corrisponde alla registrazione giusta:** se una parte veniva registrata di nuovo mentre la
  registrazione precedente era ancora in controllo, **Senza rumore** poteva riprodurre quella sbagliata.
* **Commercio è un solo interruttore:** ora è nella barra in alto della finestra ed è blu quando la modalità
  commerciale è attiva. Le schede sono al centro della finestra e mostrano solo le icone quando è stretta.
* **La lingua è nelle impostazioni:** scegli la lingua dell'app in **Impostazioni** > **Generali**. Nella barra in
  alto, le impostazioni e la voce ora condividono un pulsante.
* **Schermo intero:** F11 mostra Mimvox su tutto lo schermo e di nuovo F11 torna indietro. Su un Mac è
  Control+Command+F.
* **Il computer resta attivo mentre si genera il parlato, si legge un libro o si addestra una voce:** il lavoro non
  viene più interrotto dalla sospensione; lo schermo può spegnersi. Un interruttore nelle Impostazioni lo disattiva.
* **Autoplay accanto a Genera:** l'interruttore **Riproduci i risultati appena creati** delle Impostazioni ora è anche
  accanto a Genera in Parla, come **Autoplay: attivo / disattivato**. Se lo attivi mentre il parlato viene generato,
  questo parte dall'inizio, dopo ciò che è già in riproduzione. Con l'autoplay attivo, il controllo del volume ora
  appare prima delle prime parole.
* **Spostati nel parlato mentre viene ancora generato:** la barra del lettore ora ha il cursore anche mentre un testo
  viene generato. Fai clic o trascina nella parte già pronta per riascoltarla o andare avanti; prima si poteva solo
  quando tutto il testo era pronto.
* **Una coda in Parla:** Genera ora aggiunge il testo a una coda, anche mentre ne viene generato un altro. Mimvox genera
  i testi uno dopo l’altro. La coda resta dopo il riavvio dell’app, e un testo che non riesce non ferma gli altri. La
  nuova scheda Coda mostra il testo in corso, quelli in attesa e quelli completati, che restano nell’elenco anche dopo
  il riavvio. Lì puoi sospendere la coda, rimuovere i testi in attesa e riprovare quelli non riusciti o fermati. Il
  lettore segue la coda come una playlist, e la coda non interrompe mai un proprio testo in riproduzione; nella scheda
  Coda puoi riprodurre qualsiasi testo che abbia già un audio. Se metti in pausa o chiudi il lettore, niente parte da
  solo finché non premi riproduci, attivi Autoplay a lettore chiuso o aggiungi o riprovi un testo mentre nessun altro è
  in attesa o in corso.
* **Modificare un testo già in coda:** ogni riga della scheda Coda indica il suo modello vocale, e lì puoi darne un
  altro a un testo in attesa, non riuscito o fermato. **Genera come prossimo** mette al primo posto un testo in attesa,
  un clic su un testo lo mostra per intero e **Apri in Parla** lo riporta in Parla con le sue impostazioni.
* **Più opzioni per i testi completati e non riusciti della coda:** **Genera di nuovo con…** genera ancora una volta un
  testo completato con il modello che scegli, e le righe completate hanno **Esporta come…** e **Mostra nella cartella**.
  **Riprova i non riusciti** rimette in coda tutti i testi non riusciti in una volta.
* **Quanto manca nella coda:** la scheda Coda mostra quanti testi sono in attesa e, appena Mimvox sa quanto sono veloci
  i loro modelli sul tuo computer, quanto ci vorrà all’incirca.
* **Un modello che non sta in memoria non ferma gli altri testi:** il testo non riesce e ne indica il motivo, e comincia
  il successivo. Se tutti gli altri testi in attesa richiedono lo stesso modello, la coda va invece in pausa e dice
  perché, così non falliscono uno dopo l’altro. Riprende quando premi **Riprendi coda**, rimuovi quel testo o gli dai un
  altro modello.
* **Libri nella coda:** un libro letto sul tuo computer ora è anche nella coda. Mentre viene generato altro, il pulsante
  del libro diventa **Metti in coda**, e il libro viene letto quando arriva il suo turno, con i capitoli, la voce e le
  impostazioni di quando lo hai aggiunto. La scheda Coda mostra il capitolo e il tempo rimanente di ogni libro; lì puoi
  metterlo in pausa, riprenderlo, annullarlo o aprirlo. Un libro in pausa lascia passare l’elemento successivo.
* **I lavori di Modifica e l'addestramento delle voci nella coda:** ora ogni lavoro di Modifica può aspettare il suo
  turno: doppiaggio, conversione della voce, testo pronunciato di nuovo, sottotitoli, trascrizione, divisione in tracce
  ed esportazione da Studio. Mentre viene generato altro, il pulsante diventa **Metti in coda**, e puoi aprire subito il
  file successivo. Quando una trascrizione o una traduzione è pronta da rivedere, si apre in Modifica dalla sua riga
  nella scheda Coda. Anche l'addestramento di una voce può aspettare nella coda, una voce dopo l'altra, e si mette in
  pausa e si riprende dalla sua riga. Nella coda aspettano anche le nuove voci di Design, la ricerca di chi parla in un
  libro, le nuove voci per i suoi ruoli e i capitoli da rileggere. Un lavoro interrotto dalla chiusura dell'app non
  riparte da solo: aspetta nella coda finché non premi **Riprova**.
* **Le voci di Design non suonano più ovattate:** in 39 delle lingue lette da dots.tts, una voce progettata prendeva il
  suono ovattato, «come in un tubo», della registrazione del madrelingua da cui impara la pronuncia. 48 di queste
  registrazioni sono state sostituite con registrazioni nitide.
* **Frasi intere in giapponese, coreano e cinese con ZONOS3-Mini:** con una voce che parla lentamente, ZONOS3-Mini si
  fermava a metà frase. Ora dà più tempo a ogni carattere di queste lingue.
* **Testi lunghi fino alla fine in giapponese, coreano e cinese con dots.tts:** con una voce che parla lentamente,
  dots.tts si fermava prima della fine di un testo lungo. Ora dà più tempo a ogni carattere di queste lingue.
* **Importi nei testi in inglese:** 1,250 dollars veniva letto come un anno («twelve fifty dollars»). Un numero con la
  virgola delle migliaia, o seguito da una valuta o da un’unità, ora viene letto come importo; gli anni restano letti
  come anni.
* **Crea una clip funziona al primo colpo e si può annullare:** il modello che legge la frase del madrelingua restava
  sulla scheda grafica mentre dots.tts si caricava, così il primo tentativo spesso esauriva la memoria; ora libera prima
  la scheda. **Annulla** ferma una clip in creazione e, con la clip pronta, Parla dice che la voce è stata creata, non
  registrata.
* **Voci create senza il loro accento nelle altre lingue:** una voce creata in Design portava l'accento della sua lingua
  in tutte le altre, e Parla proponeva di registrare una clip in quella lingua, cosa che per una voce simile nessuno può
  fare. Parla e **Aggiungi lingua** della voce ora propongono **Crea una clip**: dots.tts legge una breve clip in quella
  lingua con la stessa voce e la pronuncia di un madrelingua, e da allora il parlato in quella lingua la usa.
* **Serie GTX 10:** schede come le GTX 1060, 1070 e 1080 ora eseguono i modelli sulla scheda grafica. L'installazione
  mette loro la build di PyTorch per CUDA 12.6, la più recente che ha ancora codice per queste schede, e un Mimvox
  installato chiede di eseguire di nuovo l'installazione su una scheda simile. Provato su una GTX 1080 su Linux: voce,
  traduzione e addestramento della voce.
* **Studio, una nuova modalità in Modifica:** divide una registrazione in tracce: una per ogni persona che parla, una
  per la musica e una per gli altri suoni. Puoi silenziare o eliminare una traccia, tagliarne una parte, annullare,
  mettere il tuo audio su una traccia e spostarlo sulla linea temporale. Puoi anche dare un'altra voce a una traccia o a
  una sua parte, con le stesse parole e gli stessi tempi, riprodurre una sola traccia o una sola parte e ripristinare
  ciò che hai annullato. La nuova voce può essere una delle tue o venire da un file audio o video. Trascina sulla scala
  dei tempi per riprodurre o eliminare una parte di tutte le tracce insieme. L'audio aggiunto e le voci cambiate sono
  elencati sotto la loro traccia, dove puoi sostituirli o eliminarli. Il mix si riproduce da qualsiasi punto e si
  esporta come audio o, per un video, con l'immagine originale. Il canto resta con la musica. Installa **Voce, musica ed
  effetti** in **Impostazioni** > **Moduli**.
* **Progetti in Modifica:** ogni file che apri resta nel nuovo elenco **Progetti** con il tuo lavoro: il testo, le foto,
  le tracce e la modalità. Apri un altro file e torna quando vuoi.
* **Più spazio:** porta il puntatore sul bordo destro della finestra: lì un pulsante nasconde il pannello laterale o lo
  fa tornare. La parte alta di Modifica occupa meno spazio.
* **I file creati in Modifica hanno un nuovo nome:** un nuovo risultato viene salvato come `edit_<data>_<ora>` invece di
  `redub_<data>_<ora>`. I risultati precedenti mantengono il loro nome e restano nell'elenco dei risultati.
* **Normox scrive i numeri in parole:** Parla ha un pannello **Normox** per numeri, date, unità e abbreviazioni.
  **Sostituisci** li scrive in parole, nella forma richiesta dalla frase. **Evidenzia** lascia il testo com'è e la voce
  dice le parole. Funziona su tutto il testo, su una parte selezionata o in automatico mentre scrivi. Fai clic su un
  punto modificato per scegliere un'altra lettura o ripristinarlo; funziona anche l'annullamento. Libro e Modifica hanno
  un interruttore **Normox**. Funziona in tutte le 70 lingue e resta disattivato finché non lo usi. Il primo utilizzo
  scarica i suoi modelli (27 MB) e Mimvox li tiene aggiornati.
* **Scegli come leggere i numeri incerti di un libro:** con **Normox** attivo, Libro mostra i punti di cui Normox non è
  sicuro. Scegli un'altra lettura o scrivi la tua prima di leggere il libro. Il testo del libro mantiene le cifre.
* **Voce maschile o femminile quando si genera:** in Libro, **Genera** accanto a un ruolo ora chiede **Auto**, **Uomo**
  o **Donna**; il selettore davanti alla voce non c'è più. Una voce femminile per gli uomini, o maschile per le donne,
  mostra un avviso.
* **Altri computer possono aiutare:** Mimvox su un altro computer, o una seconda scheda grafica in questo, può generare
  parlato per questo, così un libro, un doppiaggio o un testo lungo si crea su più computer insieme. Sull'altro computer
  premi **Passa alla modalità aiutante** in **Impostazioni** > **Computer aiutanti** e incolla qui, nello stesso punto,
  l'indirizzo che mostra. I testi e la clip della voce gli arrivano su una connessione cifrata. Con il modulo
  **Addestramento vocale** dà al parlato anche il suono di una voce addestrata; in quel caso gli viene inviata anche la
  voce, senza le sue registrazioni, a meno che tu non lo disattivi. Se scompare, il lavoro continua qui. Entrambi i
  computer avvisano quando un firewall può essere d'ostacolo. Dalla maggior parte delle altre reti basta il codice. Per
  usare altri computer, questo ha bisogno della licenza commerciale: ne basta una per quanti ne vuoi, e quelli che
  aiutano non ne hanno bisogno. Una seconda scheda grafica non ha bisogno di licenza.
* **Aiuto da un computer senza schermo:** `mimvox-server receive` fa lo stesso su un server, e così l'immagine Docker.
* **Un modello che non si è avviato non risulta più non installato:** quando OmniVoice era installato ma non si
  caricava, Mimvox diceva che non era installato. Ora dice che il modello non si è avviato.
* **La voce riprende dopo una pausa o un annullamento precoce:** **Pausa** o **Annulla** nei primi secondi della ricerca
  di chi parla in un libro lasciava la voce in pausa fino al riavvio di Mimvox, e i testi in coda aspettavano. Ora i
  modelli vocali vengono ricaricati.
* **Trova chi parla non disturba più l'addestramento di una voce:** premuto in Libro durante l'addestramento di una
  voce, **Trova chi parla** caricava il suo modello e poi i modelli vocali sulla scheda grafica accanto
  all'addestramento, che poteva restare senza memoria. Ora Libro dice che il parlato è in pausa durante l'addestramento,
  e chiede di riprovare finché i modelli vocali si stanno caricando; chi parla, se già trovato, resta salvato.
* **Annullare subito dopo l'avvio ferma davvero l'addestramento:** premendo **Annulla** nei primi istanti dopo **Avvia
  l'addestramento**, **Addestra** mostrava l'addestramento come fermato, ma questo continuava senza che si vedesse: la
  scheda grafica restava occupata e la coda aspettava. Ora l'addestramento si ferma.
* **La voce riprende dopo una pausa o un annullamento subito dopo la ricerca:** **Pausa** o **Annulla** subito dopo che
  Mimvox aveva trovato chi parla in un libro, mentre i modelli vocali si ricaricavano, lasciava la voce ferma fino al
  riavvio di Mimvox. Ora i modelli finiscono di caricarsi, e pausa e annullamento hanno effetto subito.
* **Un libro annullato si conta da capo:** dopo **Annulla**, l'audio eliminato dei capitoli non finiti contava ancora
  quando il libro veniva riletto, così la durata e il tempo rimanente risultavano troppo lunghi. Ora conta solo l'audio
  che esiste.
* **I capitoli letti dopo mantengono l'ordine del libro:** se un libro veniva iniziato con alcuni capitoli non
  selezionati, letti in seguito, l'M4B poteva avere i capitoli nell'ordine sbagliato, e un capitolo letto dopo poteva
  sostituire il file di un altro con lo stesso titolo. Ora il file di un capitolo ha fin dall'inizio il suo numero nel
  libro: un libro con i capitoli 3 e 5 ha i file 03 e 05. Un libro più vecchio ottiene l'ordine giusto quando lo
  continui o rileggi uno dei suoi capitoli, se il suo elenco dei capitoli è ancora com'era. I suoi file mantengono i
  nomi. Se rimuovi capitoli dall'elenco, o se due capitoli hanno lo stesso testo, i capitoli letti dopo possono ancora
  trovarsi nel posto sbagliato, ma il file di nessun capitolo viene sostituito. Se un capitolo di un libro più vecchio
  riproduce il testo di un altro, premi ↻ accanto per rileggerlo.
* **Di nuovo sulla scheda grafica:** un modello vocale che una volta non aveva trovato posto sulla scheda grafica
  restava sul processore, molte volte più lento, fino al riavvio di Mimvox. Ora torna sulla scheda con il testo, il
  libro o il doppiaggio successivo appena c'è posto, e anche a metà di un lavoro lungo.
* **Su Linux i modelli non vengono più fermati finché c'è memoria disponibile:** rileggere dal disco il file di un
  modello contava come mancanza di memoria, e Mimvox fermava il proprio modello. Ora ne ferma uno solo quando non resta
  quasi più memoria.
* **Una voce o un file in preparazione non disturba più l'addestramento:** **Avvia l'addestramento** mentre Mimvox
  mostrava "Preparazione della voce…", o subito dopo l'apertura di un file in **Modifica**, ricaricava dei modelli sulla
  scheda grafica usata dall'addestramento, che poteva così esaurire la memoria. Ora la preparazione si interrompe; la
  voce viene preparata di nuovo dopo l'addestramento, e il file quando ne avvii la modifica.
* **Voce in ucraino con la scheda grafica piena:** con poca memoria libera sulla scheda, HolosTTS poteva fermarsi con
  un errore. Ora passa al processore: è più lento, ma la voce viene creata.
* **Pulsante per l'accento:** in Parla, in modalità Testo, per ucraino, russo e bielorusso, metti il cursore prima di
  una vocale: il nuovo pulsante **а́** o **Ctrl+'** (**Cmd+'** su macOS) vi mette un accento vero e proprio o lo toglie.
  Il suggerimento sull'accento ora compare anche per il bielorusso, e una riga sotto di esso e in **Come scrivere il
  testo** indica la scorciatoia.
* **Solo l'M4B di un libro:** se tutti i capitoli di un libro erano letti ma il suo M4B non era stato creato, perché non
  riuscito, annullato o senza ffmpeg, **Leggi il libro** restava disattivato. Ora crea solo l'M4B, e nessun capitolo
  viene riletto.
* **Libro dice che cosa aspetta l'M4B:** un M4B viene creato quando tutti i capitoli del libro sono letti. Ora Libro
  indica i capitoli che mancano ancora, dice quanti capitoli non selezionati vengono letti comunque e avvisa quando
  l'ffmpeg di questo computer non può creare un M4B.
* **Un libro aperto viene richiesto di nuovo:** se il motore non riusciva a fornire il libro aperto, i suoi capitoli
  sembravano non letti fino al riavvio di Mimvox. Ora Mimvox lo richiede da solo.
* **I modelli di un motore fuori dalla cartella dei dati vengono trovati:** se il motore vocale era installato in
  un'altra cartella, i modelli che si trovano lì sembravano non installati. Ora Mimvox li trova e li usa.
* **L'annullamento di un libro aspetta un capitolo:** se annullavi un libro o lo rimuovevi dall'elenco proprio mentre un
  capitolo veniva preparato per essere riletto, una cosa poteva disfare l'altra. Ora Mimvox aspetta solo la fine di
  questa preparazione; non legge prima il capitolo.
* **I nomi lunghi delle voci si vedono per intero:** nella domanda su di chi è la voce nei file, un nome lungo era
  tagliato. Ora continua nella riga successiva.
* **Un M4B interrotto non rovina più il successivo:** se chiudevi Mimvox o premevi **Annulla** mentre veniva creato
  l'M4B di un libro, crearlo di nuovo poteva dare un file danneggiato indicato come pronto, oppure nessun file. Ora ogni
  tentativo scrive un file proprio, e Mimvox dice che manca ffmpeg con AAC solo quando manca davvero.
* **Gli assistenti IA fanno di più:** un assistente collegato tramite MCP può dare un'altra voce a una traccia di Studio
  o a una sua parte, creare una clip in un'altra lingua per una voce creata in Design, scrivere in parole i numeri di un
  testo con Normox e scegliere come leggere i numeri incerti di un libro. Per i programmi: `/v1/audio/speech` accetta
  `normox`.
* **Anche altri programmi e gli assistenti IA usano la coda:** un lavoro inviato da un altro programma o da un
  assistente IA ora aspetta nella stessa coda dei tuoi, invece di essere rifiutato perché Mimvox è occupato. Compare
  nella scheda **Coda**, dove puoi rimuoverlo o fermarlo, e dopo un riavvio va avanti. I programmi lo chiedono con
  `"queue": true` in `/rpc`.
* **Un secondo clic su Genera non ferma il parlato:** in Parla, **Ferma** prende il posto di **Genera**, quindi un
  doppio clic su **Genera** avviava il parlato e lo fermava subito. Ora Mimvox ignora un clic su **Ferma** nel primo
  istante dopo **Genera**.
* **Un intero libro riletto con un'altra voce:** scegli un'altra voce per un libro finito o in pausa e **Rileggi tutti i
  12 capitoli** rilegge i capitoli già letti con le voci scelte ora. Dalla 0.9.0 non era più raggiungibile nell'app, e
  ogni capitolo andava riletto da solo. Rileggere i capitoli non li fa più perdere quando una voce del libro è stata
  eliminata o non si può usare: ora Mimvox lo controlla prima e conserva i vecchi file.
* **Un computer che aiuta dice che cosa fa:** la sua finestra mostra quanto parlato ha generato per l'altro computer e a
  che velocità, e dice quando prepara il modello vocale o attende la parte successiva.
* **Un libro legge solo i capitoli selezionati:** deseleziona dei capitoli di un libro in pausa e la lettura continua
  senza di essi; avanzamento, durata e tempo rimanente contano solo quelli selezionati. Durante la lettura, la schermata
  del libro mostra che cosa fa ogni computer, quanto parlato ha generato e a che velocità.
* **Un'installazione fermata nel momento sbagliato si può riparare:** se si premeva **Annulla** mentre l'installazione
  sostituiva dei pacchetti, un modello vocale poteva non avviarsi più, e ripetere l'installazione non serviva. Ora
  l'installazione successiva sistema tutto.

## 0.13.3

* **I segni d'accento nel testo russo arrivano a Chatterbox:** Chatterbox legge tutte le lettere in minuscolo, e un
  segno d'accento (un + prima della vocale accentata o un accento acuto) gli arrivava come maiuscola, quindi andava
  perso. Ora gli arriva come accento acuto dopo la vocale.
* **Una lettera accanto a un numero:** in ucraino, russo e bielorusso una maiuscola scritta attaccata a un numero
  (classe 5А, casa 12А, Ту-154А) si fondeva con il numero e veniva letta come vocale accentata. Ora viene letta da sola:
  п'ять А.
* **I segni d'accento funzionano in più punti:** un accento scritto come maiuscola (замОк) ora arriva anche a HolosTTS e
  Chatterbox, un segno in una parola tutta maiuscola (ЗАМ+ОК) non va più perso e una parola con il segno accanto a un
  numero mantiene la grammatica: 5 тр+авня.
* **I fonemi di OmniVoice vengono letti bene:** le cifre dell'accento in [B EY1 S] venivano lette come parole.
* **Turco con Chatterbox:** la ı non diventa più i.
* **Libri in persiano e nelle lingue indiane:** i caratteri di unione invisibili, che fanno parte dell'ortografia, non
  vengono più rimossi durante l'importazione.
* **Meno etichette in modalità commerciale:** un modello o modulo solo per uso personale è in grigio e dice perché al
  passaggio del puntatore; l’etichetta «Solo per uso personale» accanto non c’è più.
* **Installare un modulo non ferma più l’app:** il motore vocale resta attivo mentre un modulo si installa, quindi si
  possono eliminare le registrazioni e generare voce; si riavvia quando l’installazione e il lavoro in corso sono
  finiti.
* **Niente seconda offerta di installazione:** dopo un’installazione, le schermate non propongono più per qualche
  secondo di installare di nuovo il modulo.
* **Avanzamento del download corretto:** il download di un modello conta solo i propri file, quindi ciò che altri
  programmi scrivono sul disco non lo gonfia più e la barra non si ferma più al 97%.

## 0.13.2

* **Testo di licenza della versione per il Mac App Store:** ora indica Vadym Hevlich, che pubblica Mimvox sull'App
  Store, come colui che lì concede la licenza. Non cambia nient'altro, e nulla cambia nelle altre versioni.

## 0.13.1

* **Crea voci con VoxCPM2 in molte più lingue:** se è installato anche dots.tts, una voce che descrivi a VoxCPM2 parla
  anche lingue come ucraino, ceco e rumeno, con la pronuncia di un madrelingua. Funziona anche in modalità commerciale.
* **L'elenco delle lingue in Design dice di più:** mostra quanto è chiara ogni lingua e se richiede dots.tts. Se scegli
  una lingua che lo richiede o un modello non installato, l'app propone di installarlo.
* **dots.tts crea molte meno clip mute:** ogni tanto restituiva qualche secondo di silenzio al posto di una frase.
* **L'avviso dell'API corrisponde alla modalità:** quando attivi l'API in modalità commerciale, non dice più che l'uso
  commerciale non è consentito.
* **Una voce in un solo file:** **Salva in un file…** su una voce la salva, con le clip di riferimento e il modello
  addestrato, in un file `.mimvoice`. Su un altro computer si apre con **Importa modello vocale…** > **Apri un file di
  voce…**.

## 0.13.0

* **Suggerimento sull'accento per il russo:** con il russo scelto in **Stile** > **Lingua**, Parla e Libro spiegano come
  segnare l'accento di una parola: un + prima della vocale accentata, come in м+ука.
* **Un segno proprio di Mimvox nel suono:** il parlato generato porta ora variazioni molto piccole del volume al posto
  della filigrana Perth di Resemble AI, così Mimvox può riconoscere il proprio parlato. Quello di Chatterbox porta
  ancora anche Perth.
* **Controlla un file:** **Impostazioni** > **Controlla un file** cerca quel segno nel suono di un file audio o video e
  dice dove è stato sentito. Funziona senza internet. I file creati con la versione 0.12.3 o precedenti non hanno un
  segno leggibile.
* **Una licenza per l'uso commerciale:** il nuovo selettore **Personale** / **Commerciale** in alto nella finestra ti
  permette di vendere ciò che crei, con una licenza che si acquista una sola volta: [licenza
  commerciale](https://hevlich.com/mimvox/commercial). La modalità commerciale disattiva OmniVoice, le voci inventate
  con esso in «Design» e l'accento tonico ucraino esatto, e inserisce il tuo numero di licenza nel parlato che crei lì.
  La modalità personale resta gratuita. Per la modalità commerciale serve un modello vocale che permetta l'uso
  commerciale, per esempio ZONOS3-Mini (2,7 GB): installane uno prima, se hai solo OmniVoice.
* **La licenza commerciale con `mimvox-server`:** `mimvox-server licence` carica una licenza, sceglie la modalità e
  mostra lo stato. Se è scelta la modalità commerciale, il server non si avvia senza una licenza valida.
* **Una piccola scheda sulla licenza:** senza licenza, l'app la mostra nell'angolo al massimo una volta al giorno, da 5
  a 10 minuti dopo l'avvio e mai mentre lavora. **Non mostrare più** la nasconde per sempre.

### Modifiche importanti

* **Versioni precedenti:** la finestra degli aggiornamenti non offre più le versioni precedenti a questa. Non conoscono
  né le modalità Personale e Commerciale né la licenza. Restano nella [pagina delle versioni](https://github.com/tarpetos/mimvox/releases).

## 0.12.3

* **ZONOS3-Mini parla in modo chiaro su un Mac:** su Apple Silicon diceva per lo più cose senza senso e ci metteva
  minuti. Ora lì funziona sul processore, che per questo modello è diverse volte più veloce della GPU del Mac.
* **Numeri, date e orari vengono letti correttamente:** nella maggior parte delle lingue un numero prima di una nuova
  frase veniva spezzato in due («2026. Poi» diventava «duecentodue, 6»), e così anche date come `28. října` e `28.
  Oktober`. Date (`28.10.2026`), orari (`17:45`), numeri grandi (`1.250.000`) e intervalli (`10–20`) ora si leggono come
  li dicono le persone, nelle 39 lingue in cui Mimvox trasforma i numeri in parole.
* **Unità e abbreviazioni ceche vengono lette per intero:** `799 Kč`, `15 %`, `130 km/h`, `např.`, `atd.` e `ul.`
  venivano compitate o diventavano rumore. Ora si leggono come parole nella forma giusta, e così anche `2 knihy` («dvě
  knihy»), `do 5 km` e `Karel IV.`.
* **L'app in ceco:** ogni schermata, i messaggi del motore vocale, le note di versione e il README. Su un sistema in
  ceco viene scelto al primo avvio; la bandiera nella barra superiore permette di passarci.
* **L'addestramento della voce usa una GPU Intel anche senza git:** l'installazione poteva prepararlo per le GPU Intel
  solo su un computer con git; altrove girava sul processore. Su un computer con GPU Intel, un Mimvox già installato
  chiede di eseguire di nuovo l'installazione. Quando la GPU non riesce a eseguire un passo dell'addestramento, continua
  il processore. Inoltre l'addestramento su una GPU Intel ora è più veloce e occupa meno memoria.

## 0.12.2

* **Niente più falsi errori durante l'installazione di un modulo:** ogni scheda diceva che il motore non era in funzione
  e chiedeva di premere **Riprova**, anche se quel pulsante non era sullo schermo. Ora l'app dice che l'installazione è
  in corso e che il motore si riavvia da solo.
* **ZONOS3-Mini dice le frasi brevi una volta sola:** una frase di 3-5 parole veniva spesso ripetuta o finiva in un
  borbottio, soprattutto con l'accento americano nativo.
* **I segni di stile di ZONOS3-Mini funzionano in inglese:** il convertitore di accento cancellava `[whisper]`,
  `[shout]`, `[sad]`, `[happy]` e `[angry]`. ZONOS3-Mini prende dal campione solo il timbro della voce, quindi ora parla
  senza quel convertitore, e la scelta **Accento** non viene mostrata per questo modello.
* **Converti voce funziona con una voce non addestrata:** un file viene convertito a partire dal suo breve campione, con
  il convertitore del modulo **Accento nativo**. Una voce addestrata usa ancora il proprio modello e somiglia di più,
  quindi la modalità consiglia l'addestramento e ha un pulsante per farlo.
* **Le impostazioni dell'API sono tradotte del tutto:** il pulsante accanto alla porta (**Applica**) e i messaggi sul
  perché l'API non può avviarsi restavano in inglese in tutte le lingue.
* **ZONOS3-Mini non salta nulla e grida davvero:** con alcune voci a volte dava silenzio al posto di una frase, e una
  battuta di una o due parole finiva spesso in un farfuglio. Ogni segno di stile ora ha un suono proprio: `[whisper]` è
  un vero sussurro, `[sad]` è più grave, lento e sommesso, `[happy]` e `[angry]` non gridano più, mentre `[shout]`
  grida.
* **I messaggi su una parte mancante dicono cosa fare nell'app:** per la traduzione, la rimozione della musica e
  l'accento nativo nominavano l'installazione o i suoi script. Ora rimandano a **Impostazioni** > **Moduli**.
* **L'accento nativo occupa la metà dello spazio:** il modulo ora è di 1,1 GB invece di 2 GB. Usa il convertitore vocale
  di Chatterbox al posto di Seed-VC e ne condivide il file con il modulo **Chatterbox**. Dopo l'aggiornamento l'app
  chiede di eseguire una volta l'installazione, che poi elimina il vecchio convertitore.
* **ffmpeg si installa in modo affidabile:** l'installazione su Windows e Linux poteva fallire con "HTTP Error 404"
  mentre la build più recente di ffmpeg veniva sostituita sul suo server. Ora usa una build fissa, ffmpeg 9.1, e
  controlla il file prima di usarlo.

## 0.12.1

* **L'installazione di un modello non sembra più bloccata:** nella 0.12.0 l'avanzamento si fermava a 1,3 GB mentre il
  download continuava. Ora l'installazione chiede ai server la dimensione reale prima di scaricare, e l'app mostra quale
  modello viene installato. Dopo **Annulla**, il tentativo successivo conta solo ciò che manca.
* **Dimensioni reali dei moduli:** la dimensione accanto a ogni modulo è ora ciò che il computer deve ancora scaricare,
  chiesto ai server, o lo spazio che si libera rimuovendo il modulo. Prima l'app mostrava numeri fissi.

## 0.12.0

* **Altri due modelli di clonazione vocale:** ZONOS3-Mini (3,7 GB, 43 lingue) è più veloce di OmniVoice e segue
  `[whisper]`, `[shout]`, `[sad]`, `[happy]` e `[angry]`. dots.tts (6,6 GB, 52 lingue) è circa 2 volte più lento.
  Entrambi funzionano sulla scheda grafica e sul processore. Si installano in **Impostazioni** > **Moduli**.
* **Mimvox in Docker:** l'immagine `ghcr.io/tarpetos/mimvox` esegue l'API locale e il server MCP senza finestra, su una
  scheda NVIDIA o sul processore, con i modelli in un volume.
* **Configurare un server senza schermo:** il pacchetto Linux ora si configura dal terminale, come spiega [On a
  server](https://github.com/tarpetos/mimvox/blob/master/docs/usage.md#on-a-server); prima la configurazione si fermava
  perché non trovava uv. Avviato senza schermo, `mimvox` lo dice invece di bloccarsi, e `mimvox --version` mostra la
  versione.
* **Aggiornamenti per il .deb:** un'installazione `.deb` ora si aggiorna come le altre. **Aggiorna** nell'app installa
  la nuova versione senza password, e anche `apt upgrade` la porta. Per questo il pacchetto aggiunge il proprio
  repository firmato; la versione attuale richiede un'ultima installazione manuale.
* **Le schede cambiano subito:** il passaggio tra Voce, Parla, Modifica e Design non usa più la dissolvenza, che era
  lenta e a scatti su uno schermo 4K.
* **Eliminazione senza salti:** dopo aver eliminato una voce o una versione in Design, il resto dell'elenco scorre al
  suo posto e la voce successiva dell'elenco diventa attiva. I pulsanti di riproduzione delle versioni hanno un
  contorno.
* **MP3, MP4 e altri formati si aprono sul Mac:** Mimvox non vi trovava ffmpeg, nemmeno quello di Homebrew, e rifiutava
  tutto tranne WAV, FLAC, OGG e AIFF. La configurazione ora installa una propria copia, e un'app che non ce l'ha chiede
  di eseguire di nuovo la configurazione. Quando un file viene rifiutato, il messaggio elenca i formati che funzionano
  sul tuo computer ([#360](https://github.com/tarpetos/mimvox/issues/360)).
* **Traduzione migliore in Modifica:** Traduci e doppia usa ora Hy-MT3 (Apache-2.0) al posto di NLLB-200. Non salta
  quasi mai una frase ed è più preciso nella maggior parte delle lingue. Il prossimo aggiornamento lo scarica (1,4 GB,
  più 5,1 GB con la traduzione migliore) ed elimina i vecchi modelli. Il bosniaco viene tradotto come croato.
* **Tre nuove lingue:** Mimvox parla gujarati, oriya e macedone, con OmniVoice o dots.tts, e ha testi da leggere per
  registrare una voce in queste lingue.
* **Tutte le lingue senza OmniVoice:** VoxCPM2, Chatterbox, ZONOS3-Mini e dots.tts parlano insieme tutte le 70 lingue.
  [Con quale chiarezza ogni modello parla ogni lingua](https://github.com/tarpetos/mimvox/blob/master/docs/voice-benchmark.md).
* **Trascrizioni corrette in altre 19 lingue:** il modulo facoltativo Omnilingual ASR (3,9 GB) trascrive bene georgiano,
  birmano, khmer, lao, ebraico, bengalese, malayalam e altre 12 lingue in cui Whisper sbaglia: le parole del campione di
  una voce, da cui la voce viene copiata, e le trascrizioni di **Modifica**. L'app lo propone dove è scelta una di
  queste lingue, e si trova in **Impostazioni** > **Moduli**.
* **L'API e gli assistenti IA fanno di più:** gli strumenti MCP accettano le opzioni di voce dell'app (qualità,
  espressività, fedeltà della voce, accento americano nativo, accento tonico ucraino esatto) e il modello e il
  traduttore in `dub_video`, che ora doppia anche file audio. Nuovi strumenti danno a una voce un campione per lingua
  (`voice_sample`) e aggiungono capitoli a un libro, li rileggono o ne cambiano le impostazioni (`manage_book`);
  `voice_recordings` toglie il rumore da una registrazione. L'API compatibile con OpenAI elenca solo i modelli
  installati, accetta le stesse opzioni e trascrive il parlato con `/v1/audio/transcriptions`.
* **Chatterbox finisce le frasi:** troncava le frasi lunghe in cinese, giapponese e coreano.
* **L'accento nativo non supera più il volume della tua registrazione:** usciva fino a 6 dB più forte e i suoni più
  intensi venivano tagliati.
* **Rimozione della musica più pulita:** Modifica e i riferimenti vocali separano ora voce e musica con Mel-Band
  RoFormer al posto di Hybrid Demucs. Sia la voce sia lo sfondo risultano più puliti. È più lento: 10 minuti di audio
  richiedono circa 20 secondi su una RTX 4070 e oltre 20 minuti senza scheda grafica. Il prossimo aggiornamento lo
  scarica (0,9 GB) ed elimina il vecchio modello.
* **Auto sceglie il modello più chiaro:** in Parla, Libro e Modifica, **Auto** usa il modello installato che parla la
  lingua più chiaramente secondo le nostre misure, non più il primo della lista. Scegli un modello per nome per usare
  sempre quello.
* **Righe centrate in Libro:** la riga sulla divisione dei capitoli lunghi e quella sulla lista d'attesa ora stanno al
  centro tra i loro separatori.
* **Elenco dei libri più chiaro:** un libro fermato prima di leggere qualcosa ora mostra «non ancora letto» invece di «0
  s», e una riga non si spezza più tra un numero e la sua unità.
* **Qualità e velocità di ogni modello:** il menu Modello mostra quanto chiaramente ogni modello parla la lingua scelta
  (**Buona**, **Discreta** o **Debole**) e quanto è veloce, e l'elenco delle lingue in Parla e Modifica mostra la
  chiarezza di ogni lingua. Lascia il puntatore su un'etichetta per leggerne il significato. Tutto viene dalle nostre
  misure.

## 0.11.1

* **Configurazione su openSUSE e altri sistemi Linux che tengono i certificati in un posto diverso da Ubuntu:**
  l'AppImage scarica i modelli; prima ogni download falliva con `FileNotFoundError`.
* **API locale e MCP di nuovo al passo con l'app:** gli errori indicano il loro `reason` (come `loading` o
  `path.denied`), la descrizione dell'API in `/docs` comprende le schede grafiche AMD e Intel, tutti i componenti e le
  impostazioni con cui prosegue la lettura di un libro, e gli assistenti IA conoscono ogni metodo del motore.

## 0.11.0

* **La rimozione del rumore migliore funziona solo sulla scheda grafica:** una registrazione pulita mentre si addestrava
  una voce, o quando la scheda non aveva spazio, finiva a Inworld Voice Isolator sul processore, che impiegava più del
  tempo concesso dal motore (decine di minuti per un minuto di parlato con la build di AMD) e falliva. Ora quella copia
  la fa la rimozione del rumore integrata, in pochi secondi, e un computer senza scheda grafica non installa più questo
  modulo.
* **GPU AMD su Windows:** le schede Radeon RX 6000 e successive eseguono Mimvox sulla GPU su Windows, con la build ROCm
  di PyTorch di AMD. Un'installazione configurata sul processore passa alla scheda al prossimo aggiornamento.
* **GPU Intel, novità non ancora testata su hardware reale:** le schede Intel Arc e i processori Core Ultra con grafica
  Arc eseguono Mimvox sulla GPU su Windows e Linux. Se ne hai una, raccontaci com'è andata in
  [#233](https://github.com/tarpetos/mimvox/issues/233).
* **L'installazione accetta `--backend cuda|rocm|xpu|cpu`** per una scheda che non trova da sola.
* **Un modulo fermato a metà si installa al tentativo successivo:** se l'aggiunta di Addestramento vocale o Accento
  nativo si fermava mentre i suoi file venivano estratti (Annulla, app chiusa, arresto improvviso), ogni tentativo
  successivo falliva in un secondo e l'app mostrava solo «qualcosa è andato storto durante l'installazione». Ora la
  configurazione completa il modulo sopra ciò che era rimasto.
* **I moduli si installano anche con un altro git per primo nel PATH:** su Windows l'aggiunta di Addestramento vocale o
  Accento nativo falliva subito quando il git di un altro programma (come quello di devkitPro) veniva prima di Git for
  Windows nel `PATH` e non riusciva a verificare il certificato di GitHub. Ora, se git non riesce a scaricare il codice
  sorgente del modulo, la configurazione lo scarica come archivio.
* **L'installazione tiene un registro:** tutto ciò che l'installazione scrive mentre installa, aggiorna o sposta la
  cartella dati viene ora salvato in `logs/setup.log` nella cartella dati (nella cartella delle impostazioni di Mimvox
  se la cartella dati non è utilizzabile), e un'installazione o un modulo che fallisce mostra il pulsante Apri il
  registro, così il motivo si può leggere.
* **La disinstallazione rimuove una cartella dati con un nome non inglese o un percorso lungo:** su Windows, rimuovere
  il motore vocale e i suoi modelli, o tutto, lasciava intatta la cartella dati quando il suo percorso conteneva lettere
  come quelle cirilliche (`D:\Мої голоси\дані`) o superava i 260 caratteri, così decine di gigabyte restavano sul disco.
* **Aggiornamenti in una cartella dati con `:` nel percorso:** su Linux e macOS l'app non riusciva ad aggiornare
  un'installazione la cui cartella dati ha un `:` nel percorso (come `~/old:install`): la configurazione si fermava
  subito e l'app mostrava solo un errore generico. Ora l'app aggiorna un'installazione del genere come fa `setup.sh`.
* **I percorsi li controlla il sistema:** un file, una cartella o un nome di file che non si possono usare (una cartella
  dove serve un file, un nome che Windows cambierebbe, per esempio con un punto alla fine, un percorso troppo lungo per
  Windows, una cartella che non c'è) ora vengono rifiutati con una frase chiara, invece di un errore tecnico, un arresto
  improvviso o un file salvato in un'altra cartella.
* **`MIMVOX_FFMPEG` e `MIMVOX_UV` sono rigide:** se una è impostata e non indica alcun ffmpeg o uv, Mimvox lo dice e non
  si avvia, invece di usare in silenzio un'altra copia; le altre impostazioni di cartelle e file `MIMVOX_*` vengono
  controllate allo stesso modo.
* **Una nota del percorso di installazione danneggiata apre la schermata iniziale:** se `location.toml`, che annota dove
  è installato Mimvox, non si può leggere o indica una cartella che non si può usare, l'app apre la schermata iniziale
  con un avviso per scegliere di nuovo il percorso di installazione, e l'installazione si ferma, invece di usare
  entrambe la cartella predefinita.
* **I percorsi arrivano intatti agli altri programmi:** ffmpeg, uv, il motore e il gestore file ricevono un percorso che
  leggono come lo stesso file; le tue voci di `PATH` e `PYTHONPATH` restano invariate; spostare i dati, rimuovere
  l'ambiente e disinstallare funzionano in cartelle più profonde di 260 caratteri. Una cartella il cui nome contiene `;`
  (Windows) o `:` (Linux, macOS) viene rifiutata con una frase quando la scegli, perché i programmi al suo interno non
  verrebbero trovati. Una cartella dei dati raggiunta tramite un collegamento (symlink) ora si sposta come le altre, e
  uno spostamento che fallisce lascia Mimvox sulla cartella precedente.
* **Un disco pieno, un file occupato o una cartella dei dati scomparsa vengono detti chiaramente:** quando il disco si
  riempie, un altro programma tiene aperto un file, una cartella è di sola lettura o l'unità della cartella dei dati
  scompare mentre Mimvox lavora, lo dice con una frase chiara invece di «Qualcosa è andato storto», e un risultato,
  un'esportazione o dei sottotitoli interrotti non restano come se fossero finiti. L'esportazione come WAV su un disco
  pieno conserva il file che c'era già, e se le impostazioni non si possono salvare (disco pieno, unità di sola lettura)
  un avviso lo dice e le impostazioni precedenti restano com'erano.
* **Uno spostamento dei dati interrotto si può ripetere:** uno spostamento della cartella dei dati che si ferma, per un
  disco pieno o perché è stato fermato, finisce quando lo esegui di nuovo, senza lasciare tagliato nessun file
  dell'ambiente; rimuovere una parte su un'unità di sola lettura termina con un messaggio invece che con un errore
  tecnico.
* **Una voce la cui eliminazione si è fermata resta nell'elenco:** quando un altro programma tiene aperto un file di una
  voce che elimini, la voce resta nell'elenco e l'app dice perché, finché non si può eliminare.
* **Anche i file indicati dal motore vengono controllati:** un risultato o un altro file di una risposta del motore
  viene controllato dal sistema prima che l'app lo usi, e uno che non si può usare viene rifiutato con una frase.

## 0.10.5

* **uv 0.13.13:** gli installer e `setup.sh` / `setup.cmd` includono ora uv 0.13.13 invece di 0.12.18, l'ultima di una
  serie precedente che tagliava ancora i percorsi con spazi in alcuni argomenti.
* **Percorso di installazione su Windows:** una cartella dati con un percorso troppo lungo per Windows (oltre 80
  caratteri, con i percorsi lunghi disattivati) viene rifiutata subito con una frase chiara, invece di far fallire
  l'installazione a metà; le virgolette attorno a un percorso incollato vengono tolte, e l'app avvia il suo motore anche
  da una cartella con `;` nel percorso.
* **I libri lunghi non esauriscono più la memoria:** la filigrana impercettibile tratteneva circa 20 MB di memoria per
  ogni pezzo di voce marcato, quindi un libro lungo poteva riempire tutta la memoria del computer in poche ore; su
  Windows il desktop poteva smettere di rispondere. Ora la filigrana resta sotto 1 GB, per quanto lungo sia il libro.
* **La protezione della memoria su Windows conta solo il file di paging che Windows può davvero ingrandire:** supponeva
  che un file di paging gestito da Windows potesse arrivare al triplo della RAM, ma Windows lo ferma a un ottavo del suo
  disco, quindi la protezione poteva lasciare che Mimvox usasse più memoria di quella del computer.

## 0.10.4

* **L'installazione funziona di nuovo su Windows:** nella 0.10.2 e nella 0.10.3 l'app installata non riusciva a
  installare il motore vocale e i modelli di voce su Windows («invalid value ... for '--constraints'»). L'app passava la
  sua cartella all'installazione nella forma lunga di Windows `\\?\D:\...`, che l'installazione trasformava in un
  indirizzo di file sbagliato. Linux e macOS non erano interessati.
* **La nota sulla lista d'attesa compare subito per un libro lungo:** Libro mostrava la nota sulla lettura più veloce
  nel cloud solo quando il tempo per crearlo era già noto, quindi su un Mac, e con i modelli senza stima della velocità,
  compariva solo dopo il primo capitolo. Finché la velocità non è nota, ora compare quando il libro è lungo per
  qualsiasi velocità che il computer può raggiungere: più di mezz'ora di audio su un Mac o sul processore, più di cinque
  ore su una scheda grafica. Il tempo per crearlo compare sempre solo quando è noto.

## 0.10.3

* **Il tempo per creare un libro è di nuovo giusto:** la 0.10.2 teneva una sola velocità misurata per ogni modo di
  leggere, così dopo un libro in ucraino letto da HolosTTS, circa 50 volte più veloce del tempo reale, un libro in
  inglese letto da OmniVoice mostrava minuti invece di ore. Ora una velocità misurata vale solo per lo stesso modello,
  la stessa qualità, voce e lingua e lo stesso numero di voci; con altre impostazioni Libro mostra la stima in base alla
  scheda grafica finché non è stato letto un capitolo. Senza capitoli scelti non mostra alcun tempo.
* **Riavvio dopo un aggiornamento:** la voce dell'AppImage nel menu punta alla nuova versione appena è installata, anche
  quando l'aggiornamento si installa alla chiusura, e l'app riavviata aspetta che la vecchia si chiuda invece di non
  aprirsi, come succedeva a volte.

## 0.10.2

* **L'installazione funziona in cartelle con spazi:** l'installazione del motore vocale e dei modelli vocali falliva
  con «File not found» quando Mimvox o la sua cartella dei dati si trovava in un percorso con uno spazio, come
  `D:\Program Files`. Corretto su Windows, macOS e Linux.
* **Altri percorsi con caratteri insoliti:** le foto con `%` nel nome o nella cartella ora si vedono ed entrano nei
  video; **Mostra nella cartella** su Windows seleziona il file anche quando il percorso contiene spazi o virgole; il
  programma di disinstallazione trova una cartella dei dati con lettere non ASCII, come `D:\Тарас\mimvox`; anche le
  voci dei personaggi partono da cartelle del genere; la voce dell'AppImage nel menu di Linux avvia l'app anche quando
  la cartella home ha un `%` nel nome.
* **Su Linux ffmpeg arriva da GitHub:** se ffmpeg non è installato, l'installazione scarica una build portatile. Il
  sito da cui arrivava spesso non rispondeva in tempo e quel passaggio falliva; ora l'installazione usa le stesse
  build di Windows.
* **Quanto dura un lavoro, prima che inizi:** Libro mostra il tempo per creare i capitoli scelti, prima in base alla
  scheda grafica o al processore e, appena un capitolo è stato letto, in base alla velocità reale di questo computer.
  Parla lo mostra accanto al numero di parole quando il parlato supera un minuto, Addestra dice quanto è durato un
  addestramento su questo computer e Modifica lo indica prima di un doppiaggio in base ai risultati precedenti.
* **Una lista d'attesa per una licenza a pagamento unico in arrivo:** Libro (per lavori di oltre 30 minuti), Addestra
  e l'avviso «Nessuna GPU trovata» hanno una riga con **Iscriviti alla lista d'attesa**, che apre una pagina web;
  l'app di per sé non invia nulla. **Non mostrare più** nasconde la riga per sempre. Mimvox resta gratuito.
* **OmniVoice parla sei lingue in più:** ebraico, malese, tagalog, khmer, lao e birmano, che quindi funzionano senza
  VoxCPM2 o Chatterbox. Se VoxCPM2 è installato, Auto e Design lo scelgono comunque per ebraico, khmer, lao e birmano,
  perché in queste lingue parla in modo più chiaro.
* **Anche le note di rilascio seguono il cambio di lingua:** fino al riavvio, la finestra Aggiornamenti mostrava le
  note nella lingua con cui l'app era stata avviata. Ora cambiano subito anche i titoli nel lettore, le note di
  registrazione, i messaggi del setup e dell'addestramento e l'errore sulla porta dell'API.

## 0.10.1

* **Rimuovere il rumore di fondo da una ripresa registrata:** una ripresa salvata ha un selettore **Originale | Senza
  rumore** accanto ad **Ascolta**. **Senza rumore** usa una copia senza il rumore di fondo per l'addestramento, la clip
  di riferimento e Parla; **Originale** riporta la registrazione com'era. Il rumore viene rimosso mentre registri
  (DPDFNet2 di Ceva, basato su DeepFilterNet, un modello da 10 MB che gira sul processore), così la copia è pronta
  appena ti fermi, anche su un computer senza scheda grafica. Se cambi mentre la ripresa è in riproduzione, l'ascolto
  prosegue dallo stesso punto, così è facile confrontare le due. Il componente facoltativo **Rimozione del rumore
  migliore** in Impostazioni > Moduli dà copie più pulite (Inworld Voice Isolator), create la prima volta che premi
  **Senza rumore**. Questa versione richiede un aggiornamento dell'installazione.
  Su macOS 13 funziona solo **Rimozione del rumore migliore**, perché DPDFNet2 richiede macOS 14.
* **Il parlato generato è contrassegnato come creato dall'IA:** tutto il parlato che generano Parla, Libro, Modifica e
  Design (anche tramite l'API e MCP) porta una filigrana non udibile (Perth di Resemble AI), e i suoi file un tag
  «AI-generated with Mimvox», che resta nelle esportazioni e nei video.
* **L'addestramento non viene più fermato per mancanza di memoria quando ce n'è in abbondanza:** su Linux un breve
  blocco, per esempio mentre un addestramento salva i progressi, contava come memoria insufficiente anche con gran parte
  della RAM libera. Ora Mimvox ferma un modello solo quando il computer deve anche rileggere memoria dal disco.
* **OmniVoice può usare una nuova voce su schede come la GTX 1650:** lì il controllo di una nuova clip di riferimento
  falliva, perché i pesi a mezza precisione di Whisper danno risultati non validi su queste schede. Ora Whisper viene
  rieseguito a precisione piena e la mantiene per il resto della sessione.
* **MCP elenca i modelli:** il nuovo strumento `list_models` restituisce ogni modello di clonazione vocale installato
  con le sue lingue e i segni vocali che usa. Gli strumenti per i libri e per Ripronuncia indicano che i segni
  funzionano anche lì, e ora gli strumenti chiamano Redub come l'app: Edit (Modifica).
* **Cambiare la lingua dell'app cambia tutti i testi in una volta:** le schede di registrazione si ricaricano nella
  nuova lingua, le vecchie righe di errore spariscono e i passaggi del setup mostrano i loro nomi nella nuova lingua.
* **Auto torna nell'elenco dei modelli di Parla per l'ucraino:** con HolosTTS installato, l'elenco mostrava HolosTTS ma
  non Auto.
* **I testi restano lontani dai bordi:** una parte di registrazione con un titolo su due righe ha spazio sopra e sotto,
  e il pulsante di esportazione della scheda Risultati di Parla resta dentro la scheda in ogni lingua.

## 0.10.0

* **L'app in 15 lingue:** un pulsante con la bandiera nella barra superiore sceglie la lingua: inglese, ucraino, russo,
  tedesco, francese, spagnolo, italiano, giapponese, cinese semplificato, portoghese brasiliano, coreano, hindi, turco,
  polacco e indonesiano. Al primo avvio viene scelta la lingua del sistema. Ogni schermata la segue: il setup, Voce,
  Parla, Libro, Modifica, Design, Impostazioni, il lettore, gli aggiornamenti, le finestre dei file, i messaggi di
  errore e i messaggi del motore vocale stesso (errori, passaggi del setup, note di registrazione, livelli di lettura e
  preset). Le descrizioni di Design per VoxCPM2 restano in inglese, perché le legge il modello. I client dell'API e di
  MCP restano in inglese, a meno che non chiedano un'altra lingua con `engine.language`.
* **Note di rilascio nella tua lingua:** la finestra Aggiornamenti e la proposta di aggiornamento mostrano le note di
  ogni versione nella lingua dell'app.
* **Voce del menu e richiesta del microfono tradotte:** la voce dell'app nel menu di Linux e la domanda di macOS per
  l'accesso al microfono seguono la lingua del sistema nelle stesse 15 lingue.
* **Il README in 15 lingue,** ognuno con i propri pulsanti di download; una barra delle lingue sotto il titolo passa
  dall'una all'altra.
* **Ogni testo entra nella finestra più piccola:** in tutte le 15 lingue a 1040×620, i titoli delle modalità di
  Modifica vanno a capo su due righe invece di invadere la scheda successiva, Libro tiene in vista i pulsanti Leggi il
  libro e Pausa (la parte delle voci scorre), il menu delle lingue scorre invece di uscire dalla finestra, il menu di
  esportazione mostra tutti i controlli delle foto e i testi che venivano tagliati con «…» ora vanno a capo. Un test
  controlla ogni schermata in ogni lingua a quella dimensione.
* **Segni vocali per ogni modello:** scrivi `[laugh]`, `[sigh]`, `[oh]`, `[ah]` o `[hmm]` per un suono, `[whisper]`,
  `[shout]`, `[sad]`, `[happy]` o `[angry]` per leggere il resto della frase in quello stile, e `[slow]` o `[fast]` per
  la sua velocità. Il pulsante **Segni** in Parla li inserisce e dice quali gruppi il modello scelto non usa e quale
  modello invece li usa; sono evidenziati nel testo, e una riga sotto elenca i segni che il modello ignora. Gli stessi
  segni funzionano in Libro, Modifica, nell'API e in MCP ([#213](https://github.com/tarpetos/mimvox/issues/213)).
* **Una guida in Parla:** **Come funzionano i segni**, nell'elenco dei Segni, spiega i segni, l'accento delle parole
  (`+` prima della vocale accentata) e i fonemi di OmniVoice, con un esempio per ciascuno; la sua freccia riporta
  all'elenco. Il conteggio delle parole e la durata del parlato sono passati alla riga sotto la casella di testo e
  **Apri file di testo** è diventato un'icona, così la riga sopra il testo entra in ogni lingua.
* **Parla si accorge del testo in un'altra lingua:** quando il testo sembra in una lingua diversa da quella scelta, una
  riga sotto **Lingua** lo segnala, e **Cambia** sceglie la lingua del testo.
* **Quattro schede:** Voce (Registra e Addestra dietro un selettore «1 Registra | 2 Addestra», con l'avanzamento
  dell'addestramento sulla scheda), Parla, Modifica (prima Redub), Design; le schede sono larghe quanto i loro nomi in
  ogni lingua.
* **Un video si riproduce nella barra del lettore:** la sua immagine è una miniatura accanto al titolo in ogni
  schermata. Un clic la mostra in grande, dove un clic mette in pausa o riprende; Esc, un clic accanto o un'altra
  scheda la rimettono al suo posto. Un doppio clic (o il pulsante dello schermo intero) mostra solo l'immagine su tutto
  lo schermo; Esc ne esce.
* **Volume nella barra del lettore:** un cursore e un pulsante per disattivare l'audio; il livello viene conservato
  per il prossimo avvio.
* **I messaggi non coprono più i pulsanti:** ora un messaggio compare sotto la barra superiore; prima copriva per
  qualche secondo Genera e gli altri pulsanti in fondo a una schermata.
* **Modifica senza voce:** la riga che ti chiede di aggiungere una voce va a capo invece di finire sotto il pulsante
  principale.
* **La modalità Libro resta rapida con i libri lunghi:** vengono costruiti solo i capitoli vicini alla parte visibile
  dell'elenco, e l'hash dei capitoli di un libro letto non viene più ricalcolato a ogni ridisegno. Con un libro di 46
  capitoli, ridisegnare Parla richiede 0,85 ms invece di 1,3-2,1 ms, e il puntatore che ci si muove sopra 0,35 ms per
  fotogramma invece di 0,5. Le build di sviluppo compilano le dipendenze ottimizzate, il che le rende circa tre volte
  più veloci.
* **Un Mac carico fa girare i modelli invece di fermarli:** con molti programmi aperti, macOS sposta la loro memoria
  inattiva nello swap mentre un modello si carica, e per questo Mimvox fermava OmniVoice con il 30% della RAM
  disponibile, così niente poteva parlare. Ora un modello viene fermato solo quando il Mac rilegge la memoria dallo
  swap, che è il momento in cui rallenta. Su un Mac da 24 GB con Chrome, Telegram e Cursor aperti, OmniVoice torna a
  parlare; accanto a un programma che tiene occupati 13 GB viene comunque fermato entro un secondo.
