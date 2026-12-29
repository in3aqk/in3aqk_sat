"""Lingua dell'interfaccia: i testi nel codice sono in italiano, qui c'e' la versione inglese."""
LANGS = {"en": "English", "it": "Italiano"}
lang = "en"


def set_lang(code):
    global lang
    lang = code if code in LANGS else "en"


def L(it, en):
    """Sceglie tra due testi, per le frasi con valori all'interno."""
    return it if lang == "it" else en


def T(text):
    """Traduce un testo fisso; se manca la traduzione resta com'e'."""
    return text if lang == "it" else EN.get(text, text)


EN = {
    # nomi usati dal motore
    "SO": "SW", "O": "W", "NO": "NW", "ricevo": "open", "non ricevo": "blocked",
    "Lineare SSB": "SSB linear", "Digitale": "Digital", "Telemetria": "Telemetry",
    "Non ricevibile": "Not workable", "Marginale": "Marginal", "Buono": "Good", "Ottimo": "Excellent",
    "67.0 Hz (attivazione 74.4 Hz)": "67.0 Hz (arm with 74.4 Hz)",
    "Locatore non valido": "Invalid locator", "dato mancante": "data missing",
    "Dati AMSAT non disponibili: ": "AMSAT data not available: ",
    # mappe
    "in corso": "now",
    "Scarico attività AMSAT, orbite e frequenze…": "Downloading AMSAT activity, orbits and frequencies…",
    "Calcolo i passaggi…": "Computing passes…",
    "Rotella: zoom · trascina: sposta · doppio clic: ripristina": "Wheel: zoom · drag: move · double click: reset",
    "Marrone: monti · verde: utile nel lobo · arancione: utile ma fuori lobo":
        "Brown: mountains · green: usable in beam · amber: usable but off beam",
    "Marrone: monti · linea rossa: elevazione minima · verde: utile nel lobo · arancione: fuori lobo":
        "Brown: mountains · red line: minimum elevation · green: usable in beam · amber: off beam",
    "fuori lobo": "off beam",
    "Nomi dei monti": "Peak names", "Italiani, se esistono": "Italian, where available", "Locali": "Local",
    "Passa il mouse per leggere i valori in ogni direzione": "Move the mouse to read the values in each direction",
    "Uplink UHF, downlink VHF": "Uplink UHF, downlink VHF", "Uplink VHF, downlink UHF": "Uplink VHF, downlink UHF",
    # impostazioni
    "Solo U/v": "U/v only", "Solo V/u": "V/u only",
    "verso non preferito: un livello di qualità in meno": "non-preferred link: quality lowered by one level",
    "pronto": "ready", "in avvio": "starting", "Desktop remoto raggiungibile": "Remote desktop reachable",
    "IP desktop remoto": "Remote desktop IP", "per sapere quando è pronto, es. 192.168.1.2": "to know when it is ready, e.g. 192.168.1.2",
    "Suoni": "Sounds", "attivi": "on", "Preavviso": "Early warning",
    "Accendi": "Turn on", "Accensione PC via rete (Wake-on-LAN)": "Turn on a PC over the network (Wake-on-LAN)",
    "nome": "name", "facoltativo, es. 192.168.1.255": "optional, e.g. 192.168.1.255", "Indirizzo di rete": "Network address",
    "Indirizzo MAC non valido: servono 12 cifre esadecimali, per esempio 01:23:45:67:89:AB":
        "Invalid MAC address: 12 hexadecimal digits are needed, for example 01:23:45:67:89:AB",
    "Indirizzo di rete non valido": "Invalid network address",
    "Verso preferito": "Preferred link", "Nessuna preferenza": "No preference",
    "Prima uplink UHF, downlink VHF (U/v)": "Uplink UHF, downlink VHF first (U/v)",
    "Prima uplink VHF, downlink UHF (V/u)": "Uplink VHF, downlink UHF first (V/u)",
    "Impostazioni stazione": "Station settings", "Stazione": "Station", " m s.l.m.": " m a.s.l.",
    " m dal suolo": " m above ground", "Quota dal modello del terreno": "Altitude from terrain model",
    "Nominativo": "Callsign", "Locatore": "Locator", "Latitudine": "Latitude", "Longitudine": "Longitude",
    "Quota": "Altitude", "Altezza antenna": "Antenna height",
    "Antenne e rotore": "Antennas and rotator", "Puntamento": "Pointing", "Antenna": "Antenna", "lobo": "beam",
    "Rotore solo in azimut": "Azimuth rotator only", "Rotore in azimut ed elevazione": "Azimuth and elevation rotator",
    "Direttiva fissa, senza rotore": "Fixed directional, no rotator", "Omnidirezionale": "Omnidirectional",
    "Verticale / ground plane": "Vertical / ground plane", "Personalizzata": "Custom",
    "Elevazione massima del rotore": "Rotator maximum elevation", "Direzione (azimut)": "Direction (azimuth)",
    "Inclinazione fissa": "Fixed tilt",
    "Direzioni (auto = dai monti)": "Directions (auto = from terrain)",
    "«ricevo»: tolleranza sotto i monti": "“open”: tolerance below the ridge",
    "«non ricevo»: chiuso fino a": "“blocked”: closed up to",
    "Previsione e avvisi": "Prediction and alerts", " ore": " hours", " giorni": " days",
    " minuti prima": " minutes before", "Orizzonte temporale": "Prediction span",
    "Attività AMSAT ultimi": "AMSAT activity, last", " ascolti": " reports heard", "Attivo da almeno": "Active from at least", "Più attivi": "Most active",
    "Avviso": "Alert", "Avvisa da qualità": "Alert from quality",
    "TLE all'avvio": "TLE at startup", "scarica sempre": "always download",
    "Fonte TLE aggiuntiva": "Extra TLE source", "https://… (facoltativo)": "https://… (optional)",
    "Salva": "Save", "Annulla": "Cancel",
    "L'indirizzo deve iniziare con http:// o https://": "The address must start with http:// or https://",
    # stampa
    "Stampa passaggi in PDF": "Print passes to PDF", "Satelliti": "Satellites", "Tutti": "All", "Nessuno": "None",
    "Solo tipo…": "Only type…", "Passaggi": "Passes", "Da oggi": "From today", "Da domani": "From tomorrow",
    "Tutti i passaggi": "All passes", "Da marginale": "Marginal or better", "Da buono": "Good or better",
    "Solo ottimi": "Excellent only", "Anche quelli che coincidono": "Include overlapping passes",
    "Passaggi contemporanei a uno più importante, stampati in grigio":
        "Passes at the same time as a more important one, printed in grey",
    "Inizio": "Start", "Giorni": "Days", "Qualità": "Quality", "Ora AOS": "AOS hour", "dalle": "from", "alle": "to",
    "Cosa stampare": "What to print",
    "Oltre i 5 giorni gli orari possono spostarsi: ristampa con TLE aggiornati.":
        "Beyond 5 days times may drift: print again with fresh TLEs.",
    "Crea PDF…": "Create PDF…", "Seleziona almeno un satellite.": "Select at least one satellite.",
    "L'ora di inizio e quella di fine coincidono.": "Start and end hour are the same.",
    "Salva PDF": "Save PDF", "Tratto utile": "Usable part", "Frequenze downlink e uplink": "Downlink and uplink frequencies",
    "Tono (CTCSS)": "Tone (CTCSS)", "Doppler massimo": "Maximum Doppler",
    "Tabella finale con tutte le frequenze dei satelliti": "Final table with all satellite frequencies",
    "impossibile scrivere il file PDF": "cannot write the PDF file",
    # finestra principale
    "Aggiorna": "Refresh", "Scarica TLE aggiornati": "Download fresh TLEs", "Importa file TLE…": "Import TLE file…",
    "Aggiorna SatPC32 e PstRotator…": "Update SatPC32 and PstRotator…",
    "Aggiorna SatPC32 e PstRotator": "Update SatPC32 and PstRotator", "Sfoglia…": "Browse…",
    "Installa le liste IN3AQK…": "Install the IN3AQK lists…", "Installa le liste IN3AQK": "Install the IN3AQK lists",
    "Installa": "Install",
    "Punto di partenza per un PC nuovo: mette in SatPC32 e PstRotator frequenze, gruppi, nomi e preferiti di IN3AQK, "
    "poi scarica le orbite. Sostituisce le liste presenti, comprese le tue calibrazioni; dei file modificati resta una copia. "
    "Radio, porte e rotore restano da impostare. I programmi devono essere chiusi.":
        "Starting point for a new PC: puts the IN3AQK frequencies, groups, names and favourites in SatPC32 and PstRotator, "
        "then downloads the orbits. It replaces the current lists, including your calibrations; a copy of every changed file is kept. "
        "Radio, ports and rotor still have to be set. The programs must be closed.",
    "Cartella non trovata: indicala con Sfoglia": "Folder not found: choose it with Browse",
    "Aggiorna anche gruppi e frequenze": "Update groups and frequencies too",
    "Le orbite vengono sempre aggiornate. I gruppi sono rifatti con i satelliti attivi secondo AMSAT negli ultimi 30 giorni "
    "e si aggiungono le frequenze mancanti; quelle già presenti non cambiano. I programmi devono essere chiusi. "
    "Dei file modificati resta una copia.":
        "Orbits are always updated. Groups are rebuilt with the satellites active on AMSAT in the last 30 days and missing "
        "frequencies are added; existing ones do not change. The programs must be closed. "
        "A copy of every changed file is kept.",
    "Non è la cartella dati di SatPC32 (manca SatFiles.SQF o Doppler.SQF).":
        "This is not the SatPC32 data folder (SatFiles.SQF or Doppler.SQF is missing).",
    "Non è la cartella di PstRotator (manca PstRotator.exe).": "This is not the PstRotator folder (PstRotator.exe is missing).",
    "Scegli almeno un programma.": "Choose at least one program.",
    "Rimuovi TLE importati": "Remove imported TLEs", "Impostazioni": "Settings", "Stampa PDF": "Print PDF",
    "Info": "About", "Tutti i tipi": "All types", "In ordine di orario": "Sort by time",
    "In ordine di priorità": "Sort by priority", "Orari UTC": "UTC times",
    "Fra": "In", "El max": "Max el", "Durata": "Duration", "Utile da": "Usable from",
    "Utile a": "Usable to", "Note": "Notes", "Modo": "Mode", "Priorità": "Priority", "Punteggio": "Score",
    "Sentito": "Heard", "Solo telemetria": "Telemetry only", "Non sentito": "Not heard", "Ultimo ascolto": "Last heard",
    "Tono": "Tone", "Età TLE": "TLE age", "Con le tue antenne": "With your antennas",
    "Prossimi passaggi": "Upcoming passes", "Attività AMSAT": "AMSAT activity", "Invertente": "Inverting",
    "Tuo impianto": "Your station", "Descrizione": "Description",
    "Cerca satellite, modo o frequenza…": "Search satellite, mode or frequency…", "Frequenze": "Frequencies",
    "Ora": "Time", "Azimut": "Azimuth", "Elevazione": "Elevation",
    "Distanza km": "Range km", "Segnale dB": "Signal dB", "Utile": "Usable", "Orizzonte 360°": "360° horizon",
    "Vista polare": "Polar view",
    "Errore: ": "Error: ", "Dati non disponibili": "Data not available",
    " · senza orbita valida: ": " · no valid orbit: ", " · ATTENZIONE: ": " · WARNING: ",
    "Orbita non disponibile": "Orbit not available", "No: fuori da VHF/UHF": "No: outside VHF/UHF",
    "Solo ascolto": "Receive only", "Sì": "Yes", "sì": "yes", "no": "no",
    "Solo ascolto (uplink fuori banda)": "Receive only (uplink out of band)",
    "Ricezione e trasmissione": "Receive and transmit", "Solo ricezione": "Receive only",
    "Ascolto fuori banda antenne": "Listening outside antenna bands",
    "Mostra anche i non attivi": "Show inactive too",
    "Aggiunge i satelliti non sentiti o con sola telemetria nel periodo":
        "Adds satellites not heard, or with telemetry only, in the period",
    
    "equipaggio 145.800": "crew 145.800", "tono ": "tone ", "in ombra: AO-7 spento": "in eclipse: AO-7 off",
    "in ombra: spento": "in eclipse: off", "con interruzione": "with a gap", "coincide con ": "overlaps ",
    "Nessun passaggio con questi filtri": "No passes with these filters",
    "Punta a": "Point to", "Tempo utile": "Usable time",
    "Clic su un passaggio per i dettagli": "Click a pass for the details",
    "%H:%M:%S locale  ·  ": "%H:%M:%S local  ·  ",
    "Nessun passaggio consigliato nel periodo": "No recommended pass in this period",
    "Importa TLE": "Import TLE", "TLE (*.txt *.tle);;Tutti i file (*)": "TLE (*.txt *.tle);;All files (*)",
    "Nessun TLE valido nel file.": "No valid TLE in the file.",
    " · in grigio chi coincide con un passaggio più importante": " · grey: overlaps a more important pass",
    "Nessun passaggio con questi criteri.": "No passes match these criteria.",
    "Frequenze dei satelliti (MHz)": "Satellite frequencies (MHz)",
}
