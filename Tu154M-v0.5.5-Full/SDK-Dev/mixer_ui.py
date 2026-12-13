"""Compact Russian Tk panel for 6-channel LIVE MIXER."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from mixer_core import CHANNELS, validate

BG, SURFACE, INK, SOFT = '#101820', '#1b2936', '#f4f8fc', '#b2c4d2'
GREEN, ALERT = '#70e4be', '#ffbc73'
SDK_PROJECT = (Path(__file__).resolve().parent / 'SDKProject').resolve()


class Panel:
    """Six-channel live mixer UI driven by external queues and stop event."""

    def __init__(self, root, commands, updates, stop):
        self.root = root
        self.commands = commands
        self.updates = updates
        self.stop = stop

        root.title('Ту-154М  ·  LIVE MIXER')
        root.configure(bg=BG)
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)

        self.state = None
        self.pending = None
        self.timer = None
        self.poll_id = None
        self.syncing = True
        self.muted_levels = None
        self.channel_muted = {}

        self.vars = {}
        self.scales = {}
        self.pct_labels = {}
        self.limit_labels = {}
        self.ch_mute_btns = {}
        self.buttons = []

        def row(parent, color, pad=0):
            r = tk.Frame(parent, bg=color)
            r.pack(fill='x', pady=pad)
            return r

        def label(parent, text, size=10, color=INK, bold=False, side='left'):
            w = tk.Label(
                parent,
                text=text,
                fg=color,
                bg=parent['bg'],
                padx=0,
                font=('Segoe UI', size, 'bold' if bold else 'normal'),
            )
            w.pack(side=side)
            return w

        def button(parent, text, command, primary=False):
            w = tk.Button(
                parent,
                text=text,
                command=command,
                font=('Segoe UI', 9, 'bold'),
                bg=GREEN if primary else '#304354',
                fg=BG if primary else INK,
                activebackground='#a8f4dc' if primary else '#3e566b',
                activeforeground=BG if primary else INK,
                relief='flat',
                cursor='hand2',
                bd=0,
                pady=6,
                padx=8,
                state='disabled',
            )
            w.pack(side='left', expand=True, fill='x', padx=3)
            self.buttons.append(w)
            return w

        body = tk.Frame(root, bg=BG, padx=18, pady=14)
        body.pack(fill='both')

        header = row(body, BG)
        label(header, 'ТУ-154М   /   LIVE MIXER', 10, SOFT, True)
        self.connection = label(header, 'Подключение…', 10, ALERT, True, 'right')

        telem = row(body, BG, (8, 6))
        self.rpm_label = label(telem, 'ВСУ: — %', 9, SOFT, True)
        self.n2_label = label(telem, 'N2: — / — / — %', 9, SOFT, False, 'right')

        box = tk.Frame(body, bg=SURFACE, padx=14, pady=10)
        box.pack(fill='x', pady=(2, 8))

        for idx, (key, (title, max_pct)) in enumerate(CHANNELS.items()):
            ch_frame = row(box, SURFACE, (0 if idx == 0 else 4, 0))
            top = row(ch_frame, SURFACE)
            label(top, title, 10, INK, True)
            lim = tk.Label(
                top,
                text='',
                fg=ALERT,
                bg=SURFACE,
                font=('Segoe UI', 8, 'bold'),
                padx=6,
            )
            lim.pack(side='left')
            self.limit_labels[key] = lim

            ch_btn = tk.Button(
                top,
                text='Выкл',
                command=lambda k=key: self.toggle_channel(k),
                font=('Segoe UI', 8, 'bold'),
                bg='#304354',
                fg=INK,
                activebackground='#3e566b',
                activeforeground=INK,
                relief='flat',
                cursor='hand2',
                bd=0,
                pady=1,
                padx=7,
                state='disabled',
            )
            ch_btn.pack(side='right', padx=(8, 0))
            self.buttons.append(ch_btn)
            self.ch_mute_btns[key] = ch_btn

            pct = label(top, '100%', 10, GREEN, True, 'right')
            self.pct_labels[key] = pct

            var = tk.IntVar(master=root, value=100)
            self.vars[key] = var
            scale = tk.Scale(
                ch_frame,
                from_=0,
                to=int(max_pct),
                resolution=1,
                variable=var,
                orient='horizontal',
                length=400,
                width=12,
                sliderlength=20,
                showvalue=False,
                bd=0,
                highlightthickness=0,
                relief='flat',
                bg=GREEN,
                troughcolor='#435767',
                activebackground='#adf6e1',
                state='disabled',
            )
            scale.pack(fill='x', pady=(3, 0))
            self.scales[key] = scale

        for key, var in self.vars.items():
            var.trace_add('write', lambda *_args, k=key: self._on_var(k))
        self.syncing = False

        presets = row(body, BG, (2, 3))
        self.mute_btn = button(presets, 'Mute', self.toggle_mute)
        self.apu50_btn = button(presets, 'ВСУ 50%', self.preset_apu_50)
        self.reset_btn = button(presets, 'Сброс · 100%', self.reset_all, primary=True)

        files = row(body, BG, (2, 4))
        button(files, 'Загрузить JSON', self.load)
        button(files, 'Сохранить JSON', self.save)

        self.note = tk.Label(
            body,
            text='Ожидание подключения к SimConnect…',
            bg=BG,
            fg=SOFT,
            wraplength=410,
            justify='left',
            font=('Segoe UI', 9),
            anchor='w',
        )
        self.note.pack(fill='x', pady=(4, 2))

        self.top = tk.BooleanVar(master=root, value=False)
        tk.Checkbutton(
            body,
            text='Поверх других окон',
            variable=self.top,
            bg=BG,
            fg=SOFT,
            activebackground=BG,
            activeforeground=INK,
            selectcolor=SURFACE,
            font=('Segoe UI', 9),
            command=lambda: self.root.attributes('-topmost', bool(self.top.get())),
        ).pack(anchor='w')

        self.poll_id = self.root.after(60, self.poll)

    def _current_levels(self):
        return {k: int(round(self.vars[k].get())) for k in CHANNELS}

    def _set_mute_label(self):
        self.mute_btn.configure(text='Вернуть звук' if self.muted_levels is not None else 'Mute')

    def _set_channel_mute_label(self, key):
        muted = key in self.channel_muted
        self.ch_mute_btns[key].configure(
            text='Вернуть' if muted else 'Выкл',
            bg=ALERT if muted else '#304354',
            fg=BG if muted else INK,
            activebackground='#ffd29d' if muted else '#3e566b',
            activeforeground=BG if muted else INK,
        )

    def _clear_channel_mutes(self):
        for key in list(self.channel_muted):
            self.channel_muted.pop(key, None)
            self._set_channel_mute_label(key)

    def _apply_vars(self, levels):
        self.syncing = True
        try:
            for key in CHANNELS:
                val = int(round(levels[key]))
                self.vars[key].set(val)
                self.pct_labels[key].configure(text=f'{val}%')
        finally:
            self.syncing = False

    def _schedule_send(self):
        if self.timer is None:
            self.timer = self.root.after(70, self.send)

    def _on_var(self, key):
        if self.syncing or key not in self.vars or key not in self.pct_labels:
            return
        val = int(round(self.vars[key].get()))
        self.pct_labels[key].configure(text=f'{val}%')
        if self.state is None:
            return
        self.muted_levels = None
        self._set_mute_label()
        if key in self.channel_muted:
            self.channel_muted.pop(key, None)
            self._set_channel_mute_label(key)
        self.pending = self._current_levels()
        self._schedule_send()

    def _commit_levels(self, levels):
        if self.state is None:
            return
        self._apply_vars(levels)
        self.pending = dict(levels)
        self._schedule_send()

    def send(self):
        self.timer = None
        if self.state is not None and self.pending is not None:
            self.commands.put(dict(self.pending))

    def toggle_channel(self, key):
        if self.state is None or key not in CHANNELS:
            return
        if key in self.channel_muted:
            restored = self.channel_muted.pop(key)
            self._set_channel_mute_label(key)
            self.muted_levels = None
            self._set_mute_label()
            levels = self._current_levels()
            levels[key] = restored
            self._commit_levels(levels)
        else:
            cur = int(round(self.vars[key].get()))
            if cur > 0:
                self.channel_muted[key] = cur
                self._set_channel_mute_label(key)
                levels = self._current_levels()
                levels[key] = 0
                self._commit_levels(levels)

    def toggle_mute(self):
        if self.state is None:
            return
        if self.muted_levels is None:
            cur = self._current_levels()
            if any(v > 0 for v in cur.values()):
                self.muted_levels = cur
                self._set_mute_label()
                self._commit_levels({k: 0 for k in CHANNELS})
        else:
            restored = dict(self.muted_levels)
            self.muted_levels = None
            self._set_mute_label()
            self._commit_levels(restored)

    def reset_all(self):
        if self.state is None:
            return
        self.muted_levels = None
        self._set_mute_label()
        self._clear_channel_mutes()
        self._commit_levels({k: 100 for k in CHANNELS})

    def preset_apu_50(self):
        if self.state is None or 'apu' not in CHANNELS:
            return
        self.muted_levels = None
        self._set_mute_label()
        if 'apu' in self.channel_muted:
            self.channel_muted.pop('apu', None)
            self._set_channel_mute_label('apu')
        levels = self._current_levels()
        levels['apu'] = 50
        self._commit_levels(levels)

    def _set_controls_state(self, active):
        state = 'normal' if active else 'disabled'
        for scale in self.scales.values():
            scale.configure(state=state)
        for btn in self.buttons:
            btn.configure(state=state)

    def poll(self):
        latest = None
        while not self.updates.empty():
            latest = self.updates.get_nowait()

        if latest is not None:
            if isinstance(latest, str):
                self.state = None
                self.pending = None
                self._set_controls_state(False)
                self.connection.configure(text='●  Нет связи', fg=ALERT)
                self.rpm_label.configure(text='ВСУ: — %')
                self.n2_label.configure(text='N2: — / — / — %')
                for lim in self.limit_labels.values():
                    lim.configure(text='')
                self.note.configure(text=latest, fg=ALERT)
            elif isinstance(latest, dict):
                self.state = latest
                self._set_controls_state(True)
                self.connection.configure(text='●  SimConnect', fg=GREEN)

                rpm = float(latest.get('rpm', 0.0))
                n2_raw = list(latest.get('n2', (0.0, 0.0, 0.0)))
                n2_vals = [float(n2_raw[i]) if i < len(n2_raw) else 0.0 for i in range(3)]
                self.rpm_label.configure(text=f'ВСУ: {rpm:.1f}%')
                self.n2_label.configure(
                    text=f'N2: {n2_vals[0]:.1f} / {n2_vals[1]:.1f} / {n2_vals[2]:.1f}%'
                )

                limited = set(latest.get('limited') or ())
                for key, lim in self.limit_labels.items():
                    lim.configure(text='100 Output' if key in limited else '')

                levels = latest.get('levels') or {}
                if all(k in levels for k in CHANNELS):
                    if self.pending is None or (
                        self.timer is None
                        and all(int(round(self.pending[k])) == int(round(levels[k])) for k in CHANNELS)
                    ):
                        self.pending = None
                        self._apply_vars(levels)

                if limited:
                    names = ', '.join(CHANNELS[k][0] for k in CHANNELS if k in limited)
                    self.note.configure(
                        text=f'Ограничено потолком 100 Output: {names}.',
                        fg=ALERT,
                    )
                else:
                    self.note.configure(
                        text='Связь активна. Громкость следует оборотам в текущем сеансе.',
                        fg=SOFT,
                    )

        self.poll_id = self.root.after(60, self.poll)

    def load(self):
        if self.state is None:
            return
        path = filedialog.askopenfilename(
            parent=self.root,
            filetypes=[('Профиль микшера', '*.json')],
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            levels = validate(data)
            self.muted_levels = None
            self._set_mute_label()
            self._clear_channel_mutes()
            self._commit_levels(levels)
        except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, OverflowError) as exc:
            messagebox.showerror('Профиль не загружен', str(exc), parent=self.root)

    def save(self):
        if self.state is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            defaultextension='.json',
            initialfile='mixer_profile.json',
            filetypes=[('Профиль микшера', '*.json')],
        )
        if not path:
            return
        try:
            dest = Path(path).resolve()
            if dest.suffix.lower() != '.json':
                raise ValueError('Выберите файл с расширением .json.')
            if dest == SDK_PROJECT or dest.is_relative_to(SDK_PROJECT):
                raise ValueError('Запись в SDKProject запрещена.')
            if dest.exists():
                if dest.is_symlink() or not dest.is_file():
                    raise ValueError('Запрещено заменять этот объект.')
                try:
                    existing = json.loads(dest.read_text(encoding='utf-8-sig'))
                    validate(existing)
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
                    raise ValueError('Запрещено заменять чужой файл: это не профиль микшера.') from exc

            payload = validate(self._current_levels())
            dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        except (OSError, ValueError, TypeError, OverflowError) as exc:
            messagebox.showerror('Профиль не сохранён', str(exc), parent=self.root)

    def close(self):
        ans = messagebox.askyesnocancel(
            'Выход из LIVE MIXER',
            'При закрытии окна громкость перестанет следовать оборотам.\n\n'
            'Свернуть окно вместо выхода?\n'
            '(Да — свернуть, Нет — выйти и остановить микшер)',
            icon='warning',
            parent=self.root,
        )
        if ans is True:
            self.root.iconify()
            return
        if ans is False:
            if self.timer is not None:
                self.root.after_cancel(self.timer)
                self.timer = None
            if self.poll_id is not None:
                self.root.after_cancel(self.poll_id)
                self.poll_id = None
            self.stop.set()
            self.root.destroy()
