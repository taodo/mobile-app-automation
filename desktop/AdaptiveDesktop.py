"""Portable Windows desktop interface for the Adaptive v1.0.0 CLI."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import runner
from review_dialog import ReviewDialog
from review_file import ReviewFile
from windows_job import RunCancelled, RunProcess

HERE = Path(__file__).resolve().parent
SETTINGS = HERE / "desktop-settings.json"
RC = Path(r"D:\Project\mobile-app-automation-m6-rc")
DEFAULT_REPO = Path(r"D:\Project\mobile-app-automation")
ROOT_FIELDS = {
    "MDA_ANDROID_HOME": "Android SDK",
    "MDA_AVD_HOME": "Thư mục AVD",
    "MDA_JAVA_HOME": "JDK",
}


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
        self.geometry("1120x760")
        self.minsize(870, 700)
        self.configure(background="#edf2f7")
        self.protocol("WM_DELETE_WINDOW", self.request_close)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TButton", padding=(10, 6))
        style.configure("Run.TButton", background="#164db7", foreground="white")
        style.map("Run.TButton", background=[("active", "#103e98"), ("disabled", "#879bae")])
        style.configure("Top.TFrame", background="#142437")
        style.configure("Top.TLabel", background="#142437", foreground="white",
                        font=("Segoe UI", 16, "bold"))
        self.jobs = queue.Queue()
        self.busy = False
        self.active_run = None
        self.controls = []
        self.report = self.evidence = None
        saved = saved_settings()
        self.root_path = tk.StringVar(value=str(saved.get("workspace") or
                                                (RC if RC.is_dir() else DEFAULT_REPO)))
        self.overrides = {name: tk.StringVar(value=str(saved.get(name, ""))) for name in ROOT_FIELDS}
        if RC == Path(self.root_path.get()) and not saved:
            for name, path in {
                "MDA_AVD_HOME": r"D:\Project\mobile-app-automation\.cache\m6\avd",
                "MDA_JAVA_HOME": r"D:\Project\mobile-app-automation-m6\.tools\jdk",
            }.items():
                if Path(path).is_dir():
                    self.overrides[name].set(path)
        self.app = tk.StringVar()
        self.suite = tk.StringVar()
        self.persona = tk.StringVar(value="standard")
        self.install_mode = tk.StringVar(value="Giữ bản cài · default")
        self.case_id = tk.StringVar(value="Tất cả case trong suite")
        self.show_window = tk.BooleanVar(value=True)
        self.ai_recovery = tk.BooleanVar(value=False)
        self.provider = tk.StringVar(value="openai")
        self.model = tk.StringVar(value="gpt-6-luna")
        self.api_key = tk.StringVar()
        self.status = tk.StringVar(value="Sẵn sàng")
        self.profiles = {}

        top = ttk.Frame(self, style="Top.TFrame", padding=(18, 13))
        top.pack(fill="x")
        ttk.Label(top, text="Adaptive Desktop", style="Top.TLabel").pack(side="left")
        ttk.Label(top, text="Android automation", background="#142437",
                  foreground="#c1d6ef").pack(side="right")
        workspace = ttk.Frame(self, padding=(16, 11))
        workspace.pack(fill="x")
        ttk.Label(workspace, text="Workspace").pack(side="left", padx=(0, 8))
        field = ttk.Entry(workspace, textvariable=self.root_path, state="readonly")
        field.pack(side="left", fill="x", expand=True)
        self.button(workspace, "Chọn thư mục…", self.pick_workspace).pack(side="left", padx=6)
        self.button(workspace, "Thiết lập", self.settings_dialog).pack(side="left")

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.tabs = ttk.Notebook(body)
        body.add(self.tabs, weight=3)
        right = ttk.Frame(body, padding=(12, 8))
        body.add(right, weight=2)
        self.make_run_tab()
        self.make_onboard_tab()
        self.make_ai_tab()
        ttk.Label(right, textvariable=self.status, wraplength=420,
                  font=("Segoe UI", 11, "bold")).pack(fill="x", pady=(0, 9))
        self.log = tk.Text(right, wrap="word", height=18, background="#142437",
                           foreground="#e6eef8", font=("Consolas", 10), padx=10, pady=8)
        scroll = ttk.Scrollbar(right, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set, state="disabled")
        actions = ttk.Frame(right)
        actions.pack(side="bottom", fill="x", pady=(10, 0))
        self.report_button = self.button(actions, "Mở report", lambda: self.open_result(self.report))
        self.report_button.pack(side="left")
        self.evidence_button = self.button(actions, "Mở evidence", lambda: self.open_result(self.evidence))
        self.evidence_button.pack(side="left", padx=6)
        self.stop_button = ttk.Button(actions, text="Dừng", command=self.stop_run, state="disabled")
        self.stop_button.pack(side="right")
        scroll.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        self.reload_profiles()
        self.set_busy(False)
        self.after(80, self.pump)

    def button(self, box, title, handler, style="TButton"):
        widget = ttk.Button(box, text=title, command=handler, style=style)
        self.controls.append((widget, "normal"))
        return widget

    def combo(self, box, variable, values, callback=None):
        widget = ttk.Combobox(box, textvariable=variable, values=values, state="readonly")
        self.controls.append((widget, "readonly"))
        if callback:
            widget.bind("<<ComboboxSelected>>", lambda _: callback())
        return widget

    @staticmethod
    def field(box, title, widget):
        ttk.Label(box, text=title).pack(anchor="w", pady=(8, 2))
        widget.pack(fill="x")

    def tab(self, name):
        pane = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(pane, text=name)
        return pane

    def make_run_tab(self):
        tab = self.tab("Run & Results")
        self.apps = self.combo(tab, self.app, (), self.choose_app)
        self.suites = self.combo(tab, self.suite, (), self.reset_cases)
        self.cases = self.combo(tab, self.case_id, ())
        self.field(tab, "Ứng dụng", self.apps)
        self.field(tab, "Suite", self.suites)
        self.field(tab, "Persona", self.combo(tab, self.persona,
                   ("standard", "perfectionist", "diligent", "chaotic", "all"), self.reset_cases))
        self.field(tab, "Case", self.cases)
        self.button(tab, "Nạp danh sách case", self.list_cases).pack(anchor="w", pady=6)
        for label, var in (("Hiện cửa sổ emulator", self.show_window),
                           ("Bật AI recovery", self.ai_recovery)):
            check = ttk.Checkbutton(tab, text=label, variable=var)
            check.pack(anchor="w", pady=3)
            self.controls.append((check, "normal"))
        self.field(tab, "Cách cài APK", self.combo(tab, self.install_mode,
                   ("Giữ bản cài · default", "Cài mới · fresh")))
        ttk.Label(tab, text="Chạy trên AVD thử. Runner đặt lại dữ liệu của app đang test.",
                  wraplength=440).pack(anchor="w", pady=(10, 4))
        self.button(tab, "Chạy test", self.run_tests, "Run.TButton").pack(anchor="w", pady=10)

    def file_input(self, pane, title, var, kinds):
        ttk.Label(pane, text=title).pack(anchor="w", pady=(7, 2))
        row = ttk.Frame(pane)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=var, state="readonly").pack(side="left", fill="x", expand=True)
        self.button(row, "Chọn…", lambda: self.choose_file(var, kinds)).pack(side="left", padx=(6, 0))
        self.button(row, "Xóa lựa chọn", lambda: var.set("")).pack(side="left", padx=(6, 0))

    def make_onboard_tab(self):
        tab = self.tab("Import APK & Discovery")
        self.new_app, self.apk, self.rules, self.data, self.section_rules = (tk.StringVar() for _ in range(5))
        self.profile_id_entry = ttk.Entry(tab, textvariable=self.new_app)
        self.controls.append((self.profile_id_entry, "normal"))
        self.field(tab, "ID profile mới · chữ thường, ví dụ game2048", self.profile_id_entry)
        self.file_input(tab, "APK", self.apk, [("APK Android", "*.apk")])
        self.file_input(tab, "Business rules · tùy chọn", self.rules, [("Rules", "*.txt")])
        self.file_input(tab, "Dữ liệu demo · tùy chọn", self.data, [("Dữ liệu", "*.txt")])
        self.button(tab, "Tạo và chọn profile", self.import_apk).pack(anchor="w", pady=(9, 6))
        ttk.Separator(tab).pack(fill="x")
        self.discovery_apps = self.combo(tab, self.app, (), self.choose_app)
        self.field(tab, "Profile dùng để discovery", self.discovery_apps)
        self.target_label = ttk.Label(tab, wraplength=410)
        self.target_label.pack(anchor="w", pady=(10, 0))
        self.charter = tk.Text(tab, height=3, wrap="word")
        self.field(tab, "Mục tiêu khám phá", self.charter)
        self.file_input(tab, "Business rules cho section · tùy chọn", self.section_rules, [("Rules", "*.txt")])
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=9)
        self.discover_button = self.button(row, "Chạy AI discovery", self.discover, "Run.TButton")
        self.discover_button.pack(side="left")
        self.apk.trace_add("write", lambda *_: self.update_discovery_target())
        self.button(row, "Duyệt case", self.open_review).pack(side="left", padx=5)
        self.button(row, "Export case", self.export_cases).pack(side="left")

    def make_ai_tab(self):
        tab = self.tab("AI")
        provider = self.combo(tab, self.provider, ("openai", "anthropic"), self.provider_changed)
        self.field(tab, "Provider", provider)
        self.field(tab, "Model · bỏ trống để dùng model đã cấu hình", ttk.Entry(tab, textvariable=self.model))
        self.field(tab, "API key cho phiên desktop này", ttk.Entry(tab, textvariable=self.api_key, show="*"))
        ttk.Label(tab, text="Chỉ nhập khi cần discovery hoặc bật AI recovery. Key được truyền qua môi trường của tiến trình con. Có thể để trống nếu Hermes đã được cấu hình.",
                  wraplength=455).pack(anchor="w", pady=12)

    def provider_changed(self):
        self.api_key.set("")
        self.model.set("gpt-6-luna" if self.provider.get() == "openai" else "")

    def choose_file(self, var, kinds):
        selection = filedialog.askopenfilename(parent=self, initialdir=self.root_path.get(), filetypes=kinds)
        if selection:
            var.set(selection)

    def project(self):
        root = Path(self.root_path.get()).resolve()
        if any(not (root / "scripts" / script).is_file() for script in runner.SCRIPTS):
            raise ValueError("Chọn thư mục có scripts/run_tests.ps1 và scripts/onboard.ps1.")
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
            self.append("Không lưu được thiết lập: " + str(exc) + "\n")

    def settings_dialog(self):
        modal = tk.Toplevel(self)
        modal.title("Thiết lập công cụ Android")
        modal.transient(self)
        modal.grab_set()
        pane = ttk.Frame(modal, padding=14)
        pane.pack(fill="both", expand=True)
        ttk.Label(pane, text="Bỏ trống để dùng đường dẫn mặc định của runner.").pack(anchor="w")
        for name, label in ROOT_FIELDS.items():
            self.field(pane, label, ttk.Entry(pane, textvariable=self.overrides[name], width=68))
        ttk.Button(pane, text="Lưu", command=lambda: (self.save_settings(), modal.destroy())).pack(pady=8, anchor="e")

    def reload_profiles(self):
        try:
            self.profiles = runner.find_profiles(self.project())
        except (ValueError, OSError):
            self.profiles = {}
        self.apps.configure(values=list(self.profiles))
        self.discovery_apps.configure(values=list(self.profiles))
        if self.app.get() not in self.profiles:
            self.app.set(next(iter(self.profiles), ""))
        self.choose_app()

    def choose_app(self):
        self.install_mode.set("Giữ bản cài · default")
        profile = self.profiles.get(self.app.get(), {})
        values = list(profile.get("suites", {}))
        if values and "all" not in values:
            values.append("all")
        self.suites.configure(values=values)
        self.suite.set(profile.get("default_suite") or (values[0] if values else ""))
        self.update_discovery_target()
        self.reset_cases()

    def update_discovery_target(self):
        package = self.profiles.get(self.app.get(), {}).get("package")
        if self.apk.get():
            self.target_label.configure(text="APK đang chờ import. Tạo profile hoặc xóa lựa chọn APK.")
        else:
            self.target_label.configure(text=package or "Chưa chọn profile hợp lệ.")
        blocked = self.busy or self.apk.get() or not package
        self.discover_button.configure(state="disabled" if blocked else "normal")

    def reset_cases(self):
        self.case_id.set("Tất cả case trong suite")
        self.cases.configure(values=("Tất cả case trong suite",))

    def run_options(self):
        options = {"App": self.app.get(), "Persona": self.persona.get()}
        if self.suite.get():
            options["Suite"] = self.suite.get()
        return options

    def ai_options(self):
        options = {"AI": True, "Provider": self.provider.get()}
        if self.model.get().strip():
            options["Model"] = self.model.get().strip()
        return options

    def list_cases(self):
        self.launch("run_tests.ps1", {**self.run_options(), "ListCases": True}, "list")

    def run_tests(self):
        options = self.run_options()
        if self.install_mode.get() == "Cài mới · fresh":
            app = self.app.get()
            if not app:
                return
            if not messagebox.askokcancel(
                "Cài mới trên AVD thử",
                f"Gỡ {app} khỏi emulator-5580 và xóa dữ liệu của app trên AVD thử, "
                "sau đó cài APK trong profile?",
                parent=self,
            ):
                return
            options["InstallMode"] = "fresh"
            self.install_mode.set("Giữ bản cài · default")
        if not self.case_id.get().startswith("Tất cả"):
            options["Case"] = self.case_id.get()
            options.pop("Persona")
        if self.show_window.get():
            options["ShowWindow"] = True
        if self.ai_recovery.get():
            options.update(self.ai_options())
        self.launch("run_tests.ps1", options, "replay", emulator=True)

    def import_apk(self):
        app = self.new_app.get().strip().lower()
        if not runner.APP_ID.fullmatch(app) or not self.apk.get():
            return messagebox.showinfo("Nhập APK", "Chọn APK và nhập ID chữ thường, ví dụ game2048.", parent=self)
        if app in self.profiles:
            return messagebox.showinfo("Nhập APK", "ID này đã có. Dùng ID khác cho APK mới hoặc chọn profile sẵn có ở bên dưới.", parent=self)
        self.new_app.set(app)
        options = {"App": app, "Apk": self.apk.get()}
        if self.rules.get():
            options["Rules"] = [self.rules.get()]
        if self.data.get():
            options["Data"] = self.data.get()
        self.launch("onboard.ps1", options, "import")

    def discover(self):
        if self.apk.get():
            return messagebox.showinfo("APK đang chờ", "Hãy tạo và chọn profile mới hoặc xóa lựa chọn APK.", parent=self)
        app = self.app.get()
        package = self.profiles.get(app, {}).get("package")
        if not package:
            return messagebox.showinfo("Khám phá", "Chọn một profile hợp lệ.", parent=self)
        charter = self.charter.get("1.0", "end-1c").strip()
        if not charter:
            return messagebox.showinfo("Khám phá", "Nhập mục tiêu cho section muốn khám phá.", parent=self)
        options = {"App": app, "Charter": charter, **self.ai_options()}
        if self.section_rules.get():
            options["Rules"] = [self.section_rules.get()]
        if self.show_window.get():
            options["ShowWindow"] = True
        if messagebox.askokcancel(
            "Chạy AI discovery",
            f"Profile: {app}\nPackage: {package}\n\n"
            "Lượt discovery cài lại ứng dụng này trên AVD thử. Hermes có thể phát sinh phí API.",
            parent=self,
        ):
            self.launch("onboard.ps1", options, "discovery", emulator=True)

    def open_review(self):
        app = self.app.get()
        if not runner.APP_ID.fullmatch(app):
            return
        try:
            review = ReviewFile.load(self.project(), app)
            ReviewDialog(self, review, self.export_cases)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            messagebox.showerror("Duyệt case", str(exc), parent=self)

    def export_cases(self):
        self.launch("onboard.ps1", {"App": self.app.get(), "Export": True}, "export")

    def append(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_busy(self, busy):
        self.busy = busy
        for widget, enabled in self.controls:
            widget.configure(state="disabled" if busy else enabled)
        self.report_button.configure(state="normal" if self.report and not busy else "disabled")
        self.evidence_button.configure(state="normal" if self.evidence and not busy else "disabled")
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.update_discovery_target()

    def stop_run(self):
        if self.active_run is None:
            return
        try:
            if self.active_run.stop():
                self.stop_button.configure(state="disabled")
                self.status.set("Đang dừng lượt chạy…")
                self.append("\nĐã yêu cầu dừng. Dữ liệu thử có thể đã thay đổi trước khi dừng.\n")
        except OSError as exc:
            messagebox.showerror("Không dừng được lượt chạy", str(exc), parent=self)

    def launch(self, script, options, kind, emulator=False):
        if self.busy:
            return
        try:
            root = self.project()
            if not runner.APP_ID.fullmatch(options.get("App", "")):
                raise ValueError("Chọn profile ứng dụng trước.")
            if os.name != "nt":
                raise ValueError("Runner này cần Windows và môi trường Adaptive đã cài.")
            key = self.api_key.get().strip() if options.get("AI") else ""
            env = runner.child_env(root, {name: var.get() for name, var in self.overrides.items()},
                                   self.provider.get(), key)
        except (OSError, ValueError) as exc:
            return messagebox.showerror("Thiết lập", str(exc), parent=self)
        if kind in {"replay", "discovery"}:
            self.report = self.evidence = None
        self.save_settings()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.status.set("Đang chạy · " + options["App"])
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
                if action == "line":
                    self.append(data)
                elif action == "error":
                    self.append(data + "\n")
                    self.status.set("Không chạy được")
                    self.active_run = None
                    self.set_busy(False)
                elif action == "cancelled":
                    self.status.set("Đã dừng · lượt chạy chưa hoàn tất")
                    self.append("\nLượt chạy đã dừng. Kết quả và evidence có thể chưa đầy đủ.\n")
                    self.active_run = None
                    self.set_busy(False)
                else:
                    self.active_run = None
                    self.finish(*data)
        except queue.Empty:
            pass
        self.after(80, self.pump)

    def finish(self, kind, code, output, root, app):
        self.status.set(runner.result_summary(output, code, kind == "replay"))
        if kind == "replay":
            self.report = runner.output_location(root, output, runner.REPORT)
            self.evidence = runner.output_location(root, output, runner.EVIDENCE, directory=True)
            if code == 2 and "INSTALL_FAILED_VERSION_DOWNGRADE" in output:
                self.status.set("APK cũ hơn bản đang cài · exit 2")
                self.append("\nNếu đây là dữ liệu thử có thể xóa, chọn Cài mới · fresh rồi chạy lại.\n")
        if kind == "list" and code == 0:
            cases = runner.case_list(output)
            self.cases.configure(values=("Tất cả case trong suite", *cases))
            self.status.set(f"Đã nạp {len(cases)} case")
        if kind in {"import", "export"} and code == 0:
            self.reload_profiles()
            if app not in self.profiles:
                self.status.set(f"Không tìm thấy profile {app}. Kiểm tra log.")
            else:
                self.app.set(app)
                self.choose_app()
                if kind == "import":
                    for field in (self.new_app, self.apk, self.rules, self.data):
                        field.set("")
                    package = self.profiles[app].get("package", "")
                    self.status.set(f"Đã tạo và chọn {app} · {package}")
        self.set_busy(False)

    def open_result(self, path):
        if path:
            try:
                os.startfile(path)
            except OSError as exc:
                messagebox.showerror("Không mở được file", str(exc), parent=self)

    def request_close(self):
        if self.busy:
            self.status.set("Đang chạy · bấm Dừng hoặc chờ lượt chạy hoàn tất")
            return
        self.destroy()


if __name__ == "__main__":
    Desktop().mainloop()
