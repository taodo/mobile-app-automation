"""Shared, owner-relative Tk dialogs for Desktop."""
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk

import runner


def present(dialog, focus=None):
    owner = dialog.master.winfo_toplevel()
    dialog.transient(owner)
    dialog.update_idletasks()
    width, height = dialog.winfo_width(), dialog.winfo_height()
    x = owner.winfo_rootx() + (owner.winfo_width() - width) // 2
    y = owner.winfo_rooty() + (owner.winfo_height() - height) // 2
    dialog.geometry(f"+{max(0, x)}+{max(0, y)}")
    dialog.bind("<Escape>", lambda _: dialog.destroy())
    dialog.grab_set()
    (focus or dialog).focus_set()


def _box(owner, title):
    window = tk.Toplevel(owner)
    window.title(title)
    window.resizable(False, False)
    body = ttk.Frame(window, padding=24)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=title, style="Title.TLabel").pack(anchor="w")
    return window, body


def _notice(title, message, parent=None, confirm=False):
    win, body = _box(parent or tk._default_root, title)
    ttk.Label(body, text=message, wraplength=490).pack(anchor="w", pady=(12, 20))
    buttons = ttk.Frame(body, width=400)
    buttons.pack(fill="x")
    accepted = False

    def accept():
        nonlocal accepted
        accepted = True
        win.destroy()

    ok = ttk.Button(buttons, text="Continue" if confirm else "OK", command=accept, style="Run.TButton")
    ok.pack(side="right")
    focus = ok
    if confirm:
        focus = ttk.Button(buttons, text="Cancel", command=win.destroy)
        focus.pack(side="right", padx=10)
    present(win, focus)
    win.wait_window()
    return accepted


def askokcancel(title, message, parent=None):
    return _notice(title, message, parent, True)


askyesno = askokcancel
showerror = showinfo = _notice


def profile_error(name, existing):
    if not runner.APP_ID.fullmatch(name):
        return "Cannot create profile. Start the app ID with a lowercase letter. Use only a–z, 0–9, - or _."
    if name in existing:
        return "This app ID is already in use. Choose a different ID."
    if re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", name):
        return "Windows reserves this name. Choose a different app ID."
    return ""


def new_profile(owner, apk):
    win, box = _box(owner, "Import APK")
    ttk.Label(box, text=Path(apk).name, wraplength=470).pack(anchor="w", pady=(6, 20))
    ttk.Label(box, text="New app ID", style="Caption.TLabel").pack(anchor="w")
    name = tk.StringVar()
    field = ttk.Entry(box, textvariable=name, width=48)
    field.pack(fill="x", pady=6)
    hint = ttk.Label(box, wraplength=470)
    hint.pack(anchor="w")
    footer = ttk.Frame(box)
    footer.pack(fill="x", pady=(20, 0))
    result = None
    existing = {p.name.lower() for p in (Path(owner.root_path.get()) / "apps").glob("*") if p.is_dir()}

    def validate(*_):
        error = profile_error(name.get(), existing)
        hint.configure(text=error if name.get() and error else
                       "Start with a lowercase letter. Then use a–z, 0–9, - or _.",
                       foreground="#ad3026" if name.get() and error else "#506887")
        submit.configure(state="disabled" if error else "normal")
        return not error

    def accept(*_):
        nonlocal result
        if validate():
            result = name.get()
            win.destroy()

    submit = ttk.Button(footer, text="Create profile", style="Run.TButton", command=accept)
    submit.pack(side="right")
    ttk.Button(footer, text="Cancel", command=win.destroy).pack(side="right", padx=10)
    name.trace_add("write", validate)
    validate()
    field.bind("<Return>", accept)
    present(win, field)
    win.wait_window()
    return result
