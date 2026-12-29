<img src="data/icon.png" width="96" align="right" alt="">

# in3aqk_sat

Previsione dei passaggi dei satelliti radioamatoriali davvero attivi, calcolata per una stazione in valle
con antenne configurabili: rotore solo in azimut o anche in elevazione, fisse o omnidirezionali. Interfaccia in PySide6 (Qt 6), in inglese e italiano
(si cambia da *Settings → Language / Lingua*).

[English version](README.md)

![IN3AQK Sat](docs/main.png)

## Avvio

- **Windows**: `in3aqk_sat-…-windows-setup.exe` dalla pagina *Releases*
- **Linux (Debian, Ubuntu, Mint)**: `sudo apt install ./in3aqk_sat-…-linux-amd64.deb`; per le altre distribuzioni c'è il `.tar.gz`
- **macOS**: aprire il `.dmg` dalla pagina *Releases* (`apple-silicon` per M1 e successivi, `intel` per i Mac precedenti) e trascinare *IN3AQK Sat* in Applicazioni.
  Dal sorgente: doppio clic su `avvia.command` (serve Python 3.11 o successivo)

Gli installer non sono firmati. Su Windows SmartScreen può mostrare un avviso (*Ulteriori informazioni → Esegui comunque*). Sul Mac il primo avvio
viene bloccato: aprire *Impostazioni di Sistema → Privacy e sicurezza* e scegliere *Apri comunque*.

## Cosa fa

- Legge da [status.amsat.org](https://status.amsat.org) i rapporti degli ultimi giorni e segue solo i satelliti
  sentiti abbastanza spesso (di base 10 ascolti in 3 giorni). Esclude quelli spenti o con sola telemetria.
- La ISS è sempre in elenco, qualunque sia la sua attività o la qualità del passaggio. Per lei controlla anche le ricezioni della rete SatNOGS, in tutti i modi.
- Scarica le orbite da AMSAT, CelesTrak e SatNOGS e usa la più recente. A ogni avvio scarica TLE nuovi (si può disattivare); dal menu **TLE** si aggiornano o si importa un file.
- Su Windows aggiorna anche **SatPC32** e **PstRotator** (menu **TLE**): orbite, gruppi con i satelliti attivi negli ultimi 30 giorni e frequenze mancanti, con tutti i modi di ogni satellite: prima la fonia, poi beacon, telemetrie e il resto.
  Le frequenze già presenti non cambiano e dei file modificati resta una copia. Prima controlla che i programmi siano presenti e chiusi, altrimenti non modifica nulla.
- Su un PC nuovo **TLE → Installa le liste IN3AQK** mette nei due programmi le liste di partenza (`data/station`): frequenze, gruppi, nomi e preferiti. Radio, porte e rotore si impostano a mano.
- Elenca i passaggi con AOS, TCA, LOS, azimut, elevazione massima, durata, frequenze, tono e Doppler, e avvisa in anticipo.
- L'elenco mostra solo l'essenziale: un clic sul passaggio apre la finestra con tutti i dettagli.
- Per ogni satellite mostra tutte le frequenze: downlink, uplink, tono, modo, baud.
- Nei dettagli del passaggio mostra la frequenza a cui si riceve il beacon in quel momento, corretta per il Doppler; per il BPSK lento anche la sintonia in USB.
- Accanto al nome di ogni satellite riporta l'altro nome, se esiste: *AO-73 (FUNCUBE-1)*.
- Priorità: ISS, poi il verso preferito, poi lineari SSB, digitali, FM. Di partenza vengono prima i satelliti con uplink UHF e downlink VHF (U/v),
  perché trasmettere in 144 MHz spesso disturba la ricezione in 435 MHz; si cambia nelle *Impostazioni*. Chi coincide con un passaggio più importante appare in grigio.
- Stampa in PDF i passaggi dei giorni successivi (A4 orizzontale, da 1 a 10 giorni), scegliendo satelliti,
  tipi, qualità, fascia oraria e dati da stampare: frequenze, toni, Doppler, note.
- Suoni: un segnale prima del passaggio, *SAT* in Morse quando il satellite diventa ricevibile, *PC* in Morse quando il PC è pronto. Si possono disattivare.
- Accende un PC via rete (Wake-on-LAN): basta inserire il suo indirizzo MAC nelle *Impostazioni* e compare il pulsante.
  Con anche il suo indirizzo IP, il pulsante dice quando il PC è pronto per il desktop remoto (porta 3389).
- Mostra la mappa mondiale e l'orizzonte a 360° con i monti e l'elevazione minima del satellite in ogni direzione.
  L'orizzonte riporta i nomi delle cime davvero visibili dalla stazione; col mouse si leggono nome, quota e distanza.
  I nomi sono quelli italiani, se esistono, oppure quelli locali: si sceglie nelle *Impostazioni*.

## Come decide se un passaggio è ricevibile

1. **Monti**: profilo calcolato dal modello del terreno fino a 80 km.
2. **Correzioni facoltative**: di base ogni direzione è *auto* (decide il calcolo); nelle impostazioni si può forzare *ricevo* o *non ricevo*.
3. **Antenna**: guadagno e lobo di ogni banda e tipo di puntamento, tutto in *Impostazioni*, più l'effetto della distanza.
   Di partenza: Yagi 5 elementi VHF e 8 UHF con rotore solo in azimut. I guadagni in elenco sono valori tipici, in dBi (dBd + 2,15).

| Qualità | Tempo utile |
|---|---|
| Ottimo | almeno 6 minuti dentro il lobo a −3 dB, con buon segnale |
| Buono | almeno 3 minuti |
| Marginale | almeno 1 minuto |

I satelliti nel verso opposto a quello preferito (di partenza V/u) perdono un livello. La ISS è esclusa dalla regola.

È una stima: non considera edifici, alberi, rumore locale né polarizzazione.

## Creare gli installer

`git tag v1.2.3 -m "v1.2.3" && git push --tags`: GitHub Actions costruisce, prova e pubblica i pacchetti nella release.

## Licenza e crediti

Autore: **IN3AQK**. Software open source con [licenza MIT](LICENSE): si può usare, modificare e ridistribuire
liberamente, mantenendo la nota di copyright. L'interfaccia usa Qt / PySide6 (LGPL v3).

## Dati

Stato satelliti: AMSAT, https://status.amsat.org (CC BY 4.0). Orbite: AMSAT, CelesTrak, SatNOGS.
Frequenze e altri nomi: SatNOGS DB (CC BY-SA 4.0). Terreno: Terrain Tiles su AWS.
Nomi dei monti: © OpenStreetMap (ODbL). Mappa: Natural Earth.
