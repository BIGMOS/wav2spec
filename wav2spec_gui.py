#!/usr/bin/env python3
"""
wav2spec_gui.py - GUI for converting WAV files to JPG spectrograms (FFT)
with exact control over pixel size.

Requires: pip install numpy pillow matplotlib
Run:      python wav2spec_gui.py
"""
import os
import queue
import struct
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    import numpy as np
    from PIL import Image, ImageTk
    from matplotlib import colormaps
except ImportError as _e:  # show the problem even when launched by double-click
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(
        "Missing library",
        f"{_e}\n\nInstall the requirements with:\n\n"
        "python -m pip install numpy pillow matplotlib")
    raise SystemExit(1)

CMAPS = ["magma", "inferno", "viridis", "plasma", "jet", "gray"]
FFT_SIZES = ["256", "512", "1024", "2048", "4096", "8192", "16384"]
MAX_CELLS = 300_000_000      # FFT frames x bins kept in memory
MAX_PIXELS = 200_000_000     # output image size limit
PREVIEW_MAX = (2400, 1600)   # size of the cached preview image


# ---------------------------------------------------------------- processing
def _identify_non_wav(raw):
    """Explain what a file with a .wav name really is, when it isn't a WAV."""
    head = raw[:16]
    if b"PA30" in head[:8] or b"PA19" in head[:8]:
        return ("This is not audio: it is a Windows update patch (delta-compressed "
                "file) that only has a .wav name. These come from C:\\Windows\\WinSxS "
                "or C:\\Windows\\servicing folders, and can't be played or converted "
                "on their own.\n\nLook for a normal copy of the same file elsewhere "
                "under C:\\Windows, for example in C:\\Windows\\SystemApps or "
                "C:\\Windows\\Media.")
    known = [(b"ID3", "an MP3"), (b"\xff\xfb", "an MP3"), (b"\xff\xf3", "an MP3"),
             (b"\xff\xf2", "an MP3"), (b"fLaC", "a FLAC"), (b"OggS", "an Ogg/Opus"),
             (b"FORM", "an AIFF")]
    for sig, name in known:
        if head.startswith(sig):
            return (f"This is {name} file with a .wav name, not a real WAV. "
                    "Convert it to WAV first, for example in Audacity "
                    "(File > Export > Export as WAV).")
    if head[4:8] == b"ftyp":
        return ("This is an M4A/MP4 file with a .wav name, not a real WAV. "
                "Convert it to WAV first, for example in Audacity.")
    return "Not a WAV file (missing RIFF/WAVE header)."


