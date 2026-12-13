"""Local LIVE-01 panel. Tk owns the UI, one worker owns SimConnect."""
import json
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import live_gpu as gpu

BG, SURFACE, INK, SOFT = '#101820', '#1b2936', '#f4f8fc', '#b2c4d2'
GREEN, ALERT = '#70e4be', '#ffbc73'


def monitor(commands, updates, stop):
    """Coalesce slider motion. Discard pending writes on connection loss."""
    while not stop.is_set():
        client = None
        try:
            expected = gpu.live_hash(gpu.PROJECT)
            gpu.verify_vfs(expected)
            client = gpu.Link()
            state = client.start()
            checked = time.monotonic()
            while not stop.is_set():
                updates.put((state, None))
                try:
                    request = commands.get(timeout=.35)
                except queue.Empty:
                    request = None
                while not commands.empty():
                    request = commands.get_nowait()
                if stop.is_set():
                    break
                if request is not None or time.monotonic() - checked > 5:
                    gpu.verify_vfs(expected)
                    checked = time.monotonic()
                if request is not None:
                    state = client.gain(request)
                else:
                    state = client.sample()
        except Exception as exc:
            updates.put((None, str(exc)))
        finally:
            if client is not None:
                client.disconnect()
        if stop.wait(2):
            break
        while not commands.empty():
            commands.get_nowait()


