"""The RideWorks Live HUD: a borderless bottom-edge strip rendered with Tk.

The HUD is a thin presentation layer. It owns a :class:`~rideworks.live.telemetry.TelemetryEngine`
and a :class:`~rideworks.live.telemetry.SauceClient`, and redraws from a
:class:`~rideworks.live.render.RenderPlan`. All of the parsing, freshness and
availability logic lives in pure modules, so this file only binds that logic to
widgets and to the guarded Windows helpers.

On Windows a color-keyed text window sits over a translucent background.
Both windows pass input through to the application below.
"""

import tkinter as tk
from tkinter import font as tkfont

from . import render as render_mod
from . import telemetry as telemetry_mod
from . import win32
from .fields import UNAVAILABLE, IDLE, STALE, MISSING

STATUS_COLORS = {
    UNAVAILABLE: '#6f7d8c',
    IDLE: '#6f7d8c',
    STALE: '#e0975a',
    MISSING: '#6f7d8c',
}


class HudApp:
    """Own the Tk root window and drive it from telemetry snapshots."""

    def __init__(self, layout, rider, *, units=None, url=telemetry_mod.DEFAULT_URL,
                 engine=None, client_factory=telemetry_mod.SauceClient, root=None,
                 show=True):
        self.layout = layout
        self.rider = rider
        self.units = units or rider.units
        self.url = url
        self._client_factory = client_factory
        self._own_root = root is None
        self.root = root or tk.Tk()
        self.root.withdraw()
        self.backdrop = None
        if win32.IS_WINDOWS:
            self.backdrop = tk.Toplevel(self.root)
            self.backdrop.withdraw()
            self.backdrop.overrideredirect(True)
        self.root.title('RideWorks Live')
        self.root.overrideredirect(True)
        self.root.configure(bg=self.layout['style']['background'])
        self.engine = engine or telemetry_mod.TelemetryEngine(layout, rider)
        self._client = None
        self._pending = None
        self._built = False
        self._visible = show
        self._click_through = 'unsupported: not applied'
        self._hotkey_status = 'disabled'
        self._hotkey = None
        self._build()
        self.apply_layout(layout)
        self._render(self.engine.snapshot()[0])
        if self.backdrop:
            win32.release_initial_focus(self.backdrop, self.root)
        if show:
            self._show()
        self.root.protocol('WM_DELETE_WINDOW', self.quit)
        self._bind_keys()

    # -- construction ------------------------------------------------------
    def _build(self):
        bg = self.layout['style']['background']
        self.frame = tk.Frame(self.root, bg=bg, highlightthickness=0, bd=0)
        self.frame.pack(fill='both', expand=True)
        self.banner = tk.Label(self.frame, text='', anchor='w', bg=bg,
                               fg=self.layout['style']['text_color'],
                               font=('Segoe UI', -max(9, self.layout['style']['font_size'] // 3)))
        self.cells_frame = tk.Frame(self.frame, bg=bg)
        self.cells_frame.pack(fill='both', expand=True)
        self._built = True

    def _place(self):
        bounds = win32.monitor_bounds(self.layout['monitor'])
        if bounds is None and win32.IS_WINDOWS:
            raise RuntimeError('Unable to determine a safe Windows work area.')
        if bounds is None:
            screen_w = self.root.winfo_screenwidth()
            screen_h = self.root.winfo_screenheight()
            left, top, right, bottom = 0, 0, screen_w, screen_h
        else:
            left, top, right, bottom = bounds
        width = max(200, right - left)
        height = self.layout['height']
        geometry = f'{width}x{height}+{left}+{bottom - height}'
        if self.backdrop:
            style = self.layout['style']
            self.backdrop.configure(bg=style['background'])
            self.backdrop.attributes('-alpha', style['background_opacity'])
            self.root.attributes('-transparentcolor', style['background'])
        for window in (self.backdrop, self.root):
            if window is not None:
                window.geometry(geometry)
                window.attributes('-topmost', True)
                window.update_idletasks()
                self._click_through = win32.make_click_through(window)
                if win32.IS_WINDOWS and self._click_through != 'ok':
                    self.root.withdraw()
                    self.backdrop.withdraw()
                    raise RuntimeError(self._click_through)

    def _show(self):
        if self.backdrop:
            self.backdrop.deiconify()
        self.root.deiconify()
        if self.backdrop:
            self.root.lift(self.backdrop)

    def _bind_keys(self):
        self.root.bind('<Escape>', lambda event: self.quit())
        self.root.bind('<KeyPress-h>', lambda event: self.toggle())

    def apply_hotkey(self, spec):
        self._hotkey = win32.GlobalHotkey(spec, callback=self._toggle_from_thread).start()
        self._hotkey_status = self._hotkey.status
        return self._hotkey_status

    def _toggle_from_thread(self):
        try:
            self.root.after(0, self.toggle)
        except RuntimeError:
            pass

    # -- layout ------------------------------------------------------------
    def apply_layout(self, layout):
        self.layout = layout
        self.engine.set_layout(layout)
        style = layout['style']
        self.units = self.rider.units
        self.root.configure(bg=style['background'])
        self.cells_frame.configure(bg=style['background'])
        self.frame.configure(bg=style['background'])
        self.banner.configure(bg=style['background'], fg=style['text_color'],
                              font=('Segoe UI', -max(9, style['font_size'] // 3)))
        label_font = tkfont.Font(family='Segoe UI', size=-max(8, style['font_size'] // 3))
        value_font = tkfont.Font(family='Segoe UI', size=-style['font_size'], weight='bold')
        self._fonts = (label_font, value_font)  # Keep Tk named fonts alive.
        for child in self.cells_frame.winfo_children():
            child.destroy()
        self._cell_widgets = []
        for cell in layout['fields']:
            holder = tk.Frame(self.cells_frame, bg=style['background'])
            holder.pack(side='left', fill='both', expand=True)
            caption = tk.Label(holder, text='', anchor='w', bg=style['background'],
                               fg=style['label_color'], font=label_font)
            caption.pack(fill='x', padx=6)
            value = tk.Label(holder, text='', anchor='w', bg=style['background'],
                             fg=style['value_color'], font=value_font)
            value.pack(fill='x', padx=6)
            self._cell_widgets.append((cell, caption, value))
        self._place()
        if self.backdrop and self.root.winfo_ismapped():
            self.root.lift(self.backdrop)

    # -- telemetry ---------------------------------------------------------
    def start(self):
        self._client = self._client_factory(
            self.url, engine=self.engine,
            on_snapshot=self._on_snapshot_threadsafe, on_link=self._on_link_threadsafe)
        self._client.start()
        return self

    def _on_snapshot_threadsafe(self, snapshot, changed):
        try:
            self.root.after(0, lambda: self._render(snapshot))
        except RuntimeError:
            pass

    def _on_link_threadsafe(self, link):
        pass

    def _render(self, snapshot):
        plan = render_mod.plan(self.layout, snapshot, self.units)
        self.banner.configure(text=plan.banner)
        if plan.banner:
            self.banner.pack(fill='x', padx=6, pady=(4, 0), before=self.cells_frame)
        else:
            self.banner.pack_forget()
        by_field = {cell['field']: cell for cell in plan.cells}
        for field_id, caption, value in self._cell_widgets:
            cell = by_field[field_id]
            status = render_mod.status_text(cell)
            if cell['value'] is not None:
                value.configure(text=f"{cell['value']} {cell['unit']}".strip(),
                                fg=self.layout['style']['value_color'])
            else:
                value.configure(text=status,
                                fg=STATUS_COLORS.get(cell['state'], self.layout['style']['value_color']))
            caption.configure(text=cell['label'])
        self._last_snapshot = snapshot

    # -- window ------------------------------------------------------------
    def toggle(self):
        if self._visible:
            self.root.withdraw()
            if self.backdrop:
                self.backdrop.withdraw()
            self._visible = False
        else:
            self._show()
            self._visible = True
        return self._visible

    @property
    def status(self):
        return {
            'click_through': self._click_through,
            'hotkey': self._hotkey_status,
            'link': self._client.link if self._client else telemetry_mod.CONNECTING,
        }

    def quit(self):
        try:
            self.root.withdraw()
            if self.backdrop:
                self.backdrop.withdraw()
        except tk.TclError:
            return
        if self._client is not None:
            self._client.stop()
        if self._hotkey is not None:
            self._hotkey.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self):
        self.start()
        try:
            self.root.mainloop()
        finally:
            self.quit()


def run(layout, rider, *, units=None, url=telemetry_mod.DEFAULT_URL, show=True, hotkey=None):
    """Create and run a HUD. Returns the :class:`HudApp` for tests after exit."""
    app = HudApp(layout, rider, units=units, url=url, show=show)
    if hotkey:
        app.apply_hotkey(hotkey)
    app.run()
    return app
