<img src="data/icon.png" width="96" align="right" alt="">

# in3aqk_sat

Pass prediction for the amateur radio satellites that are actually active, computed for a station in a valley
with configurable antennas: azimuth only or azimuth/elevation rotator, fixed or omnidirectional. Interface built with PySide6 (Qt 6), in English and Italian.

[Versione italiana](README.it.md)

![IN3AQK Sat](docs/main.png)

## Getting started

- **Windows**: `in3aqk_sat-…-windows-setup.exe` from the *Releases* page
- **Linux (Debian, Ubuntu, Mint)**: `sudo apt install ./in3aqk_sat-…-linux-amd64.deb`; other distributions can use the `.tar.gz`
- **macOS**: open the `.dmg` from the *Releases* page (`apple-silicon` for M1 and later, `intel` for older Macs) and drag *IN3AQK Sat* to Applications.
  From source: double click `avvia.command` (needs Python 3.11 or later)

The installers are not signed. On Windows SmartScreen may show a warning (*More info → Run anyway*). On a Mac the first start is blocked:
go to *System Settings → Privacy & Security* and choose *Open Anyway*.

## Features

- Reads the reports of the last days from [status.amsat.org](https://status.amsat.org) and follows only the satellites
  heard often enough (10 reports in 3 days by default). Telemetry-only and silent satellites are left out.
- The ISS is always listed, whatever its activity or pass quality. For it the program also checks the receptions of the SatNOGS network, in every mode.
- Downloads orbits from AMSAT, CelesTrak and SatNOGS and uses the most recent. New TLEs are downloaded at every start (can be turned off); the **TLE** menu refreshes them or imports a file.
- On Windows it also updates **SatPC32** and **PstRotator** (**TLE** menu): orbits, groups with the satellites active in the last 30 days and missing frequencies, with every mode of each satellite: voice first, then beacon, telemetry and the rest.
  Existing frequencies do not change and a copy of every changed file is kept. It first checks that the programs are present and closed, otherwise nothing is changed.
- On a new PC **TLE → Install the IN3AQK lists** puts the starting lists (`data/station`) in both programs: frequencies, groups, names and favourites. Radio, ports and rotor are set by hand.
- Lists passes with AOS, TCA, LOS, azimuth, maximum elevation, duration, frequencies, tone and Doppler, with advance alerts.
- The list shows only the essentials; click a pass to open a window with all its details.
- Shows all frequencies of each satellite: downlink, uplink, tone, mode, baud rate.
- Pass details show the frequency at which the beacon is received right now, corrected for Doppler; for slow BPSK also the USB dial setting.
- Shows the other name of each satellite too, when it has one: *AO-73 (FUNCUBE-1)*.
- Priority: ISS, then the preferred link direction, then SSB linear, digital, FM. By default satellites with UHF uplink and VHF downlink (U/v) come first,
  because transmitting on 144 MHz often disturbs reception on 435 MHz; change it in *Settings*. Passes overlapping a more important one are shown in grey.
- Prints the passes of the next days to PDF, choosing satellites, quality, hours and data to include.
- Sounds: a chime before a pass, *SAT* in Morse when the satellite becomes workable, *PC* in Morse when the PC is ready. They can be turned off.
- Turns on a PC over the network (Wake-on-LAN): enter its MAC address in *Settings* and a button appears.
  With its IP address too, the button tells when the PC is ready for remote desktop (port 3389).
- World map and 360° horizon with the mountains and the minimum satellite elevation in each direction.
  The horizon shows the names of the peaks actually visible from the station; hover to read name, height and distance.
  Peak names are Italian where available, or the local ones: choose in *Settings*.

## How a pass is judged

1. **Mountains**: horizon computed from a terrain model up to 80 km.
2. **Optional overrides**: every direction is *auto* by default; it can be forced to *open* or *blocked* in the settings.
3. **Antenna**: gain and beamwidth of each band and type of pointing, all set in *Settings*, plus the effect of distance.
   Default: 5 element VHF and 8 element UHF Yagi with azimuth rotator only. The listed gains are typical values, in dBi (dBd + 2.15).

| Quality | Usable time |
|---|---|
| Excellent | at least 6 minutes inside the −3 dB beam, with a good signal |
| Good | at least 3 minutes |
| Marginal | at least 1 minute |

Satellites using the opposite of the preferred link direction (V/u by default) lose one level. The ISS is exempt.

This is an estimate: buildings, trees, local noise and polarization are not considered.

## Building the installers

`git tag v1.2.3 -m "v1.2.3" && git push --tags`: GitHub Actions builds, tests and publishes the packages.

## License and credits

Author: **IN3AQK**. Open source under the [MIT license](LICENSE): free to use, modify and redistribute,
keeping the copyright notice. The interface uses Qt / PySide6 (LGPL v3).

Satellite status data: AMSAT, https://status.amsat.org (CC BY 4.0). Orbits: AMSAT, CelesTrak, SatNOGS.
Frequencies and other names: SatNOGS DB (CC BY-SA 4.0). Terrain: Terrain Tiles on AWS.
Peak names: © OpenStreetMap contributors (ODbL). Map: Natural Earth.
