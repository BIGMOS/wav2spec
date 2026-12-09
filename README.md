# wav2spec

A small desktop app that turns a **WAV audio file into a spectrogram image (JPG)**, with exact control over the image's pixel size.

![Example spectrogram of a rising tone](docs/example.jpg)

*Example: a tone sweeping upward in pitch over 3 seconds, saved at 1920 × 1080 px with the "magma" colours.*

## Features

- Opens 8, 16, 24 and 32-bit PCM WAVs and 32/64-bit float WAVs, mono or stereo (stereo is mixed to mono).
- Two ways to set the image size:
  - **Exact image size**: you choose the width and height in pixels, for example 1920 × 1080.
  - **Pixels per FFT cell**: each time slice and frequency bin becomes a sharp block of pixels you choose, with no smoothing.
- Adjustable FFT size, overlap, frequency range, brightness range (dB) and colour scheme.
- Live preview before you save, with adjustable JPG quality.
- Handles long recordings (an hour or more) without running out of memory.

---

## Installation

You need **Python 3.9 or newer** and three Python libraries: numpy, Pillow and matplotlib.

### Windows

1. **Install Python** (skip this if you already have it).
   - Download it from <https://www.python.org/downloads/>.
   - On the installer's first screen, tick **"Add python.exe to PATH"**, then click **Install Now**.
   - The installer includes Tkinter, the window toolkit this app uses.

2. **Download this app.** Either:
   - click the green **Code** button at the top of this page, choose **Download ZIP**, and unzip it somewhere (for example your Documents folder), **or**
   - if you have Git installed:
     ```powershell
     git clone https://github.com/BIGMOS/wav2spec.git
     ```

3. **Install the libraries.** Open PowerShell or Command Prompt in the app's folder (in File Explorer, open the folder, click the address bar, type `powershell` and press Enter), then run:
   ```powershell
   python -m pip install -r requirements.txt
   ```

### macOS

1. Install Python from <https://www.python.org/downloads/>. That version includes Tkinter. If you use Homebrew's Python instead, also run `brew install python-tk`.
2. Download the app (green **Code** button, then **Download ZIP**, or use `git clone` as above).
3. In Terminal, inside the app's folder:
   ```bash
   python3 -m pip install -r requirements.txt
   ```

### Linux

1. Install Python 3 and Tkinter with your package manager, for example on Debian or Ubuntu:
   ```bash
   sudo apt install python3 python3-pip python3-tk
   ```
2. Download the app, then inside its folder run:
   ```bash
   python3 -m pip install -r requirements.txt
   ```
   If pip refuses with an "externally managed environment" error, use a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
   Run `source .venv/bin/activate` again each time before starting the app.

---

## Starting the app

From a terminal in the app's folder:

```powershell
python wav2spec_gui.py
```

(On macOS and Linux, use `python3` instead of `python`.)

On Windows you can also double-click `wav2spec_gui.py`. If a library is missing, the app shows a pop-up that tells you what to install.

---

## How to use it

1. **Pick a WAV file.** Click **Browse** next to *WAV in*. The app makes a preview straight away, and fills in *JPG out* with the same name and a `.jpg` extension.
2. **Choose the image size** in the *Pixel size* box:
   - **Exact image size**: type the width and height in pixels. The spectrogram is stretched to fit exactly.
   - **Pixels per FFT cell**: type how many pixels wide each time slice is (*px / time*) and how many pixels tall each frequency bin is (*px / freq*). The image size then depends on how long the audio is and on your FFT settings. The status bar shows the result.
3. **Adjust the FFT settings** if you want (see the table below).
4. Click **Generate preview** to see the result with your new settings. The status bar at the bottom shows the final size in pixels, the audio's length and sample rate, and the number of time frames and frequency bins.
5. Set **JPG quality** with the slider (95 is a good default; lower values give smaller files).
6. Click **Save JPG**. To save somewhere else, click **Browse** next to *JPG out* first. The app asks before overwriting an existing file.

### Settings explained

| Setting | What it does | Tips |
|---|---|---|
| **FFT size** | How many audio samples go into each slice of the analysis. | Bigger values (4096 to 16384) show finer pitch detail but blur fast changes in time. Smaller values (256 to 1024) show sharp timing but blurrier pitch. 2048 suits most music and speech. |
| **Overlap %** | How much neighbouring slices overlap. | Higher overlap gives more time slices and a smoother image, but takes longer. 75% is a good default. You can type your own value, as long as it's under 100. |
| **Min freq Hz / Max freq Hz** | The frequency range shown, from bottom to top of the image. | Leave *Max* blank to show everything up to half the sample rate (for example 22,050 Hz for 44.1 kHz audio). For speech, try 0 to 8000. |
| **Range dB** | How many decibels below the loudest point are still visible. Anything quieter is drawn as black. | 80 is a good default. Lower values (40 to 60) hide background noise; higher values (100 to 120) reveal quiet detail. |
| **Colors** | The colour scheme. | `magma`, `inferno`, `viridis` and `plasma` are easy to read; `gray` gives a black-and-white image. |
| **JPG quality** | JPEG compression level, from 10 to 100. | 90 to 95 looks the same as the original at a reasonable file size. |

### Reading the image

- **Left to right** is time, from the start to the end of the recording.
- **Bottom to top** is frequency (pitch), from *Min freq* to *Max freq*.
- **Brightness** is loudness: bright means loud, dark means quiet.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognised (Windows) | Python isn't on your PATH. Run the Python installer again, choose **Modify**, and tick **Add Python to environment variables**. Or use `py wav2spec_gui.py` instead. |
| "Missing library" pop-up, or `ModuleNotFoundError` | Run `python -m pip install -r requirements.txt` in the app's folder. |
| `No module named 'tkinter'` | Linux: `sudo apt install python3-tk`. macOS with Homebrew: `brew install python-tk`. Windows: run the Python installer again and make sure **tcl/tk and IDLE** is ticked. |
| "Unsupported WAV encoding" | The file uses a compressed format inside the WAV, such as ADPCM. Convert it to a normal PCM WAV first, for example in Audacity: **File → Export → Export as WAV**. MP3 and FLAC files need converting the same way. |
| "This is not audio: it is a Windows update patch" | Files with a .wav name inside `C:\Windows\WinSxS` or `C:\Windows\servicing` folders (often in a folder named `n`, `f` or `r`) are update patches, not sound. Use a normal copy of the same file from elsewhere under `C:\Windows`, such as `C:\Windows\SystemApps` or `C:\Windows\Media`. |
| "This is an MP3 / FLAC / … file with a .wav name" | The file was renamed but not converted. Convert it to WAV first, for example in Audacity. |
| "Audio is shorter than the FFT size", or the image is just a few blurry columns | The clip is very short (system sounds are often under half a second). Choose a smaller FFT size, such as 256 or 512. |
| "too big" or "too much to hold in memory" | Lower the overlap, choose a smaller output size or fewer pixels per cell, or narrow the frequency range. In *Pixels per FFT cell* mode a long recording makes a very wide image. Use *Exact image size* for long files. |
| "No frequencies in that min/max range" | *Min freq* is higher than *Max freq*, or above half the sample rate. |

---

## License

[MIT](LICENSE)
