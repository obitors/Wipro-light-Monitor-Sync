<h1 align="center">Wipro Light Sync</h1>

<p align="center">
  Make a Wipro Wi-Fi smart batten follow the colours on your monitor.<br>
  Runs on your local network, with a desktop app that sets itself up.
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Tested on macOS" src="https://img.shields.io/badge/tested%20on-macOS-lightgrey">
  <img alt="Built with PySide6" src="https://img.shields.io/badge/UI-PySide6%20(Qt)-41cd52">
  <img alt="Tuya local protocol" src="https://img.shields.io/badge/protocol-Tuya%20LAN%203.x-ff4800">
</p>

<p align="center">
  <img src="docs/images/sync.png" alt="The sync screen: a live colour preview, a start/stop button and tuning sliders" width="440">
</p>

## Why

I wanted my Wipro smart batten to react to what is on my monitor, the way
dedicated bias-lighting kits do. Wipro's smart lights are built on the Tuya
platform, and Tuya devices accept commands directly over the local network.
This project uses that to drive the light from whatever is on screen.

## What it does

- **Screen sync.** Captures the monitor, picks one colour, and sends it to the
  light up to 20 times a second.
- **Guided setup.** A three-step wizard finds the light on your network,
  fetches its key, and tests the connection. No config files to edit.
- **Live tuning.** Brightness, colour strength, smoothness and speed sliders
  apply while the sync is running.
- **Local control.** Colour updates go straight from your computer to the
  light over Wi-Fi. The Tuya cloud is contacted once, during setup, to get the
  light's key.
- **Leaves things as it found them.** Stopping the sync or closing the window
  restores the light's previous state.
- **One command to run.** `./start.sh` installs what it needs and opens the app.

## Quick start

```sh
git clone https://github.com/obitors/Wipro-light-Monitor-Sync.git
cd Wipro-light-Monitor-Sync
./start.sh
```