class Panel:
    def __init__(self, root):
        self.root = root
        root.title('Ту-154М  ·  Звук GPU')
        root.configure(bg=BG)
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.commands, self.updates = queue.Queue(), queue.Queue()
        self.stop = threading.Event()
        self.state = self.pending = self.timer = None
        self.buttons = []

        def row(parent, color, pad=0):
            r = tk.Frame(parent, bg=color)
            r.pack(fill='x', pady=pad)
            return r

        def label(parent, text, size=10, color=INK, bold=False, side='left'):
            w = tk.Label(parent, text=text, fg=color, bg=parent['bg'], padx=0,
                         font=('Segoe UI', size, 'bold' if bold else 'normal'))
            w.pack(side=side)
            return w

        def button(parent, text, command, primary=False):
            w = tk.Button(parent, text=text, command=command, font=('Segoe UI', 10, 'bold'),
                          bg=GREEN if primary else '#304354', fg=BG if primary else INK,
                          activebackground='#a8f4dc', activeforeground=BG, relief='flat',
                          cursor='hand2', bd=0, pady=7, padx=10, state='disabled')
            w.pack(side='left', expand=True, fill='x', padx=3)
            self.buttons.append(w)
            return w

        body = tk.Frame(root, bg=BG, padx=20, pady=16)
        body.pack(fill='both')
        header = row(body, BG)
        label(header, 'ТУ-154М   /   DEV', 10, SOFT, True)
        self.connection = label(header, 'Подключение…', 10, ALERT, True, 'right')
        box = tk.Frame(body, bg=SURFACE, padx=16, pady=14)
        box.pack(fill='x', pady=(14, 8))
        line = row(box, SURFACE)
        label(line, 'Наземное питание · GPU', 13, INK, True)
        self.percent = label(line, '— %', 19, GREEN, True, 'right')
        label(row(box, SURFACE), 'Громкость рабочего гула', 10, SOFT)
        self.value = tk.DoubleVar(value=100)
        self.slider = tk.Scale(box, from_=0, to=100, resolution=1, variable=self.value,
                               orient='horizontal', length=402, width=15, sliderlength=24,
                               showvalue=False, bd=0, highlightthickness=0, relief='flat',
                               bg=GREEN, troughcolor='#435767', activebackground='#adf6e1',
                               state='disabled')
        self.syncing = False
        self.value.trace_add('write', self.changed)
        self.slider.pack(fill='x', pady=(15, 5))
        ticks = row(box, SURFACE)
        label(ticks, '0%   Тишина', 9, SOFT)
        label(ticks, '100%   Исходный уровень', 9, SOFT, side='right')
        presets = row(box, SURFACE, (14, 0))
        self.mute = button(presets, 'Выключить', lambda: self.select(0))
        self.half = button(presets, '50%', lambda: self.select(50))
        self.reset = button(presets, 'Сброс · 100%', lambda: self.select(100), True)
        info = row(body, BG, 6)
        self.presence = label(info, 'GPU —', 10, SOFT, True)
        self.actual = label(info, 'Уровень в MSFS —', 10, SOFT, side='right')
        files = row(body, BG, 6)
        button(files, 'Загрузить профиль', self.load)
        button(files, 'Сохранить профиль', self.save)
        self.note = tk.Label(body, bg=BG, fg=SOFT, wraplength=420, justify='left',
                             font=('Segoe UI', 9), anchor='w')
        self.note.pack(fill='x', pady=(7, 0))
        self.top = tk.BooleanVar()
        tk.Checkbutton(body, text='Поверх других окон', variable=self.top,
                       bg=BG, fg=SOFT, activebackground=BG, activeforeground=INK,
                       selectcolor=SURFACE, font=('Segoe UI', 9),
                       command=lambda: root.attributes('-topmost', self.top.get())).pack(anchor='w')
        self.worker = threading.Thread(target=monitor, args=(self.commands, self.updates, self.stop),
                                       daemon=True)
        self.worker.start()
        self.poll()

    def changed(self, *_):
        if not self.syncing:
            self.select(self.value.get())

    def display(self, level):
        self.syncing = True
        try:
            self.value.set(level)
            self.percent.config(text=f'{level:g}%')
        finally:
            self.syncing = False

    def select(self, value):
        if self.state is None:
            return
        target = gpu.valid(float(value))
        self.display(target)
        self.pending = target
        if self.timer is None:
            self.timer = self.root.after(70, self.send)

    def send(self):
        self.timer = None
        if self.state is not None and self.pending is not None:
            self.commands.put(self.pending)

    def poll(self):
        while not self.updates.empty():
            self.state, error = self.updates.get_nowait()
            active = self.state is not None
            for w in [self.slider, *self.buttons]:
                w.configure(state='normal' if active else 'disabled')
            if not active:
                self.pending = None
                self.connection.config(text='●  Нет связи', fg=ALERT)
                self.presence.config(text='GPU —', fg=SOFT)
                self.actual.config(text='Уровень в MSFS —')
                self.percent.config(text='— %')
                self.note.config(text='Проверьте MSFS, VFS Projector и сборку LIVE-01. '+error,
                                 fg=ALERT)
                continue
            s = self.state
            level = s['gpu_percent']
            if self.pending is None or (self.timer is None and abs(self.pending-level) < 1e-5):
                self.pending = None
                self.display(level)
            self.connection.config(text='●  SimConnect', fg=GREEN)
            self.actual.config(text=f'Уровень в MSFS  {level:g}%')
            present = .5 <= s['present'] <= 1.5
            self.presence.config(text='GPU подключён' if present else 'GPU отсутствует',
                                 fg=GREEN if present else SOFT)
            cut = abs(s['master_cut']) > .000001
            self.note.config(text=('Звук отключён в самолёте.' if cut else
                             'При закрытии уровень сохраняется в текущем сеансе MSFS.'),
                             fg=ALERT if cut else SOFT)
        self.root.after(60, self.poll)

    def load(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[('Профиль GPU','*.json')])
        if path:
            try:
                self.select(gpu.profile(Path(path)))
            except (ValueError, OSError, OverflowError) as exc:
                messagebox.showerror('Профиль не загружен', str(exc), parent=self.root)

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension='.json',
                                            initialfile='GPU.json', filetypes=[('Профиль GPU','*.json')])
        if path:
            try:
                dest = Path(path).resolve()
                if dest.suffix.lower() != '.json' or dest.is_relative_to(gpu.PROJECT.resolve()):
                    raise ValueError('Выберите файл .json вне SDKProject.')
                dest.write_text(json.dumps({'gpu_percent': self.value.get()}), encoding='utf-8')
            except (OSError, ValueError) as exc:
                messagebox.showerror('Профиль не сохранён', str(exc), parent=self.root)

    def close(self):
        self.stop.set()
        self.root.destroy()


if __name__ == '__main__':
    app = tk.Tk()
    Panel(app)
    app.mainloop()
