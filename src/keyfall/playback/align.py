"""Align symbolic piano attacks to a local recording. No cloud inference."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from keyfall.audio.reference import decode
from keyfall.model.score import Score, Tempo
from keyfall.playback.timeline import DEFAULT_BPM, Timeline

RATE = 12000
HOP = 240
FPS = RATE / HOP


@dataclass(frozen=True)
class Alignment:
    offset: float
    anchors: list[tuple[int, float]]
    confidence: float


def _features(audio):
    # The long window locates piano fundamentals. The short window localizes attacks.
    samples = audio.ravel()
    if len(samples) < RATE // 2 or np.max(abs(samples)) < 1e-5:
        raise ValueError("原曲太短或没有声音，无法对齐。")
    padded = np.pad(samples, (1024, 1024))
    frames = np.lib.stride_tricks.sliding_window_view(padded, 2048)[::HOP]
    pitch = np.arange(21, 109)
    frequency = 440.0 * 2.0 ** ((pitch - 69) / 12)
    bins = np.round(frequency * 4096 / RATE).astype(int)
    window = np.hanning(2048).astype("f")
    short = np.hanning(512).astype("f")
    notes = []
    transients = []
    for i in range(0, len(frames), 512):
        group = frames[i : i + 512]
        spec = abs(np.fft.rfft(group * window, 4096))
        # Include upper partials, especially for low keys.
        mag = spec[:, bins] + 0.42 * spec[:, np.minimum(2048, bins * 2)]
        notes.append(mag)
        transients.append(abs(np.fft.rfft(group[:, 768:1280] * short))[:, 3:160])
    mag = np.vstack(notes)
    mag = np.log1p(mag / (np.mean(mag, axis=0) + mag.mean() * 0.4 + 1e-7))
    flux = np.vstack(transients)
    flux = np.sqrt(flux)
    strength = np.maximum(0, np.diff(flux, axis=0, prepend=flux[:1])).sum(1)
    strength = np.clip(strength / (np.percentile(strength, 96) + 1e-6), 0, 1.6)
    future = np.minimum(np.arange(len(mag)) + 2, len(mag) - 1)
    past = np.maximum(0, np.arange(len(mag)) - 2)
    novelty = np.maximum(0, mag[future] - mag[past])
    match = novelty + 0.24 * mag[future]
    match /= np.maximum(1, np.sqrt((match**2).sum(1, keepdims=True)))
    return np.ascontiguousarray(match.T, dtype="f"), strength.astype("f")


def _attacks(score, timeline):
    groups = []
    for n in sorted(score.notes, key=lambda note: note.start):
        if n.pitch is None or not 21 <= n.pitch <= 108:
            continue
        sec = timeline.tick_to_seconds(n.start)
        if not groups or sec - groups[-1][1] > 0.045:
            groups.append((n.start, sec, []))
        groups[-1][2].append(n.pitch - 21)
    return groups


def align(score: Score, path: Path, progress=None, cancelled=None) -> Alignment:
    samples = decode(path, RATE, 1)
    return match_attacks(score, samples, progress, cancelled)


def match_attacks(score: Score, samples: np.ndarray, progress=None, cancelled=None) -> Alignment:
    tl = Timeline(score)
    groups = _attacks(score, tl)
    if len(groups) < 6:
        raise ValueError("自动匹配至少需要六个不同起音，请使用手动定位。")
    if len(groups) * (samples.size // HOP + 1) > 140_000_000:
        raise ValueError("素材过长，请分段导入或使用手动定位。")
    match, flux = _features(samples)
    width = len(flux)
    # A backpointer per attack and audio frame. An open start permits an intro
    # or a single page extracted from the middle of a longer recording.
    links = np.zeros((len(groups), width), dtype=np.int16)
    best = np.zeros(width, dtype="f")
    peaks = []
    for i, (_, sec, pitches) in enumerate(groups):
        if i % 20 == 0:
            if cancelled and cancelled():
                raise InterruptedError
            if progress:
                progress(i, len(groups))
        loc = match[pitches].sum(axis=0) / np.sqrt(float(len(pitches)))
        reward = loc * 4.2 + flux * 0.28
        if i:
            delay = (sec - groups[i - 1][1]) * FPS
            # Prefer locally plausible changes, while allowing the score to
            # regain sync after an omitted beat or a wrongly recognized bar.
            advance = np.full(width, -np.inf, dtype="f")
            low = max(1, int(delay * 0.35))
            high = min(width - 1, 32767, max(low + 1, int(delay * 2.1 + 2)))
            step = max(1, (high - low) // 45)
            for shift in range(low, high + 1, step):
                penalty = 0.82 * abs(shift - delay) / max(delay, 5)
                value = best[:-shift] - penalty
                ahead = advance[shift:]
                better = value > ahead
                np.maximum(ahead, value, out=ahead)
                np.copyto(links[i, shift:], shift, where=better)
            best = advance
        best += reward
        peaks.append(float(reward.max()))
    if not np.isfinite(best).any():
        raise ValueError("录音与乐谱时长相差过大，无法匹配。")
    at = int(best.argmax())
    positions = []
    for i in range(len(groups) - 1, -1, -1):
        positions.append(at / FPS)
        at -= int(links[i, at])
    # Flux peaks one half hop after an attack. At an isolated opening use the
    # PCM onset itself so a positive source trim does not cut the first note.
    positions = np.maximum(0.0, np.array(positions[::-1]) - 0.5 / FPS)
    start = max(0, round((positions[0] - 0.12) * RATE))
    section = abs(samples.ravel()[start : round((positions[0] + 0.08) * RATE)])
    if section.size:
        threshold = max(1e-5, float(section.max()) * 0.005)
        crossing = np.flatnonzero(section > threshold)
        if crossing.size and crossing[0] > RATE * 0.045:
            positions[0] = min(positions[0], max(0.0, (start + crossing[0]) / RATE - 0.004))
    ticks, seconds, _ = zip(*groups, strict=True)
    errors = positions - np.array(seconds)
    anchors = []
    last = -1
    for i, (tick, sec) in enumerate(zip(ticks, seconds, strict=True)):
        if i and sec - last < 0.42 and i < len(groups) - 1:
            continue
        # Smooth occasional octave errors without averaging the expressive tempo away.
        around = errors[max(0, i - 2) : i + 3]
        # An isolated attack is a better landmark than distant neighbours.
        isolated = (i == 0 or sec - seconds[i - 1] > 0.36) and (
            i + 1 == len(seconds) or seconds[i + 1] - sec > 0.36
        )
        estimate = positions[i] if isolated else sec + np.median(around)
        if i and isolated:
            center = round(positions[i] * FPS + 0.5)
            begin = max(0, center - 5)
            nearby = flux[begin : center + 6]
            peak = int(nearby.argmax())
            if nearby[peak] > 0.45 and nearby[peak] > 1.4 * flux[center]:
                estimate = (begin + peak - 0.5) / FPS
        if i == 0:
            offset = float(positions[0] - sec)
            estimate = positions[0]
        relative = round(float(estimate - offset), 6)
        if tick > 0 and relative > (anchors[-1][1] if anchors else 0) + 0.01:
            anchors.append((tick, relative))
        last = sec
    confidence = float(best.max() / max(sum(peaks), 1))
    return Alignment(round(offset, 6), anchors, confidence)


def calibrated_tempos(score: Score, anchors: list[tuple[int, float]]) -> list[Tempo]:
    """Fit each interval while preserving tempo changes inside that interval."""
    if not anchors:
        return list(score.tempos)
    points = [(0, 0.0), *anchors]
    tl = Timeline(score)
    source = {0: DEFAULT_BPM, **{m.tick: m.bpm for m in score.tempos}}
    result = []
    for (a, t0), (b, t1) in zip(points, points[1:], strict=False):
        if b <= a or t1 <= t0 or not np.isfinite(t1):
            raise ValueError("校准点的拍位与原曲时间必须依次递增。")
        scale = (tl.tick_to_seconds(b) - tl.tick_to_seconds(a)) / (t1 - t0)
        bpm = source[max(t for t in source if t <= a)]
        result.append(Tempo(a, bpm * scale))
        result.extend(Tempo(t, source[t] * scale) for t in sorted(source) if a < t < b)
    end = anchors[-1][0]
    result.append(Tempo(end, source[max(t for t in source if t <= end)]))
    result.extend(Tempo(t, source[t]) for t in sorted(source) if t > end)
    return result
