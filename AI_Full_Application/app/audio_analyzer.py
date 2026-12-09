import numpy as np
import scipy.io.wavfile as wavfile
from typing import List, Dict, Any, Tuple

class AudioAnalyzer:
    """Analyzes audio for excitement, sudden volume spikes, reactions, and dead air."""

    def __init__(self, sample_rate: int = 16000, window_sec: float = 0.5):
        self.sample_rate = sample_rate
        self.window_sec = window_sec
        self.samples_per_window = int(sample_rate * window_sec)

    def analyze(self, wav_path: str) -> Dict[str, Any]:
        sr, raw_data = wavfile.read(wav_path)
        if sr != self.sample_rate:
            # Normalize if sample rate differs
            scale = self.sample_rate / sr
            # Use raw data length for duration
            duration = len(raw_data) / sr
        else:
            duration = len(raw_data) / sr

        # Convert to float32
        data = raw_data.astype(np.float32)
        if len(data.shape) > 1:
            data = np.mean(data, axis=1)

        total_windows = len(data) // self.samples_per_window
        if total_windows == 0:
            return {
                "duration": duration,
                "energy_curve": [],
                "spikes": [],
                "silence_intervals": []
            }

        # Truncate to exact multiple of window size
        trimmed = data[:total_windows * self.samples_per_window]
        windows = trimmed.reshape((total_windows, self.samples_per_window))

        # Root Mean Square (RMS) energy per window
        rms = np.sqrt(np.mean(windows**2, axis=1) + 1e-9)

        # Baseline noise and statistics
        median_rms = float(np.median(rms))
        p75_rms = float(np.percentile(rms, 75))
        p90_rms = float(np.percentile(rms, 90))
        p95_rms = float(np.percentile(rms, 95))
        max_rms = float(np.max(rms))

        # Calculate dynamic excitement score (0 - 100) per window
        # Contrast with background baseline:
        # A sudden scream or crash jumps 3x to 10x above median.
        norm_floor = max(median_rms, 100.0)
        ratio = rms / norm_floor
        # Transform ratio into 0 - 100 curve using sigmoid-like scaling
        energy_score = np.clip((ratio - 1.0) * 20.0, 0, 100)

        # Detect sudden transient jumps (derivatives: screams, explosions, sudden crashes)
        # diff between consecutive windows
        transients = np.zeros_like(rms)
        transients[1:] = np.maximum(0, rms[1:] - rms[:-1])
        transient_score = np.clip((transients / norm_floor) * 25.0, 0, 100)

        # Combined composite audio excitement curve
        combined_curve = (energy_score * 0.65) + (transient_score * 0.35)

        # Detect silence / dead air intervals (< 15% of median)
        silence_threshold = median_rms * 0.2
        silence_windows = rms < silence_threshold
        silence_intervals = []
        in_silence = False
        start_silence = 0.0

        for i, is_silent in enumerate(silence_windows):
            t = i * self.window_sec
            if is_silent and not in_silence:
                in_silence = True
                start_silence = t
            elif not is_silent and in_silence:
                in_silence = False
                if (t - start_silence) >= 2.0:
                    silence_intervals.append((start_silence, t))
        if in_silence and (duration - start_silence) >= 2.0:
            silence_intervals.append((start_silence, duration))

        # Identify candidate excitement spike peaks
        spikes = []
        min_distance_windows = int(10.0 / self.window_sec)  # at least 10 seconds between spike centers
        peak_indices = np.argsort(combined_curve)[::-1]
        selected_indices = []

        for idx in peak_indices:
            score = float(combined_curve[idx])
            if score < 25.0:  # ignore below threshold
                break
            # check distance
            if any(abs(idx - s_idx) < min_distance_windows for s_idx in selected_indices):
                continue
            selected_indices.append(idx)
            spike_time = round(idx * self.window_sec, 2)
            spikes.append({
                "timestamp": spike_time,
                "score": round(score, 1),
                "rms": round(float(rms[idx]), 1),
                "type": "loud_reaction" if transient_score[idx] > 30 else "high_energy"
            })
            if len(spikes) >= 40:
                break

        # Sort spikes chronologically
        spikes.sort(key=lambda x: x["timestamp"])

        return {
            "duration": round(duration, 2),
            "window_sec": self.window_sec,
            "median_rms": round(median_rms, 1),
            "p90_rms": round(p90_rms, 1),
            "max_rms": round(max_rms, 1),
            "energy_curve": combined_curve.tolist(),
            "spikes": spikes,
            "silence_intervals": silence_intervals
        }
