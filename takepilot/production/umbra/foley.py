"""Synthesize UMBRA's continuous 20 s stereo effects stem with NumPy.

Run from any directory with a Python interpreter containing NumPy. The script
does not read any media. Cut this stem at 192000-frame intervals for dailies.
"""
from pathlib import Path
import wave

import numpy as np


RATE = 48_000
N = 20 * RATE
OUT = Path(__file__).resolve().parents[3] / 'output/umbra/work/atmosphere.wav'


def unit(x):
    return x / np.sqrt(np.mean(x*x))


def smooth(x):
    x = np.clip(x, 0, 1)
    return x*x*(3-2*x)


def render():
    rng = np.random.default_rng(71028)
    t = np.arange(N) / RATE
    field = np.zeros((2, N))

    def noise(hz, spread, size=N):
        """Noise with a soft log-frequency profile and no DC."""
        freq = np.fft.rfftfreq(size, 1/RATE)
        envelope = np.exp(-.5*(np.log(np.maximum(freq, 1)/hz)/spread)**2)
        envelope *= smooth((freq-18)/16) * smooth((14500-freq)/6000)
        spectrum = rng.standard_normal(len(freq)) + 1j*rng.standard_normal(len(freq))
        return unit(np.fft.irfft(spectrum*envelope, n=size))

    def place(signal, pan=0, offset=0):
        slot = slice(offset, offset+len(signal))
        field[0, slot] += signal*np.sqrt(1-pan)
        field[1, slot] += signal*np.sqrt(1+pan)

    def gust(center, rise, fall):
        return np.exp(-.5*((t-center)/np.where(t<center, rise, fall))**2)

    def rush(center, width, hz, level, direction):
        # One close pass. The same curved distance function drives apparent
        # velocity, time-of-flight and pan. The wake lingers behind the object.
        x = (t-center)/width
        distance = np.sqrt(1+x*x)
        retarded = t-.43*width*(distance-1)
        pan = direction*x/distance
        source = noise(hz, .5) + .34*noise(hz*3.9, .44)
        shifted = np.interp(retarded, t, source, left=0, right=0)
        place(level*shifted/(1+x*x), pan)
        place(level*.5*noise(hz*.62, .52)*gust(center+.06, width*.44, width*2), pan*.68)

    # A distant, wide mechanical wash. Keep its lowest band centered in mono.
    air = .44 + .55*gust(2.6, 1.35, .95) + .37*gust(17.2, .9, 1.7)
    place(.135*noise(65, .36)*air)
    for side in (-.9, .9):
        place(air*(.068*noise(188, .37)+.026*noise(680, .58)), side)
    place(.105*noise(335, .19)*gust(2.1, .67, 1.4), .55*np.tanh(2.5-t))

    # Drop into the ring. Fly-bys sit above a thin ribbon of particle spray.
    rush(4.15, .30, 140, .20, .7)
    for side in (-.94, .94):
        place(.054*noise(1340, .67)*gust(6.10, 1.05, 1.30), side)
    for event in [(4.89, .11, 610, .10, -.92), (5.67, .26, 224, .19, .84),
                  (6.25, .055, 1030, .095, .96), (6.59, .14, 336, .16, -.87),
                  (7.49, .27, 179, .17, -.82)]:
        rush(*event)
    for start in rng.uniform(4.04, 7.97, 128):
        length = int(RATE*rng.uniform(.023, .098))
        life = np.arange(length)/length
        tick = noise(rng.uniform(850, 5250), rng.uniform(.12, .39), length)
        tick *= smooth(life/.065)*np.exp(-7*life)
        place(tick*rng.uniform(.009, .074), rng.uniform(-.97, .97), int(start*RATE))

    # Near moon, followed by a brief hush before first light.
    rush(9.78, .71, 101, .27, .72)
    rush(10.16, .32, 360, .091, .90)
    field *= 1-.66*gust(12.24, .60, .32)
    sun = 14.20
    for side in (-.87, .87):
        place(.079*noise(612, .51)*gust(sun-.10, .70, .085), side)
    place(.145*noise(157, .29)*gust(sun-.11, .55, .07))

    # Pressure front at the limb, low-frequency decay, expanding corona.
    age = t-sun
    def decay(attack, tail):
        return smooth(age/attack)*np.exp(-np.maximum(age, 0)/tail)
    place(.18*noise(1180, .75)*decay(.004, .085))
    place(.33*noise(144, .49)*decay(.012, .51))
    place(.42*noise(63, .30)*decay(.019, .74))
    for side in (-.93, .93):
        place(.146*noise(471, .63)*decay(.07, 1.19), side)
        place(.068*noise(1940, .54)*decay(.14, 1.36), side)
        place(.042*noise(930, .28)*gust(16.75, .90, 1.32), side)

    # Independent diffuse responses, padded to avoid circular wraparound.
    dry = field.mean(axis=0)
    spectrum = np.fft.rfft(dry, 2*N)
    for ear in field:
        impulse = noise(1040, .94, RATE*2)
        impulse *= smooth((t[:len(impulse)]-.029)/.052)*np.exp(-t[:len(impulse)]/.46)
        impulse /= np.linalg.norm(impulse)
        ear += .52*np.fft.irfft(spectrum*np.fft.rfft(impulse, 2*N), 2*N)[:N]

    fade = smooth(t/.96)*smooth((t[-1]-t)/1.72)
    sound = .776*np.tanh(field*.62)*fade
    return np.rint(sound.T*32767).astype('<i2')


if __name__ == '__main__':
    samples = render()
    assert samples.shape == (N, 2)
    assert not samples[[0, -1]].any()
    assert abs(samples).max() < 26000
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT), 'wb') as dst:
        dst.setparams((2, 2, RATE, N, 'NONE', 'not compressed'))
        dst.writeframes(samples.tobytes())
    print(OUT, N, 'frames at', RATE, 'Hz')
