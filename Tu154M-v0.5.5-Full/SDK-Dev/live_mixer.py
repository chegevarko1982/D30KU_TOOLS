"""DEV-only live cabin mixer. No aircraft variable is a write target."""
import ctypes as C
from collections import deque
import math
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox

import live_gpu as gpu
import live_xml as xml
from mixer_core import INPUTS, CHANNELS, calculate, render, validate

WRITE = 500
ECHO = 100
DEFAULTS = {k: 100 for k in CHANNELS}


class Mixer(gpu.Link):
    def begin(self, layers):
        self.connect()
        for i, (name, unit) in enumerate(INPUTS, 1):
            self.subscribe_one(i, name, unit, 0)
        self.width = len(layers)
        for i, layer in enumerate(layers):
            if not layer.name.startswith('D30KU_DEV_MX_'):
                raise ValueError('Unexpected write target')
            name = 'L:' + layer.name
            self.track(self.add(self.h, WRITE, name.encode(), b'number', 4, 0., 0xffffffff), name)
            self.subscribe_one(ECHO+i, name, 'number', 3)
        if self.errors:
            raise RuntimeError(self.errors[:2])

    def subscribe_one(self, i, name, unit, interval):
        self.track(self.add(self.h, i, name.encode(), unit.encode(), 4, 0., 0xffffffff), name)
        self.track(self.request(self.h, i, i, 0, 3, 0, 0, interval, 0), name)

    def send(self, outputs):
        if len(outputs) != self.width or not all(0 <= v <= 100 for v in outputs):
            raise ValueError('Invalid output')
        packet = (C.c_double * self.width)(*outputs)
        # One packed FLOAT64 structure. Never use a subscription ID here.
        if self._set(self.h, WRITE, 0, 0, 1, C.sizeof(packet), C.byref(packet)) < 0:
            raise RuntimeError('SimConnect write failed')


def run(link, layers, expected, commands, updates, stop):
    link.begin(layers)
    levels = DEFAULTS.copy()
    history = deque(maxlen=150)
    inputs, confirmed = {}, {}
    start = checked = time.monotonic()
    report = sent = 0
    values = None
    while not stop.wait(.005):
        now = time.monotonic()
        changed = False
        for event in link.drain():
            if event[0] in ('exception', 'quit'):
                raise RuntimeError(str(event))
            if event[0] != 'value':
                continue
            _, idx, value = event
            if not math.isfinite(value):
                raise ValueError('Invalid SimConnect value')
            if 1 <= idx <= len(INPUTS):
                inputs[idx] = (value, now)
            elif ECHO <= idx < ECHO+len(layers):
                i = idx-ECHO
                if any(now-t < 1 and abs(frame[i]-value) < .0001 for t, frame in reversed(history)):
                    confirmed[i] = now
        if link.errors:
            raise RuntimeError(link.errors[:2])
        if now - min((inputs.get(i, (0, start))[1] for i in range(1,len(INPUTS)+1))) > 4:
            raise TimeoutError('Нет данных MSFS')
        if now - min(confirmed.get(i, start) for i in range(len(layers))) > 5:
            raise TimeoutError('MSFS не подтвердил запись уровней')
        if len(inputs) < len(INPUTS):
            continue
        while not commands.empty():
            levels = validate(commands.get_nowait())
            changed = True
        if changed or now-checked > 3:
            gpu.verify_vfs(expected)
            checked = now
            if changed:
                history.clear()
                confirmed.clear()
                start = now
                values = None
        current = [inputs[i][0] for i in range(1,len(INPUTS)+1)]
        outputs, limited = calculate(layers, current, levels)
        if outputs != values or now-sent > .45:
            link.send(outputs)
            values, sent = outputs, now
            history.append((now, outputs))
        if now-report > .12 and len(confirmed) == len(layers) and now-min(confirmed.values()) < 1:
            updates.put(dict(levels=levels.copy(), limited=limited, rpm=current[0], n2=current[3:]))
            report = now
    if inputs and len(inputs) == len(INPUTS):
        gpu.verify_vfs(expected)
        link.send(calculate(layers, [inputs[i][0] for i in range(1,len(INPUTS)+1)], DEFAULTS)[0])


def monitor(commands, updates, stop):
    while not stop.is_set():
        link = None
        try:
            while not commands.empty():
                commands.get_nowait()
            spatial = xml.position_apu(xml.render(xml.baseline(xml.PROJECT)))
            data, layers = render(spatial)
            expected = xml.sha(data)
            gpu.verify_vfs(expected)
            link = Mixer()
            run(link, layers, expected, commands, updates, stop)
        except Exception as exc:
            updates.put(str(exc))
        finally:
            if link:
                link.disconnect()
        stop.wait(2)


def main():
    from mixer_ui import Panel
    root = tk.Tk()
    root.withdraw()
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [C.c_void_p, C.c_int, C.c_wchar_p]
    kernel.CreateMutexW.restype = C.c_void_p
    handle = kernel.CreateMutexW(None, False, r'Local\D30KU_DEV_MIXER')
    if not handle or C.get_last_error() == 183:
        messagebox.showwarning('LIVE MIXER', 'Проверьте, не открыт ли уже микшер.', parent=root)
        root.destroy()
        return
    commands, updates, stop = queue.Queue(), queue.Queue(), threading.Event()
    panel = Panel(root, commands, updates, stop)
    worker = threading.Thread(target=monitor, args=(commands, updates, stop), daemon=True)
    worker.start()
    root.deiconify()
    try:
        root.mainloop()
    finally:
        stop.set()
        worker.join(timeout=3)


if __name__ == '__main__':
    main()
