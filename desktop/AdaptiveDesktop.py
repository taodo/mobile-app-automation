"""Portable Windows desktop interface for the Adaptive v1.0.0 CLI."""
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, ttk

import dialogs as messagebox
import runner
from inputs import Inputs
from review_dialog import ReviewPanel
from review_file import ReviewFile
from windows_job import RunCancelled, RunProcess

HERE = Path(__file__).resolve().parent
SETTINGS = HERE / "desktop-settings.json"
DEFAULT_REPO = HERE.parent
ROOT_FIELDS = {"MDA_ANDROID_HOME": "Android SDK", "MDA_AVD_HOME": "AVD folder", "MDA_JAVA_HOME": "JDK"}
PROVIDERS = tuple(runner.DEFAULT_MODELS)
PERSONAS = ("Standard", "Perfectionist", "Diligent", "Chaotic", "All")
NAVY = "#11243f"
BLUE = "#185cd7"
BG = "#f3f5f9"


def panel(parent, padding=16):
    box = ttk.Frame(parent, padding=padding, relief="solid", borderwidth=1)
    box.pack(fill="x", pady=(0, 12))
    return box


def field(parent, label, variable, values=None, width=24):
    box = ttk.Frame(parent)
    box.pack(side="left", fill="x", expand=True, padx=(0, 12))
    ttk.Label(box, text=label, style="Caption.TLabel").pack(anchor="w", pady=(0, 5))
    if values is None:
        widget = ttk.Entry(box, textvariable=variable, width=width)
    else:
        widget = ttk.Combobox(box, textvariable=variable, values=values, state="readonly", width=width)
    widget.pack(fill="x")
    return widget


def saved_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