That is the whole install. The script needs either
[uv](https://docs.astral.sh/uv/) or Python 3 on the machine; it fetches
everything else on first run and opens the app.

You also need:

- A Wipro Wi-Fi smart light, already added in the Wipro Next Smart Home app
  (or Tuya's Smart Life app).
- The computer and the light on the same Wi-Fi network.
- A free [Tuya developer account](https://iot.tuya.com), used once in setup.

## Setup, step by step

The first launch opens a short wizard.

<table>
  <tr>
    <td width="33%"><img src="docs/images/setup-1-find.png" alt="Step 1: scan the network and pick the light"></td>
    <td width="33%"><img src="docs/images/setup-2-key.png" alt="Step 2: fetch the light's local key from Tuya"></td>
    <td width="33%"><img src="docs/images/setup-3-test.png" alt="Step 3: test the light"></td>
  </tr>
  <tr>
    <td valign="top"><b>1. Find your light</b><br>Press <i>Scan for lights</i> and pick yours. The app listens for the broadcasts Tuya devices send on the local network and fills in the address, ID and protocol version.</td>
    <td valign="top"><b>2. Get the light's key</b><br>Each light encrypts its local traffic with a key that only Tuya's cloud hands out. Create a cloud project on the Tuya developer site, link your app account by scanning a QR code, and paste the project's Access ID and Secret. The app fetches the key.</td>
    <td valign="top"><b>3. Test</b><br>The light turns red, green, blue, then white, and goes back to how it was. <i>Finish</i> unlocks once the connection works, and the sync starts.</td>
  </tr>
</table>

The Access ID and Secret are used for that one request and are not written to
disk. The light's key is saved in `config.toml`, which git ignores.

<details>
<summary><b>Linking your app account on the Tuya site, in detail</b></summary>

1. Sign up at <https://iot.tuya.com> and go to **Cloud > Development > Create
   Cloud Project**. Choose **Smart Home** for industry and development method,
   and the data centre for your region (India Data Center for accounts
   registered in India).
2. On the API services screen, keep **IoT Core** and **Authorization**
   selected.
3. Open the project, then **Devices > Link App Account > Add App Account**.
   A QR code appears.
4. In the phone app, open the **Profile** tab and tap the scan icon in the top
   corner. Scan the code and confirm.
5. Copy the **Access ID** and **Access Secret** from the project's
   **Overview** tab into the app.

If the device list stays empty after linking, the project is almost always on
the wrong data centre. If the Wipro app will not scan the code, remove the
light from it, pair it with the **Smart Life** app, and link that instead.
Tuya renames these menus from time to time, so the labels may differ slightly.

</details>

## How it works

<p align="center">
  <img src="docs/images/how-it-works.svg" alt="Pipeline: capture the screen, reduce it to one colour, shape brightness and smooth it, send it to the light over local Wi-Fi" width="900">
</p>

1. **Capture.** [mss](https://github.com/BoboTiG/python-mss) grabs the monitor
   and the frame is cut down to a thumbnail about 96 pixels wide, which is
   plenty for choosing a single colour.
2. **Pick one colour.** A plain average of a busy screen comes out grey. The
   default *vivid* mode weights each pixel by how saturated and bright it is,
   so the colourful parts of the picture decide the hue, while overall
   brightness still follows the whole frame. A small bright logo on a black
   screen does not light the room up.
3. **Shape and smooth.** A brightness curve lifts dark and mid-level scenes,
   since coloured LEDs are much dimmer than a monitor. Time-based exponential
   smoothing removes flicker and behaves the same at any frame rate.
4. **Send.** [tinytuya](https://github.com/jasonacox/tinytuya) speaks the Tuya
   local protocol over a persistent connection. Updates that would not be
   visible are skipped.

Measured on the development setup (Apple M4, 1920 x 1080 monitor, Wipro batten
on protocol 3.5): about 21 ms to capture a frame and about 36 ms for the light
to acknowledge an update.

## Tuning

| Slider | What it changes |
| --- | --- |
| **Brightness** | How strongly dark and mid-level scenes are lifted |
| **Dark screen level** | How bright the light stays when the screen is black |
| **Colour strength** | Saturation boost; higher is punchier |
| **Smoothness** | Fade time between colours; lower reacts faster, higher is calmer |
| **Speed** | Updates per second, from 5 to 30 |

*Colour* switches between **Vivid** and **Average**, and *Screen* picks the
monitor on multi-display setups. Changes apply immediately and are saved.

## Command line

The app is the default. The same engine runs without a window:

```sh
./start.sh run              # sync using the saved settings, Ctrl-C to stop
./start.sh run --dry-run    # preview colours in the terminal, no light needed
./start.sh scan             # find lights on the network
./start.sh test             # cycle red, green, blue, white
./start.sh status           # print the light's raw state
./start.sh monitors         # list monitor numbers
```

[`config.example.toml`](config.example.toml) documents every setting.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| The light sits on one colour | On macOS, give Screen Recording permission to the app you launch from (for example Terminal): System Settings > Privacy & Security > Screen & System Audio Recording. Without it macOS only hands over the wallpaper. The app warns you when it is off. |
| "Check device key or version" | The local key or protocol version is wrong. Re-pairing a light in any app gives it a new key, so run setup again. |
| The light cannot be reached | Close the phone app, because many Tuya lights accept one local connection at a time. Routers also reassign addresses; re-run the scan, or reserve an address for the light. |
| The scan finds nothing | The light must be powered, already set up in the phone app, and on the same network as the computer. Guest networks often block device discovery. |
| Colours lag or flicker | Lower *Speed*, then raise *Smoothness*. |

## Limitations

- Tested on macOS with one RGB batten on Tuya protocol 3.5. Other Tuya-based
  RGB lights should work but have not been tried. On Windows, install uv and
  run `uv run python -m lightsync`; this is untested.
- The light shows one colour for the whole screen. There are no per-zone
  effects, because a batten is a single light source.
- Coloured LEDs in these battens are weaker than the white ones, so sync mode
  cannot reach the light's normal white brightness.
- White-only battens fall back to matching brightness and warm or cool tone.
- Video protected by DRM is blacked out in screen captures by the operating
  system, so the light will not follow it.

## Project layout

```
lightsync/
  gui.py          desktop app: setup wizard and sync screen
  sync.py         the capture-to-light loop, shared by app and command line
  color.py        colour picking, brightness curve, smoothing (pure NumPy)
  capture.py      screen capture
  light.py        Tuya device control, network scan, cloud key fetch
  config.py       settings file
  permissions.py  macOS Screen Recording check
  cli.py          command line
tests/            unit tests for the colour maths
start.sh          one-command installer and launcher
```

Run the tests with `venv/bin/python -m pytest` after the first `./start.sh`.

## Built with

[tinytuya](https://github.com/jasonacox/tinytuya) for the Tuya protocol,
[mss](https://github.com/BoboTiG/python-mss) for screen capture,
[NumPy](https://numpy.org) for the colour maths and
[PySide6](https://doc.qt.io/qtforpython-6/) for the interface.

## Disclaimer

An independent hobby project, not affiliated with or endorsed by Wipro or
Tuya. Product names belong to their owners. The screenshots use made-up device
details.
