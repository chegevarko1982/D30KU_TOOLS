"""Offline level/pan approximation for a repeatable 3-seat functional listening test."""

import csv
import json

import numpy as np
from scipy.io import wavfile

import space04_media as m
from space04_author import DST

FS = m.FS
DURATION = 36
CAMERAS = ("Captain", "First Officer", "Flight Engineer")


def gains(k, eye, yaw):
    pos, curve = m.info(k)
    dx, dy, dz = np.array(m.POS[pos]) - eye
    dist = np.linalg.norm([dx, dy, dz])
    spread, pts = m.CURVES[curve]
    level = 10 ** (np.interp(dist, *np.array(pts).T) / 20)
    side = (dx * np.cos(yaw) - dz * np.sin(yaw)) / dist
    theta = np.pi / 4 * (1 + side * (1 - spread / 100))
    return np.stack((np.cos(theta), np.sin(theta)), axis=-1) * np.sqrt(2) * level


def audio(folder):
    return {
        k: m.read((m.PROJECT if k in m.OLD else folder) / m.wav(k))[1]
        for k in [*m.OLD, *m.RELAY, *(k for v in m.REPLACE.values() for k in v)]
    }


def render(x, seat, spatial):
    camera = json.loads((m.OUT / "geometry.json").read_text())["cameras"][seat]
    eye = np.array(camera["xyz_m"])
    heading = camera["pitch_bank_heading_deg"][2]
    track = np.zeros((FS * DURATION, 2))

    def put(k, start, end=None, attack=0.12, release=0.25, age=False):
        source = x[k]
        n = round(start * FS)
        length = len(source) if end is None else round((end - start) * FS)
        t = np.arange(length) / FS
        assert 0 < length <= len(track) - n, (k, length, len(track) - n)
        y = np.resize(source, length)
        if end is not None:
            y *= np.clip(t / attack, 0, 1) * np.clip((t[-1] - t) / release, 0, 1)
        if age:
            y *= np.sin(np.clip(t / 2.8, 0, 1) * np.pi / 2) ** 3
        # Turn right and return during PTS and main VU operation.
        sec = t + start
        if k == "v2":
            y *= np.clip((sec - 15.5) / 0.2, 0, 1)
        if k == "v1":
            y *= np.clip((19.2 - sec) / 0.2, 0, 1)
        turn = sum(
            np.interp(sec, [a, a + 0.8, a + 1.6, a + 2.4], [0, 90, 90, 0])
            for a in (1.55, 16.0)
        )
        g = gains(k, eye, np.deg2rad(heading + turn)) if spatial else np.ones(2)
        track[n : n + length] += y[:, None] * g

    put("bat_click", 0.25)
    put("pts_start", 0.7)
    put("pts_run_lp", 0.7 + len(x["pts_start"]) / FS - 0.075, 4.35, 0.075, 0.18)
    put("agr", 4.45, 7.3)
    for i in range(3):
        put(f"f{i + 1}", 7.45 + 1.25 * i, 8.6 + 1.25 * i)
    for k in ("v1", "v2", "low"):
        put(k, 11.5, 21.25, age=True)
    put("vu_start", 11.5)
    put("vu_run", 11.5 + len(x["vu_start"]) / FS, 21.25)
    put("r1_on", 11.6)
    put("r2_on", 15.6)
    put("r1_off", 19.1)
    put("r2_off", 21.1)
    put("reserve", 21.6, 23.25)
    put("rr_on", 21.7)
    put("rr_off", 23.1)
    put("po_start", 23.55)
    put("po_run_lp", 23.55 + len(x["po_start"]) / FS - 0.075, 27.65, 0.075, 0.18)
    put("po_stop", 27.55)
    return track


def main(folder=DST):
    x = audio(folder)
    cameras = json.loads((m.OUT / "geometry.json").read_text())["cameras"]
    with (m.OUT / "levels.csv").open("w", encoding="utf-8", newline="") as file:
        w = csv.writer(file)
        w.writerow(["seat", "source", "left_db", "right_db", "right_minus_left_db"])
        for seat in CAMERAS:
            eye = np.array(cameras[seat]["xyz_m"])
            yaw = np.deg2rad(cameras[seat]["pitch_bank_heading_deg"][2])
            if seat != "Flight Engineer":
                near, far = ("v1", "v2") if seat == "Captain" else ("v2", "v1")
                assert np.linalg.norm(gains(near, eye, yaw)) > np.linalg.norm(
                    gains(far, eye, yaw)
                )
            for k in x:
                left, right = 20 * np.log10(gains(k, eye, yaw))
                w.writerow([seat, k, *np.round([left, right, right - left], 3)])
                if seat == CAMERAS[-1] and k in ("pts_start", "po_start"):
                    assert right > left
                if seat == CAMERAS[-1] and k == "agr":
                    assert left > right
                if seat != CAMERAS[-1] and k == "v1":
                    assert left > right
                if seat != CAMERAS[-1] and k == "v2":
                    assert right > left
                assert np.allclose(gains(k, eye, yaw + np.pi), gains(k, eye, yaw)[::-1])
    a = render(x, CAMERAS[0], False)
    b = np.concatenate([render(x, s, True) for s in CAMERAS])
    scale = 10 ** (-1 / 20) * 32767 / max(np.abs(a).max(), np.abs(b).max())
    for name, y in [("control", a), ("SPACE04-ELEC04", b)]:
        dest = m.OUT / (name + ".wav")
        pcm = np.rint(y * scale).astype("<i2")
        wavfile.write(dest, FS, pcm)
        r, out = wavfile.read(dest)
        assert r == FS and np.array_equal(pcm, out)
        assert np.max(np.abs(out)) < 32767
        assert np.array_equal(out[:, 0], out[:, 1]) == (name == "control")
        assert np.std(y.mean(axis=1)) / np.std(y) > 0.85
        print(
            name,
            len(y) / FS,
            round(20 * np.log10(np.max(np.abs(out)) / 32768), 2),
            m.chk.sha256_file(dest)[:12],
        )


if __name__ == "__main__":
    main()