class Desktop(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Adaptive Desktop 0.1.3")
        self.geometry(f"{min(1350, self.winfo_screenwidth() - 32)}x{min(880, self.winfo_screenheight() - 90)}")
        self.minsize(1040, 650)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.request_close)
        # Keep the dense review editor usable on scaled laptop displays.
        if self.winfo_screenheight() < 950:
            self.tk.call("tk", "scaling", min(1.34, float(self.tk.call("tk", "scaling"))))
        self.option_add("*Font", "{Segoe UI} 10")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background="white", foreground=NAVY, bordercolor="#dce3ed",
                        font=("Segoe UI", 10))
        style.configure("TButton", padding=(12, 7), foreground=BLUE, background="white")
        style.map("TButton", background=[("active", "#e8f0ff")])
        style.configure("Run.TButton", background=BLUE, foreground="white")
        style.map("Run.TButton", background=[("disabled", "#9aabc3"), ("active", "#124bb5")])
        style.configure("TEntry", padding=6)
        style.configure("TCombobox", padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", "white")])
        style.configure("Treeview", rowheight=34, fieldbackground="white")
        style.configure("Treeview.Heading", background=BG, padding=6)
        style.map("Treeview", background=[("selected", "#e6f0ff")], foreground=[("selected", BLUE)])
        style.configure("Caption.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Page.TFrame", background=BG)
        self.jobs = queue.Queue()
        self.active_run = None
        self.busy = False
        self.keys = {}
        self.report = self.evidence = None
        saved = saved_settings()
        self.root_path = tk.StringVar(value=saved.get("workspace") or str(DEFAULT_REPO))
        self.overrides = {name: tk.StringVar(value=saved.get(name, "")) for name in ROOT_FIELDS}
        self.app = tk.StringVar()
        self.suite = tk.StringVar()
        self.mode = tk.StringVar(value="suite")
        self.persona = tk.StringVar(value="Standard")
        self.case_id = tk.StringVar()
        self.show_window = tk.BooleanVar(value=True)
        self.ai_recovery = tk.BooleanVar()
        self.install_mode = tk.StringVar(value="Keep installed build")
        self.provider = tk.StringVar(value="OpenAI")
        self.models = runner.DEFAULT_MODELS.copy()
        self.goal = tk.StringVar()
        self.status = tk.StringVar(value="Ready")
        self.provider.trace_add("write", lambda *_: self.status.set(self.provider_status()))
        self.build = tk.StringVar()
        self.device = tk.StringVar()
        self.review = None
        self.last_export = None

        header = tk.Frame(self, bg=NAVY)
        header.pack(fill="x")
        tk.Label(header, text="  Adaptive Desktop   ", font=("Segoe UI", 15, "bold"),
                 bg=NAVY, fg="white").pack(side="left", padx=12)
        self.nav, self.pages = [], []
        for i, name in enumerate(("Project & Setup", "Discover & Review", "Run & Results")):
            tab = tk.Button(header, text=name, font=("Segoe UI", 11, "bold"), relief="flat",
                            bg=NAVY, fg="white", activebackground="#284972", activeforeground="white",
                            command=lambda index=i: self.show(index), padx=20, pady=15)
            tab.pack(side="left")
            self.nav.append(tab)
            self.pages.append(ttk.Frame(self, style="Page.TFrame", padding=(30, 12)))
        self.settings_button = ttk.Button(header, text="Settings", command=self.settings_dialog)
        self.settings_button.pack(side="right", padx=20)
        context = ttk.Frame(self, padding=(30, 8))
        context.pack(fill="x")
        ttk.Label(context, textvariable=self.app, style="Caption.TLabel").pack(side="left")
        ttk.Label(context, textvariable=self.build).pack(side="left", padx=18)
        ttk.Label(context, textvariable=self.device).pack(side="right")
        bottom = ttk.Frame(self, padding=(24, 7))
        bottom.pack(side="bottom", fill="x")
        self.stop_button = ttk.Button(bottom, text="Stop", command=self.stop_run, state="disabled")
        self.stop_button.pack(side="right")
        ttk.Button(bottom, text="Detailed logs", command=self.toggle_log).pack(side="right", padx=10)
        ttk.Label(bottom, textvariable=self.status, wraplength=780).pack(side="left")
        self.log = tk.Text(self, bg=NAVY, fg="white", font=("Consolas", 10), height=10,
                           padx=12, pady=8, state="disabled", wrap="word")
        for page, tab in zip(self.pages, self.nav):
            title = tk.Frame(page, bg=BG)
            title.pack(fill="x", pady=(0, 12))
            tk.Label(title, text=tab["text"], font=("Segoe UI", 18, "bold"),
                     bg=BG, fg=NAVY).pack(side="left")
        self.make_setup()
        self.make_review()
        self.make_run()
        self.reload_profiles()
        self.show(0)
        self.after(80, self.pump)

    def show(self, index):
        if self.busy:
            return
        for i, tab in enumerate(self.nav):
            tab.configure(bg="#274567" if i == index else NAVY)
            self.pages[i].pack_forget()
        self.pages[index].pack(fill="both", expand=True)
        if index == 1:
            self.load_review()
        if index == 2:
            self.refresh_cases()

    def make_setup(self):
        page = self.pages[0]
        ttk.Button(page.winfo_children()[0], text="Continue to Discovery", style="Run.TButton",
                   command=lambda: self.show(1)).pack(side="right")
        project = panel(page)
        top = ttk.Frame(project)
        top.pack(fill="x")
        ttk.Label(top, text="Active project", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Import APK", command=self.import_apk).pack(side="right")
        row = ttk.Frame(project)
        row.pack(fill="x", pady=10)
        field(row, "Workspace", self.root_path, width=48).configure(state="readonly")
        ttk.Button(row, text="Browse", command=self.pick_workspace).pack(side="left", anchor="s", padx=(0, 16))
        self.apps = field(row, "Active app", self.app, ())
        self.apps.bind("<<ComboboxSelected>>", lambda _: self.choose_app())
        ttk.Button(row, text="Refresh", command=self.reload_profiles).pack(side="right", anchor="s")
        self.package = ttk.Label(project)
        self.package.pack(anchor="w")
        self.inputs = ttk.Frame(page, style="Page.TFrame")
        self.inputs.pack(fill="both", expand=True)

    def make_review(self):
        page = self.pages[1]
        box = panel(page)
        row = ttk.Frame(box)
        row.pack(fill="x")
        field(row, "Discovery goal", self.goal, width=52)
        field(row, "AI provider", self.provider, PROVIDERS, 14)
        ttk.Button(row, text="Run Discovery", style="Run.TButton",
                   command=self.discover).pack(side="right", anchor="s")
        self.rule_bar = ttk.Frame(box)
        self.rule_bar.pack(fill="x", pady=(10, 0))
        ttk.Label(self.rule_bar, text="Discovery reinstalls the app and resets its emulator data. "
                  "Provider charges may apply.").pack(side="right")
        self.review_box = ttk.Frame(page, style="Page.TFrame")
        self.review_box.pack(fill="both", expand=True)

    def make_run(self):
        page = self.pages[2]
        box = panel(page)
        row = ttk.Frame(box)
        row.pack(fill="x")
        for value, title in (("suite", "Suite & persona"), ("case", "Single case")):
            ttk.Radiobutton(row, text=title, value=value, variable=self.mode,
                            command=self.update_selection).pack(side="left", padx=8)
        ttk.Checkbutton(row, text="AI recovery", variable=self.ai_recovery).pack(side="right")
        ttk.Combobox(row, values=PROVIDERS, state="readonly", width=13,
                     textvariable=self.provider).pack(side="right", padx=10)
        ttk.Label(row, text="AI provider").pack(side="right")
        selection = ttk.Frame(box)
        selection.pack(fill="x", pady=12)
        self.suites = field(selection, "Suite", self.suite, ())
        self.suites.bind("<<ComboboxSelected>>", lambda _: self.refresh_cases())
        self.cases = field(selection, "Exported case", self.case_id, ())
        self.cases.bind("<<ComboboxSelected>>", lambda _: self.update_selection())
        field(selection, "APK installation", self.install_mode, ("Keep installed build", "Fresh install"))
        self.strategies = ttk.Frame(box)
        self.strategies.pack(fill="x")
        self.run_button = ttk.Button(box, style="Run.TButton", command=self.run_tests)
        self.run_button.pack(side="right", pady=(12, 0))
        self.count = ttk.Label(box)
        self.count.pack(side="left", pady=(12, 0))
        self.assign = ttk.Button(box, text="Assign a case", command=lambda: self.show(1))
        results = panel(page)
        top = ttk.Frame(results)
        top.pack(fill="x")
        self.verdict = ttk.Label(top, text="Run results", style="Title.TLabel")
        self.verdict.pack(side="left")
        self.report_button = ttk.Button(top, text="Open report", command=lambda: self.open_result(self.report))
        self.report_button.pack(side="right")
        self.evidence_button = ttk.Button(top, text="Evidence", command=lambda: self.open_result(self.evidence))
        self.evidence_button.pack(side="right", padx=10)
        self.results = ttk.Treeview(results, columns=("Case ID", "Test", "Verdict", "Details"),
                                    show="headings", height=5)
        for col in self.results["columns"]:
            self.results.heading(col, text=col)
        scroll = ttk.Scrollbar(results, command=self.results.yview)
        scroll.pack(side="right", fill="y", pady=12)
        self.results.configure(yscrollcommand=scroll.set)
        self.results.pack(fill="x", pady=12)
        self.results.bind("<Double-1>", lambda _: self.open_result(self.evidence))
        self.clear_results()

    def clear_results(self):
        self.report = self.evidence = None
        self.verdict.configure(text="Run results")
        self.results.delete(*self.results.get_children())
        self.report_button.configure(state="disabled")
        self.evidence_button.configure(state="disabled")

    def toggle_log(self):
        if self.log.winfo_manager():
            self.log.pack_forget()
        else:
            self.log.pack(side="bottom", fill="x", before=next(p for p in self.pages if p.winfo_manager()))

    def import_apk(self):
        apk = filedialog.askopenfilename(parent=self, filetypes=[("Android package", "*.apk")])
        if not apk:
            return
        name = messagebox.new_profile(self, apk)
        if name:
            self.launch("onboard.ps1", {"App": name, "Apk": apk}, "import")

    def reload_profiles(self, preferred=None):
        root = Path(self.root_path.get())
        self.profiles = runner.find_profiles(root)
        self.apps.configure(values=list(self.profiles))
        selected = preferred or self.app.get()
        self.app.set(selected if selected in self.profiles else next(iter(self.profiles), ""))
        self.choose_app()

    def choose_app(self):
        self.goal.set("")
        self.clear_results()
        self.mode.set("suite")
        self.case_id.set("")
        self.persona.set("Standard")
        self.install_mode.set("Keep installed build")
        self.last_export = None
        profile = self.profiles.get(self.app.get(), {})
        self.suites.configure(values=list(profile.get("suites", {})) + ["all"])
        self.suite.set(profile.get("default_suite", "all"))
        self.package.configure(text=f"{profile.get('package', 'Import an APK to start')}    {profile.get('apk', '')}")
        self.build.set("Checking build…")
        self.device.set("Checking emulator…")
        self.load_inputs()
        self.refresh_identity()

    def load_inputs(self):
        for frame in (self.inputs, self.rule_bar):
            for child in frame.winfo_children():
                if frame is self.inputs or isinstance(child, ttk.Button):
                    child.destroy()
        self.editor = None
        if self.app.get():
            self.editor = Inputs(self.inputs, self.rule_bar, Path(self.root_path.get()), self.app.get())

    def refresh_identity(self):
        root = Path(self.root_path.get())
        app = self.app.get()
        env = {**os.environ, **{k: v.get() for k, v in self.overrides.items() if v.get()}}
        self.identity_token = object()
        token = self.identity_token

        def probe():
            build, device = runner.identity(root, app, env)
            self.jobs.put(("identity", (token, build, device)))

        threading.Thread(target=probe, daemon=True).start()

    def load_review(self, preferred=None):
        for widget in self.review_box.winfo_children():
            widget.destroy()
        self.review = None
        try:
            review = ReviewFile.load(self.project(), self.app.get())
            self.review = ReviewPanel(self.review_box, review, self.export_cases, preferred)
            self.review.pack(fill="both", expand=True)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            ttk.Label(self.review_box, text=str(exc), padding=25).pack(fill="x")

    def export_cases(self, case):
        self.last_export = (case,) if isinstance(case, str) else tuple(case)
        if self.last_export:
            self.launch("onboard.ps1", {"App": self.app.get(), "Export": True,
                                        "ExportCase": list(self.last_export)}, "export")

    def provider_status(self):
        name = self.provider.get()
        state = "Key saved for this session" if self.keys.get(name) else "Key required"
        return f"{name}  ·  {self.models[name]}  ·  {state}"

    def require_key(self, replace=False):
        if not replace and self.keys.get(self.provider.get()):
            return True
        dialog, box = messagebox._box(self, "AI provider")
        choice = tk.StringVar(value=self.provider.get())
        key, model = tk.StringVar(), tk.StringVar()
        ttk.Label(box, text="Provider").pack(anchor="w", pady=(16, 4))
        provider = ttk.Combobox(box, values=PROVIDERS, state="readonly", textvariable=choice, width=46)
        provider.pack(fill="x")
        prompt = ttk.Label(box)
        prompt.pack(anchor="w", pady=(14, 4))
        entry = ttk.Entry(box, show="*", textvariable=key, exportselection=False)
        entry.pack(fill="x")
        state = ttk.Label(box, foreground="#315b80")
        state.pack(anchor="w", pady=5)
        ttk.Label(box, text="Model ID").pack(anchor="w", pady=(10, 4))
        ttk.Entry(box, textvariable=model).pack(fill="x")
        hint = ttk.Label(box, wraplength=470)
        hint.pack(anchor="w", pady=6)
        accepted = False
        footer = ttk.Frame(box)
        footer.pack(fill="x", pady=(16, 0))

        def validate(*_):
            value = model.get().strip()
            ok = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:+@=-]*", value))
            ok = ok and not value.startswith(("sk-", "Bearer")) and value != key.get().strip()
            valid = ok and bool(key.get().strip() or self.keys.get(choice.get()))
            submit.configure(state="normal" if valid else "disabled")
            hint.configure(text="Use a model available to your account. Desktop forgets keys when it closes."
                           if ok else "Enter a model ID without the provider prefix or spaces.",
                           foreground="#506887" if ok else "#ad3026")
            return valid

        def confirm():
            nonlocal accepted
            if validate():
                name = choice.get()
                if key.get().strip():
                    self.keys[name] = key.get().strip()
                self.models[name] = model.get().strip()
                self.provider.set(name)
                accepted = True
                dialog.destroy()

        submit = ttk.Button(footer, text="Save" if replace else "Continue", command=confirm, style="Run.TButton")
        submit.pack(side="right")
        ttk.Button(footer, text="Cancel", command=dialog.destroy).pack(side="right", padx=10)

        def reset(*_):
            name = choice.get()
            saved = bool(self.keys.get(name))
            prompt.configure(text=name + (" API key replacement (optional)" if saved else " API key"))
            state.configure(text="Key saved for this session. Leave blank to keep it." if saved
                            else "No key saved for this provider.")
            key.set("")
            model.set(self.models[name])
            entry.focus_set()

        key.trace_add("write", validate)
        model.trace_add("write", validate)
        provider.bind("<<ComboboxSelected>>", reset)
        reset()
        messagebox.present(dialog, entry)
        self.wait_window(dialog)
        return accepted

    def ai_options(self):
        name = self.provider.get()
        return {"AI": True, "Provider": name.lower(), "Model": self.models[name]}

    def discover(self):
        if not self.app.get() or not self.goal.get().strip():
            return messagebox.showinfo("Discovery", "Select an app and enter a discovery goal.", parent=self)
        if not self.editor.available:
            return messagebox.showerror("Discovery", "Check rule import and workspace setup first.")
        if not self.require_key():
            return
        options = {"App": self.app.get(), "Charter": self.goal.get().strip(), **self.ai_options()}
        if self.show_window.get():
            options["ShowWindow"] = True
        warning = (f"{self.provider_status()}\n\nReinstall {self.app.get()} on the test emulator? "
                   "This erases its app data and may incur provider charges.")
        if messagebox.askokcancel("Run Discovery", warning, parent=self):
            self.launch("onboard.ps1", options, "discovery", emulator=True)

    def refresh_cases(self):
        self.catalog = {}
        self.launch("run_tests.ps1", {"App": self.app.get(), "ListCases": True}, "list")

    def update_selection(self):
        single = self.mode.get() == "case"
        self.suites.configure(state="disabled" if single else "readonly")
        self.cases.configure(state="readonly" if single else "disabled")
        for widget in self.strategies.winfo_children():
            widget.destroy()
        self.assign.pack_forget()
        if single:
            count = int(self.case_id.get() in self.catalog)
        else:
            for name in PERSONAS:
                matching = sum(1 for suites, persona in self.catalog.values()
                               if (self.suite.get() == "all" or self.suite.get() in suites)
                               and (persona == name or name == "All" and persona != "Standard"))
                active = name == self.persona.get()
                if active:
                    count = matching
                ttk.Button(self.strategies, text=f"{name}   {matching}",
                           style="Run.TButton" if active else "TButton",
                           command=lambda p=name: self.select_persona(p)).pack(side="left", expand=True,
                                                                             fill="x", padx=3)
        self.count.configure(text=f"{count} selected   ·   Replay resets app data on the test emulator.")
        self.run_button.configure(text="Run Case" if single else "Run Suite", state="normal" if count else "disabled")
        if not count:
            self.assign.pack(side="right", padx=10, pady=(12, 0))

    def select_persona(self, name):
        self.persona.set(name)
        self.update_selection()

    def run_tests(self):
        options = {"App": self.app.get()}
        if self.mode.get() == "case":
            options["Case"] = self.case_id.get()
        else:
            options.update(Suite=self.suite.get(), Persona=self.persona.get().lower())
        if self.ai_recovery.get():
            if not self.require_key():
                return
            options.update(self.ai_options())
        if self.show_window.get():
            options["ShowWindow"] = True
        if self.install_mode.get() == "Fresh install":
            if not messagebox.askokcancel("Fresh install", "Uninstall and erase this app on the test AVD?", parent=self):
                return
            options["InstallMode"] = "fresh"
            self.install_mode.set("Keep installed build")
        self.launch("run_tests.ps1", options, "replay", emulator=True)

    def project(self):
        root = Path(self.root_path.get()).resolve()
        if any(not (root / "scripts" / script).is_file() for script in runner.SCRIPTS):
            raise ValueError("Choose a workspace containing scripts/run_tests.ps1 and scripts/onboard.ps1.")
        if not (root / "mda" / "desktop_inputs.py").is_file():
            raise ValueError("Select a Task 1 workspace with Desktop input and export support.")
        return root

    def pick_workspace(self):
        path = filedialog.askdirectory(parent=self, initialdir=self.root_path.get())
        if path:
            self.root_path.set(path)
            self.reload_profiles()
            self.save_settings()

    def save_settings(self):
        data = {"workspace": self.root_path.get()}
        data.update({name: var.get() for name, var in self.overrides.items()})
        try:
            SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            self.append("Could not save settings: " + str(exc) + "\n")

    def settings_dialog(self):
        modal = tk.Toplevel(self)
        modal.title("Settings")
        modal.transient(self)
        pane = ttk.Frame(modal, padding=14)
        pane.pack(fill="both", expand=True)
        ttk.Label(pane, text="Leave blank to use runner defaults.").pack(anchor="w")
        for name, label in ROOT_FIELDS.items():
            ttk.Label(pane, text=label).pack(anchor="w", pady=(10, 2))
            ttk.Entry(pane, textvariable=self.overrides[name], width=68).pack()
        ttk.Label(pane, text=self.provider_status(), style="Caption.TLabel").pack(anchor="w", pady=(16, 6))
        ttk.Checkbutton(pane, text="Show emulator window", variable=self.show_window).pack(anchor="w")
        ttk.Button(pane, text="Manage provider and API key", command=lambda: (modal.destroy(), self.require_key(True))).pack(anchor="w")
        ttk.Button(pane, text="Save", command=lambda: (self.save_settings(), modal.destroy(), self.refresh_identity())).pack(pady=8, anchor="e")

        messagebox.present(modal)

    def append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_busy(self, busy):
        self.busy = busy
        self.stop_button.configure(state="normal" if busy else "disabled")
        if busy:
            self.locked = {}
            pending = [*self.pages, *self.nav, self.settings_button]
            while pending:
                control = pending.pop()
                pending.extend(control.winfo_children())
                if isinstance(control, ttk.Treeview):
                    control.state(["disabled"])
                if isinstance(control, (tk.Button, ttk.Button, ttk.Entry, ttk.Checkbutton, ttk.Radiobutton)):
                    self.locked[control] = str(control["state"])
                    control.configure(state="disabled")
        else:
            for tree in (self.results, getattr(self.review, "selector", None), getattr(self.editor, "table", None)):
                if tree is not None and tree.winfo_exists():
                    tree.state(["!disabled"])
            for control, state in self.locked.items():
                if control.winfo_exists():
                    control.configure(state=state)
            self.refresh_identity()

    def stop_run(self):
        if self.active_run is None:
            return
        try:
            if self.active_run.stop():
                self.stop_button.configure(state="disabled")
                self.status.set("Stopping…")
                self.append("\nStop requested. App data may have changed.\n")
        except OSError as exc:
            messagebox.showerror("Could not stop the job", str(exc), parent=self)

    def launch(self, script, options, kind, emulator=False):
        if self.busy:
            return
        try:
            root = self.project()
            if not runner.APP_ID.fullmatch(options.get("App", "")):
                raise ValueError("Select an active app first.")
            if os.name != "nt":
                raise ValueError("This runner requires Windows and a configured workspace.")
            key = self.keys[self.provider.get()] if options.get("AI") else ""
            env = runner.child_env(root, {name: var.get() for name, var in self.overrides.items()},
                                   self.provider.get().lower(), key)
        except (OSError, ValueError) as exc:
            return messagebox.showerror("Settings", str(exc), parent=self)
        env.pop("MDA_DESKTOP_RULES", None)
        if kind == "discovery":
            env["MDA_DESKTOP_RULES"] = json.dumps(sorted(self.editor.selected))
        if kind in {"replay", "discovery"}:
            self.clear_results()
        self.save_settings()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.status.set(f"Running {kind} · {options['App']}")
        run = self.active_run = RunProcess()
        self.set_busy(True)
        threading.Thread(target=self.worker, args=(root, script, options, kind, emulator, env, key, run),
                         daemon=True).start()

    def worker(self, root, script, options, kind, emulator, env, key, run):
        lines = []
        try:
            run.check_cancelled()
            if emulator:
                runner.check_avd(env)
            args = runner.command(script, options)
            # Drain stderr separately. Windows PowerShell can write serialized
            # host messages there while stdout is still streaming real results.
            with run.start(args, cwd=root, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, encoding="utf-8", errors="replace") as proc:
                diagnostics = []
                reader = threading.Thread(target=lambda: diagnostics.append(proc.stderr.read()),
                                          daemon=True)
                reader.start()
                for line in proc.stdout:
                    safe_line = line.replace(key, "[REDACTED]") if key else line
                    lines.append(safe_line)
                    self.jobs.put(("line", safe_line))
                code = proc.wait()
                reader.join()
                stderr = "".join(diagnostics)
                if key:
                    stderr = stderr.replace(key, "[REDACTED]")
                for line in runner.messages_from_clixml(stderr, "".join(lines)):
                    # Redact after decoding, too, in case a value was XML-escaped.
                    safe_line = line.replace(key, "[REDACTED]") if key else line
                    lines.append(safe_line)
                    self.jobs.put(("line", safe_line))
            run.check_cancelled()
            self.jobs.put(("done", (kind, code, "".join(lines), root, options["App"])))
        except RunCancelled:
            self.jobs.put(("cancelled", None))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            if run.cancelled.is_set():
                self.jobs.put(("cancelled", None))
            else:
                self.jobs.put(("error", str(exc).replace(key, "[REDACTED]") if key else str(exc)))
        finally:
            run.close()

    def pump(self):
        try:
            for _ in range(150):
                action, data = self.jobs.get_nowait()
                if action == "identity":
                    token, build, device = data
                    if token is self.identity_token:
                        self.build.set(build)
                        self.device.set(device)
                elif action == "line":
                    self.append(data)
                    if data.startswith("Discovery progress: ") and self.stop_button.instate(["!disabled"]):
                        self.status.set(data.removeprefix("Discovery progress: ").strip())
                elif action == "error":
                    self.append(data + "\n")
                    self.status.set("Could not start. See detailed logs.")
                    self.active_run = None
                    self.set_busy(False)
                elif action == "cancelled":
                    self.status.set("Stopped · run incomplete")
                    self.append("\nStopped. Results and evidence may be incomplete.\n")
                    self.active_run = None
                    self.set_busy(False)
                else:
                    self.active_run = None
                    self.finish(*data)
        except queue.Empty:
            pass
        self.after(80, self.pump)

    def finish(self, kind, code, output, root, app):
        self.set_busy(False)
        self.status.set(runner.result_summary(output, code, kind == "replay"))
        if kind == "list":
            if not code:
                for line in output.splitlines():
                    parts = line.split()
                    if len(parts) >= 3 and parts[2].startswith("test_"):
                        persona = parts[3].split("=")[-1] if len(parts) > 3 else "standard"
                        self.catalog[parts[0]] = (parts[1].split(","), persona.title())
            self.cases.configure(values=list(self.catalog))
            if self.case_id.get() not in self.catalog:
                self.case_id.set(next(iter(self.catalog), ""))
            self.update_selection()
        elif kind == "replay":
            self.report = runner.output_location(root, output, runner.REPORT)
            self.evidence = runner.output_location(root, output, runner.EVIDENCE, directory=True)
            self.report_button.configure(state="normal" if self.report else "disabled")
            self.evidence_button.configure(state="normal" if self.evidence else "disabled")
            verdict = self.status.get().split(":")[0]
            self.verdict.configure(text=verdict)
            if self.evidence:
                try:
                    metadata = json.loads((self.evidence / "run.json").read_text(encoding="utf-8-sig"))
                    self.verdict.configure(text=f"{verdict}   ·   Model calls: {metadata['model_calls']}")
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            if self.evidence:
                try:
                    rows = json.loads((self.evidence / "summary.json").read_text(encoding="utf-8-sig"))
                    for row in rows:
                        self.results.insert("", "end", values=[row.get(k) or "" for k in
                                            ("case", "test", "status", "message")])
                except (OSError, ValueError) as exc:
                    self.append(f"Could not read summary: {exc}\n")
        elif not code and kind == "import":
            self.reload_profiles(app)
        elif kind == "discovery":
            self.load_review()
        elif kind == "export":
            self.profiles = runner.find_profiles(root)
            self.suites.configure(values=list(self.profiles[app]["suites"]) + ["all"])
            requested = self.last_export or ()
            lines = set(output.splitlines())
            exported = [case for case in requested if
                        f"{case}: exported" in lines or f"{case}: unchanged" in lines]
            self.load_review((exported or requested or [None])[0])
            if not code and len(exported) == len(requested) == 1:
                self.mode.set("case")
                self.case_id.set(exported[0])
                self.status.set(f"{exported[0]} exported. Open Run & Results to replay.")
            elif not code and requested:
                text = f"{len(exported)} of {len(requested)} selected cases exported or already current."
                if len(exported) < len(requested):
                    remaining = [case for case in requested if case not in exported]
                    text += f" Not exported: {', '.join(remaining[:3])}. See Detailed logs."
                self.status.set(text)
            else:
                self.status.set("Export incomplete. Check detailed logs and retry.")
        if kind in {"discovery", "replay"} and "Provider error:" in output:
            self.status.set(next(line.split("Provider error:", 1)[1].strip().rstrip(")")
                                 for line in output.splitlines() if "Provider error:" in line))
        elif code and kind == "discovery":
            self.status.set(f"Discovery failed · exit {code}. See Detailed logs and check Settings.")
        if code and not self.log.winfo_manager():
            self.toggle_log()

    def open_result(self, path):
        if path:
            try:
                os.startfile(path)
            except OSError as exc:
                messagebox.showerror("Could not open file", str(exc), parent=self)

    def request_close(self):
        if self.busy:
            self.status.set("Job running · stop or wait for completion")
            return
        self.destroy()


if __name__ == "__main__":
    Desktop().mainloop()