def load_wav(path):
    """Read a PCM (8/16/24/32-bit) or float (32/64-bit) WAV, mixed to mono."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:4] not in (b"RIFF", b"RF64", b"BW64") or raw[8:12] != b"WAVE":
        raise ValueError(_identify_non_wav(raw))
    fmt = data = None
    pos = 12
    while pos + 8 <= len(raw):
        cid = raw[pos:pos + 4]
        size = struct.unpack("<I", raw[pos + 4:pos + 8])[0]
        if cid == b"fmt ":
            fmt = raw[pos + 8:pos + 8 + size]
        elif cid == b"data":
            data = raw[pos + 8:pos + 8 + size]   # truncates safely if size is bogus
        pos += 8 + size + (size & 1)
    if fmt is None or data is None or len(fmt) < 16:
        raise ValueError("WAV file is missing its fmt or data section.")

    tag, ch, sr, _, block, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE and len(fmt) >= 26:          # WAVE_FORMAT_EXTENSIBLE
        tag = struct.unpack("<H", fmt[24:26])[0]
    if ch < 1 or block < ch or sr < 1:
        raise ValueError("WAV header is corrupt.")
    width = block // ch
    data = data[:(len(data) // block) * block]

    if tag == 1:                                  # integer PCM
        if width == 1:
            x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128
        elif width == 2:
            x = np.frombuffer(data, "<i2").astype(np.float32) / 32768
        elif width == 3:
            b = np.frombuffer(data, np.uint8).reshape(-1, 3).astype(np.int32)
            v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            v[v >= 1 << 23] -= 1 << 24
            x = v.astype(np.float32) / (1 << 23)
        elif width == 4:
            x = (np.frombuffer(data, "<i4") / 2 ** 31).astype(np.float32)
        else:
            raise ValueError(f"Unsupported PCM sample size: {bits} bits.")
    elif tag == 3 and width in (4, 8):            # IEEE float
        x = np.frombuffer(data, "<f4" if width == 4 else "<f8").astype(np.float32)
    else:
        raise ValueError(f"Unsupported WAV encoding (format tag {tag}). "
                         "Convert it to PCM or float WAV first.")
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1, dtype=np.float32)
    return sr, np.nan_to_num(x)


def make_spectrogram(path, n_fft, hop, fmin, fmax, dyn_range, cmap_name,
                     max_frames=None):
    """max_frames: if set and the audio has more FFT frames than that,
    neighbouring frames are merged (peak kept) so the image is at most
    about max_frames wide. Used when the output is resized anyway."""
    sr, data = load_wav(path)
    if len(data) < n_fft:
        raise ValueError(f"Audio is shorter than the FFT size ({n_fft} samples).")

    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    hi = fmax if fmax else sr / 2
    keep = np.flatnonzero((freqs >= fmin) & (freqs <= hi))
    if keep.size == 0:
        raise ValueError("No frequencies in that min/max range.")
    lo, hi_i = keep[0], keep[-1] + 1
    n_frames = 1 + (len(data) - n_fft) // hop
    n_bins = hi_i - lo
    group = 1
    if max_frames and n_frames > max_frames:
        group = -(-n_frames // max_frames)        # ceil
    n_cols = -(-n_frames // group)
    if n_cols * n_bins > MAX_CELLS:
        raise ValueError(
            f"That is {n_cols:,} frames x {n_bins:,} bins - too much to hold in "
            "memory. Lower the overlap, or narrow the frequency range.")

    # STFT in chunks so memory stays bounded on long files
    win = np.hanning(n_fft + 1)[:-1].astype(np.float32)   # periodic Hann
    frames = np.lib.stride_tricks.sliding_window_view(data, n_fft)[::hop]
    db = np.empty((n_bins, n_cols), np.float32)
    step = max(1, (1 << 22) // n_fft // group) * group     # multiple of group
    for s in range(0, n_frames, step):
        spec = np.fft.rfft(frames[s:s + step] * win, axis=1)[:, lo:hi_i]
        mag = np.abs(spec)
        if group > 1:
            mag = np.maximum.reduceat(mag, np.arange(0, len(mag), group), axis=0)
        c = s // group
        db[:, c:c + len(mag)] = (20 * np.log10(mag + 1e-10)).T

    # scale to 0..255 in place, top of the image = highest frequency
    top = float(db.max())
    db -= top - dyn_range
    db *= 255.0 / dyn_range
    np.clip(db, 0, 255, out=db)
    idx = np.ascontiguousarray(db.astype(np.uint8)[::-1])
    del db

    if cmap_name == "gray":
        img = Image.fromarray(idx)
    else:
        lut = colormaps[cmap_name](np.linspace(0, 1, 256))[:, :3]
        lut = (lut * 255).round().astype(np.uint8)
        img = Image.fromarray(lut[idx])
    info = dict(sr=sr, frames=n_frames, bins=n_bins, seconds=len(data) / sr)
    return img, info


# ---------------------------------------------------------------- GUI
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("WAV to Spectrogram JPG")
        self.minsize(820, 520)
        self.result = None          # final PIL image
        self.preview_base = None    # smaller copy used for the on-screen preview
        self.preview_tk = None
        self.busy = False
        self.jobs = queue.Queue()
        self._resize_job = None

        self.v_in = tk.StringVar()
        self.v_out = tk.StringVar()
        self.v_mode = tk.StringVar(value="size")
        self.v_w = tk.StringVar(value="1920")
        self.v_h = tk.StringVar(value="1080")
        self.v_px = tk.StringVar(value="2")
        self.v_py = tk.StringVar(value="1")
        self.v_fft = tk.StringVar(value="2048")
        self.v_overlap = tk.StringVar(value="75")
        self.v_fmin = tk.StringVar(value="0")
        self.v_fmax = tk.StringVar(value="")
        self.v_range = tk.StringVar(value="80")
        self.v_cmap = tk.StringVar(value="magma")
        self.v_q = tk.IntVar(value=95)
        self.v_status = tk.StringVar(value="Pick a WAV file to start.")

        self._build()
        self._mode_changed()

    def report_callback_exception(self, exc, val, tb):
        # show unexpected errors instead of dying silently
        traceback.print_exception(exc, val, tb)
        messagebox.showerror("Unexpected error", f"{exc.__name__}: {val}")

    def _build(self):
        pad = dict(padx=6, pady=3)
        left = ttk.Frame(self, padding=10)
        left.pack(side="left", fill="y")
        right = ttk.Frame(self, padding=10)
        right.pack(side="right", fill="both", expand=True)

        # files
        f = ttk.LabelFrame(left, text="Files", padding=6)
        f.pack(fill="x", **pad)
        ttk.Label(f, text="WAV in:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v_in, width=30).grid(row=0, column=1)
        ttk.Button(f, text="Browse", command=self.pick_in).grid(row=0, column=2, padx=3)
        ttk.Label(f, text="JPG out:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v_out, width=30).grid(row=1, column=1)
        ttk.Button(f, text="Browse", command=self.pick_out).grid(row=1, column=2, padx=3)

        # pixel size
        s = ttk.LabelFrame(left, text="Pixel size", padding=6)
        s.pack(fill="x", **pad)
        ttk.Radiobutton(s, text="Exact image size", value="size", variable=self.v_mode,
                        command=self._mode_changed).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(s, text="Width px").grid(row=1, column=0, sticky="e")
        self.e_w = ttk.Entry(s, textvariable=self.v_w, width=7)
        self.e_w.grid(row=1, column=1)
        ttk.Label(s, text="Height px").grid(row=1, column=2, sticky="e")
        self.e_h = ttk.Entry(s, textvariable=self.v_h, width=7)
        self.e_h.grid(row=1, column=3)

        ttk.Radiobutton(s, text="Pixels per FFT cell (sharp blocks)", value="cell",
                        variable=self.v_mode, command=self._mode_changed
                        ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(s, text="px / time").grid(row=3, column=0, sticky="e")
        self.e_px = ttk.Entry(s, textvariable=self.v_px, width=7)
        self.e_px.grid(row=3, column=1)
        ttk.Label(s, text="px / freq").grid(row=3, column=2, sticky="e")
        self.e_py = ttk.Entry(s, textvariable=self.v_py, width=7)
        self.e_py.grid(row=3, column=3)

        # fft settings
        a = ttk.LabelFrame(left, text="FFT settings", padding=6)
        a.pack(fill="x", **pad)
        rows = [
            ("FFT size", ttk.Combobox(a, textvariable=self.v_fft, values=FFT_SIZES,
                                      width=8, state="readonly")),
            ("Overlap %", ttk.Combobox(a, textvariable=self.v_overlap,
                                       values=["0", "50", "75", "87.5"], width=8)),
            ("Min freq Hz", ttk.Entry(a, textvariable=self.v_fmin, width=10)),
            ("Max freq Hz", ttk.Entry(a, textvariable=self.v_fmax, width=10)),
            ("Range dB", ttk.Entry(a, textvariable=self.v_range, width=10)),
            ("Colors", ttk.Combobox(a, textvariable=self.v_cmap, values=CMAPS,
                                    width=8, state="readonly")),
        ]
        for i, (label, w) in enumerate(rows):
            ttk.Label(a, text=label).grid(row=i, column=0, sticky="w", pady=1)
            w.grid(row=i, column=1, sticky="w", pady=1)
        ttk.Label(a, text="(blank max = full range)", foreground="gray"
                  ).grid(row=3, column=2, sticky="w", padx=4)

        ttk.Label(a, text="JPG quality").grid(row=6, column=0, sticky="w")
        qf = ttk.Frame(a)
        qf.grid(row=6, column=1, columnspan=2, sticky="w")
        ttk.Scale(qf, from_=10, to=100, variable=self.v_q, length=120,
                  command=lambda v: self.v_q.set(int(float(v)))).pack(side="left")
        ttk.Label(qf, textvariable=self.v_q, width=4).pack(side="left")

        # buttons
        b = ttk.Frame(left)
        b.pack(fill="x", pady=8)
        self.btn_go = ttk.Button(b, text="Generate preview", command=self.generate)
        self.btn_go.pack(side="left", expand=True, fill="x", padx=3)
        self.btn_save = ttk.Button(b, text="Save JPG", command=self.save, state="disabled")
        self.btn_save.pack(side="left", expand=True, fill="x", padx=3)

        # preview (a Canvas does not resize itself to fit the image,
        # so redrawing on <Configure> can't feed back into another resize)
        self.canvas = tk.Canvas(right, bg="#202020", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_resize)
        ttk.Label(right, textvariable=self.v_status, anchor="w").pack(fill="x", pady=(6, 0))

    # ---------------------------------------------------------- helpers
    def _mode_changed(self):
        size = self.v_mode.get() == "size"
        for e in (self.e_w, self.e_h):
            e.configure(state="normal" if size else "disabled")
        for e in (self.e_px, self.e_py):
            e.configure(state="disabled" if size else "normal")

    def pick_in(self):
        p = filedialog.askopenfilename(filetypes=[("WAV files", "*.wav"), ("All", "*.*")])
        if p:
            self.v_in.set(p)
            self.v_out.set(os.path.splitext(p)[0] + ".jpg")
            self.generate()

    def pick_out(self):
        p = filedialog.asksaveasfilename(defaultextension=".jpg",
                                         filetypes=[("JPEG", "*.jpg *.jpeg")])
        if p:
            self.v_out.set(p)

    def _num(self, var, name, cast=float, allow_blank=False, minimum=None):
        s = var.get().strip()
        if allow_blank and s == "":
            return None
        try:
            v = cast(s)
        except ValueError:
            raise ValueError(f"{name} must be a number.")
        if minimum is not None and v < minimum:
            raise ValueError(f"{name} must be at least {minimum}.")
        return v

    # ---------------------------------------------------------- actions
    def generate(self):
        if self.busy:
            return
        path = self.v_in.get().strip()
        if not os.path.isfile(path):
            messagebox.showerror("No file", "Pick a valid WAV file first.")
            return
        try:
            n_fft = int(self.v_fft.get())
            overlap = self._num(self.v_overlap, "Overlap", minimum=0)
            if overlap >= 100:
                raise ValueError("Overlap must be under 100%.")
            hop = max(1, int(n_fft * (1 - overlap / 100)))
            fmin = self._num(self.v_fmin, "Min freq", minimum=0)
            fmax = self._num(self.v_fmax, "Max freq", allow_blank=True, minimum=1)
            rng = self._num(self.v_range, "Range dB", minimum=1)
            if self.v_mode.get() == "size":
                dims = ("size", self._num(self.v_w, "Width", int, minimum=1),
                        self._num(self.v_h, "Height", int, minimum=1))
            else:
                dims = ("cell", self._num(self.v_px, "px / time", int, minimum=1),
                        self._num(self.v_py, "px / freq", int, minimum=1))
        except ValueError as e:
            messagebox.showerror("Bad setting", str(e))
            return

        self.busy = True
        self.btn_go.configure(state="disabled")
        self.btn_save.configure(state="disabled")
        self.v_status.set("Working...")
        args = (path, n_fft, hop, fmin, fmax, rng, self.v_cmap.get(), dims)
        threading.Thread(target=self._worker, args=args, daemon=True).start()
        self.after(100, self._poll)

    def _worker(self, path, n_fft, hop, fmin, fmax, rng, cmap, dims):
        # runs in a background thread: never touch Tk from here, only the queue
        try:
            mode, a, b = dims
            img, info = make_spectrogram(path, n_fft, hop, fmin, fmax, rng, cmap,
                                         max_frames=4 * a if mode == "size" else None)
            if mode == "size":
                w, h = a, b
                resample = Image.LANCZOS
            else:
                w, h = info["frames"] * a, info["bins"] * b
                resample = Image.NEAREST
            if w * h > MAX_PIXELS:
                raise ValueError(f"That would be {w}x{h}px - too big. "
                                 "Use a smaller size or fewer px per cell, "
                                 "or narrow the freq range.")
            img = img.resize((w, h), resample)
            preview = img.copy()
            preview.thumbnail(PREVIEW_MAX, Image.LANCZOS)
            msg = (f"{w} x {h} px  |  {info['seconds']:.1f}s audio, {info['sr']} Hz  |  "
                   f"{info['frames']} frames x {info['bins']} bins  |  FFT {n_fft}, hop {hop}")
            self.jobs.put((img, preview, msg, None))
        except MemoryError:
            self.jobs.put((None, None, None, MemoryError(
                "Out of memory. Use a smaller output size, lower overlap, "
                "or a narrower frequency range.")))
        except Exception as e:
            self.jobs.put((None, None, None, e))

    def _poll(self):
        try:
            img, preview, msg, err = self.jobs.get_nowait()
        except queue.Empty:
            self.after(100, self._poll)
            return
        self._done(img, preview, msg, err)

    def _done(self, img, preview, msg, err):
        self.busy = False
        self.btn_go.configure(state="normal")
        if err:
            self.v_status.set("Error.")
            if self.result is not None:
                self.btn_save.configure(state="normal")
            messagebox.showerror("Error", str(err))
            return
        self.result = img
        self.preview_base = preview
        self.v_status.set(msg)
        self.btn_save.configure(state="normal")
        self._show_preview()

    def _on_resize(self, _event):
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._show_preview)

    def _show_preview(self):
        self._resize_job = None
        cw = max(self.canvas.winfo_width(), 50)
        ch = max(self.canvas.winfo_height(), 50)
        self.canvas.delete("all")
        if self.preview_base is None:
            self.canvas.create_text(cw // 2, ch // 2, text="Preview", fill="#888")
            return
        thumb = self.preview_base.copy()
        thumb.thumbnail((cw, ch), Image.LANCZOS)
        self.preview_tk = ImageTk.PhotoImage(thumb)
        self.canvas.create_image(cw // 2, ch // 2, image=self.preview_tk)

    def save(self):
        if self.result is None:
            return
        out = self.v_out.get().strip()
        if not out:
            self.pick_out()
            out = self.v_out.get().strip()
            if not out:
                return
        if os.path.exists(out) and not messagebox.askyesno(
                "Overwrite?", f"{os.path.basename(out)} exists. Overwrite?"):
            return
        try:
            self.result.convert("RGB").save(out, "JPEG", quality=self.v_q.get())
            self.v_status.set(f"Saved {out}  ({self.result.width} x {self.result.height} px)")
        except Exception as e:
            messagebox.showerror("Save failed", str(e))


if __name__ == "__main__":
    App().mainloop()
