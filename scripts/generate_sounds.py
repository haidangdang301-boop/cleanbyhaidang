"""Generate rich, loud, kawaii formant-synthesized Hello Kitty meow & chime WAV sounds."""

from __future__ import annotations

import math
import os
import struct
import wave


SAMPLE_RATE = 44100


class _BiquadBandpass:
    """Simple resonant bandpass filter for vocal-tract formant shaping."""

    def __init__(self) -> None:
        self.x1 = self.x2 = 0.0
        self.y1 = self.y2 = 0.0
        self.b0 = self.b1 = self.b2 = 0.0
        self.a1 = self.a2 = 0.0

    def set_params(self, freq: float, q: float) -> None:
        w0 = 2.0 * math.pi * max(40.0, min(freq, SAMPLE_RATE * 0.45)) / SAMPLE_RATE
        alpha = math.sin(w0) / (2.0 * max(0.5, q))
        cos_w0 = math.cos(w0)
        a0 = 1.0 + alpha
        self.b0 = (alpha * q) / a0
        self.b1 = 0.0
        self.b2 = (-alpha * q) / a0
        self.a1 = (-2.0 * cos_w0) / a0
        self.a2 = (1.0 - alpha) / a0

    def process(self, x: float) -> float:
        y = self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2 - self.a1 * self.y1 - self.a2 * self.y2
        self.x2, self.x1 = self.x1, x
        self.y2, self.y1 = self.y1, y
        return y


def _envelope(t: float, duration: float, attack: float = 0.03, release: float = 0.10) -> float:
    if t < 0.0 or t > duration:
        return 0.0
    if t < attack:
        return t / attack
    if t > duration - release:
        return max(0.0, (duration - t) / release)
    return 1.0


def _render_formant_meow(
    samples: list[float],
    start_sec: float,
    duration: float,
    f_start: float,
    f_peak: float,
    f_end: float,
    gain: float = 0.90,
) -> None:
    """Render an expressive, realistic kitten 'Meow~' using glottal harmonics + 2 vocal formants."""
    start_idx = int(start_sec * SAMPLE_RATE)
    total = int(duration * SAMPLE_RATE)
    phase = 0.0
    f1_filt = _BiquadBandpass()
    f2_filt = _BiquadBandpass()

    for i in range(total):
        idx = start_idx + i
        if idx >= len(samples):
            break
        t = i / SAMPLE_RATE
        u = t / max(duration, 1e-6)

        # Expressive kitten pitch arc ("m-ee-aa-ow~")
        if u < 0.35:
            k = math.sin((u / 0.35) * (math.pi / 2.0))
            f0 = f_start + (f_peak - f_start) * k
        else:
            k = (u - 0.35) / 0.65
            f0 = f_peak + (f_end - f_peak) * (k * k * (3.0 - 2.0 * k))
        f0 += math.sin(2.0 * math.pi * 6.0 * t) * (8.0 * u)

        # Formant trajectory: nasal 'm' -> bright 'aa/ea' -> rounded 'ow'
        if u < 0.18:
            m = u / 0.18
            formant1 = 360.0 + (980.0 - 360.0) * m
            formant2 = 1200.0 + (2350.0 - 1200.0) * m
        else:
            m = (u - 0.18) / 0.82
            formant1 = 980.0 + (540.0 - 980.0) * (m ** 1.2)
            formant2 = 2350.0 + (1180.0 - 2350.0) * (m ** 1.1)

        if i % 8 == 0:
            f1_filt.set_params(formant1, q=4.5)
            f2_filt.set_params(formant2, q=6.0)

        phase = (phase + f0 / SAMPLE_RATE) % 1.0
        # Soft glottal pulse (bandlimited sawtooth-like series up to harmonic 8)
        glottal = 0.0
        for h in range(1, 9):
            if h * f0 < SAMPLE_RATE * 0.42:
                glottal += math.sin(2.0 * math.pi * h * phase) / (h ** 1.15)

        voiced = 0.65 * f1_filt.process(glottal) + 0.35 * f2_filt.process(glottal)
        env = _envelope(t, duration, attack=0.035, release=duration * 0.32)
        samples[idx] += voiced * env * gain


def _render_chime(samples: list[float], start_sec: float, freq: float, duration: float = 0.42, gain: float = 0.55) -> None:
    """Render a bright, clear kawaii sparkle bell chime."""
    start_idx = int(start_sec * SAMPLE_RATE)
    total = int(duration * SAMPLE_RATE)
    for i in range(total):
        idx = start_idx + i
        if idx >= len(samples):
            break
        t = i / SAMPLE_RATE
        decay = math.exp(-5.0 * t)
        attack = min(1.0, t / 0.006)
        tone = 0.72 * math.sin(2.0 * math.pi * freq * t) + 0.28 * math.sin(2.0 * math.pi * freq * 2.0 * t) * math.exp(-8.0 * t)
        samples[idx] += tone * decay * attack * gain


def _save_wav(path: str, samples: list[float]) -> None:
    # Soft-compress peaks gently so loudness (RMS) is clear & audible without clipping
    peak = max((abs(s) for s in samples), default=1.0)
    if peak > 0:
        scale = 1.6 / peak
        samples = [math.tanh(s * scale) for s in samples]
    peak2 = max((abs(s) for s in samples), default=1.0)
    norm = 0.94 / peak2 if peak2 > 0 else 1.0

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            val = max(-32767, min(32767, int(s * norm * 32767)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def generate_all(assets_dir: str) -> tuple[str, str]:
    # 1. Startup sound: clear cute kitten "Meow~" + sparkle chimes
    startup_buf = [0.0] * int(1.40 * SAMPLE_RATE)
    _render_formant_meow(startup_buf, start_sec=0.05, duration=0.58, f_start=520.0, f_peak=860.0, f_end=600.0, gain=1.0)
    _render_chime(startup_buf, start_sec=0.56, freq=1046.50, duration=0.42, gain=0.60)  # C6
    _render_chime(startup_buf, start_sec=0.72, freq=1318.51, duration=0.45, gain=0.60)  # E6
    _render_chime(startup_buf, start_sec=0.88, freq=1567.98, duration=0.50, gain=0.65)  # G6
    startup_path = os.path.join(assets_dir, "kitty_startup.wav")
    _save_wav(startup_path, startup_buf)

    # 2. Scan/clean success sound: cheerful double "Mew! Mew~!" + celebratory bell arpeggio
    success_buf = [0.0] * int(1.45 * SAMPLE_RATE)
    _render_formant_meow(success_buf, start_sec=0.03, duration=0.26, f_start=620.0, f_peak=920.0, f_end=720.0, gain=0.95)
    _render_formant_meow(success_buf, start_sec=0.31, duration=0.42, f_start=660.0, f_peak=1020.0, f_end=760.0, gain=1.0)
    _render_chime(success_buf, start_sec=0.66, freq=1046.50, duration=0.38, gain=0.58)  # C6
    _render_chime(success_buf, start_sec=0.78, freq=1318.51, duration=0.38, gain=0.58)  # E6
    _render_chime(success_buf, start_sec=0.90, freq=1567.98, duration=0.42, gain=0.62)  # G6
    _render_chime(success_buf, start_sec=1.02, freq=2093.00, duration=0.42, gain=0.68)  # C7
    success_path = os.path.join(assets_dir, "kitty_success.wav")
    _save_wav(success_path, success_buf)

    return startup_path, success_path


if __name__ == "__main__":
    assets = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets"))
    p1, p2 = generate_all(assets)
    print("Generated sounds:", p1, p2)
