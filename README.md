**English** | [Español](docs/README.es.md)

# SleeveSync: Automatic Light Show

![SleeveSync](docs/SleeveSync-full.gif)

Music-reactive WLED and OpenRGB lighting, colored by your album art.

SleeveSync listens to what your computer is playing, takes the colors from the song's cover and builds the light show for you.

## Features

- Effects that react to the beat in real time
- Colors picked up instantly from the album art
- Effects chosen by genre, changing with every song
- Effect speed that can follow the rhythm of the song
- Optional rhythm variations: effects layered on top when the rhythm and volume rise, different for each song and chosen by you (may flash)
- Genre correction per song, and editable effects for each genre
- Built-in player controls with progress bar and volume
- Global keyboard shortcuts
- Several WLED controllers at once, with a segment editor
- OpenRGB support for PC components and peripherals
- Profiles, effect groups and per-song favorites
- Optional Spotify API support
- English and Spanish interface

## How it works
![How SleeveSync works](docs/SleeveSync-demo.gif)

Full guide in the [wiki](https://github.com/ElKetemo/SleeveSync/wiki).

## Download

1. Download `SleeveSync-Setup.exe` from [Releases](https://github.com/ElKetemo/SleeveSync/releases).
2. Run it. If Windows shows "Windows protected your PC", click **More info → Run anyway** (the installer is not signed).

You don't need Python.

## What you need

- Windows
- A [WLED](https://install.wled.me) controller on your network, and/or [OpenRGB](https://openrgb.org)

### WLED

In *Config → LED Preferences* set your LED count and current limit. In *Config → Sync Interfaces* keep **Receive UDP realtime** enabled. Then add the controller's IP address in SleeveSync.

### OpenRGB

Start the **SDK Server** in OpenRGB, then enable OpenRGB in SleeveSync.

## Spotify (optional)

The current song and its cover are detected through Windows, so you don't need this. Use it if that doesn't work for you, or if you prefer Spotify's colors and genre. It requires Spotify Premium.

1. Create an app at the [Spotify developer dashboard](https://developer.spotify.com/dashboard).
2. Add `http://127.0.0.1:8888/callback` as a Redirect URI and enable **Web API**.
3. Paste your **Client ID** into SleeveSync's settings.

## Running from source

Requires Python 3.10 or later.

    pip install -r requirements.txt
    python src/app.pyw

The code includes Linux and macOS paths, but they are untested. macOS needs a virtual audio device such as BlackHole.

To build the `.exe` and the installer on Windows, install [Inno Setup 6](https://jrsoftware.org/isdl.php) and run `packaging\build.bat`.

## Resource Usage

The following table shows expected resource utilization while the application runs in the background with effects enabled and active reactivity.

**Test hardware:** AMD Ryzen 5 5500

| Process | CPU | Memory (RAM) | GPU | Network | Disk |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `SleeveSync.exe` | 0,1% | 71,3 MB | 0% | 0 Mbps | 0 MB/s |
| `engine.exe` | 0,6% | 44,3 MB | 0% | 0,2 Mbps | 0 MB/s |
| **Approximate total** | **0,7%** | **115,6 MB** | **0%** | **0,2 Mbps** | **0 MB/s** |

## Warning

Some effects flash rapidly (the *Flashes* group, excluded from automatic selection). The optional rhythm variations may also flash. Use them with care around people who are sensitive to flashing lights.

## License

[GPL-3.0](LICENSE)

## Disclaimer

SleeveSync is an independent project. It is not affiliated with, endorsed by or sponsored by WLED, OpenRGB or Spotify. All names and trademarks belong to their respective owners.
