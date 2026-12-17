"""App-scoped rule selection and demo data editor."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, ttk

import dialogs as messagebox


class Inputs:
    def __init__(self, parent, bar, root, app):
        self.root, self.app = root, app
        self.data_path = root / "apps" / app / "data.txt"
        self.rows = []
        self.selected = set()
        self.values = {}
        self.snapshot = None
        self.available = False
        self.rules = ttk.Frame(parent, padding=16)
        self.rules.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self.data = ttk.Frame(parent, padding=16)
        self.data.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.heading(self.rules, "Business Rules", "Import", self.import_files)
        ttk.Label(self.rules, text="Optional · TXT, Markdown, searchable PDF or DOCX").pack(anchor="w", pady=8)
        ttk.Label(self.rules, text="Review extracted text before selecting it for discovery.").pack(anchor="w")
        self.list_box = ttk.Frame(self.rules)
        self.list_box.pack(fill="both", expand=True)
        self.choose = ttk.Button(bar, command=self.choose_rules)
        self.choose.pack(side="left")
        self.heading(self.data, "Test Data", "Import .txt", self.import_data)
        ttk.Label(self.data, text="Optional · Leave empty when no reusable input is needed.").pack(anchor="w", pady=8)
        ttk.Label(self.data, text="Use {test_user} in a step to insert the saved value for test_user.").pack(anchor="w")
        self.table = ttk.Treeview(self.data, columns=("Name", "Value"), show="headings", height=4)
        for col in ("Name", "Value"):
            self.table.heading(col, text=col)

        self.table.bind("<<TreeviewSelect>>", self.edit_row)
        fields = ttk.Frame(self.data)

        self.name = ttk.Entry(fields)
        self.value = ttk.Entry(fields, show="*")
        for entry in (self.name, self.value):
            entry.pack(side="left", fill="x", expand=True, padx=4)
        actions = ttk.Frame(self.data)

        ttk.Button(actions, text="Save row", style="Run.TButton", command=self.save_row).pack(side="right")
        ttk.Button(actions, text="Remove selected", command=self.remove_row).pack(side="left")
        ttk.Label(self.data, text="Saved as name=value for this app only. Use demo values.").pack(side="bottom", anchor="w")
        actions.pack(side="bottom", fill="x", pady=5)
        fields.pack(side="bottom", fill="x")
        self.table.pack(fill="both", expand=True, pady=5)
        try:
            self.rows = self.request()
            self.selected = {row["key"] for row in self.rows}
            self.snapshot = self.read_bytes()
            if self.snapshot:
                self.values = self.request(data=str(self.data_path))
            self.available = True
        except (ValueError, OSError) as exc:
            ttk.Label(self.rules, text=str(exc), wraplength=420, foreground="#993333").pack()
        self.refresh()

    @staticmethod
    def heading(parent, title, label, callback):
        row = ttk.Frame(parent)
        row.pack(fill="x")
        ttk.Label(row, text=title, style="Title.TLabel").pack(side="left")
        ttk.Button(row, text=label, command=callback).pack(side="right")

    def request(self, **options):
        try:
            result = subprocess.run(
                [str(self.root / ".venv/Scripts/python.exe"), "-m", "mda.desktop_inputs"],
                cwd=self.root, input=json.dumps({"app": self.app, **options}), capture_output=True,
                encoding="utf-8", errors="replace", timeout=25, creationflags=subprocess.CREATE_NO_WINDOW,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired:
            raise ValueError("Import timed out. Try a smaller document.") from None
        if result.returncode:
            raise ValueError(result.stderr.strip().splitlines()[-1] if result.stderr.strip()
                             else "Check workspace setup.")
        return json.loads(result.stdout)

    def import_files(self):
        if not self.available:
            return messagebox.showerror("Rule import", "Fix input errors and refresh before importing.")
        for name in filedialog.askopenfilenames(filetypes=[("Business rules", "*.txt *.md *.pdf *.docx")]):
            try:
                previous = {r["key"] for r in self.rows}
                self.rows = self.request(**{"import": name})
                self.selected.intersection_update(r["key"] for r in self.rows)
                self.selected.update(r["key"] for r in self.rows if r["key"] not in previous)
                self.refresh()
            except (ValueError, OSError) as exc:
                messagebox.showerror("Rule import", str(exc), parent=self.rules)

    def refresh(self):
        self.choose.configure(text=f"Business rules · {len(self.selected)} of {len(self.rows)} selected")
        for widget in self.list_box.winfo_children():
            widget.destroy()
        self.rule_list(self.list_box, self.selected)
        self.table.delete(*self.table.get_children())
        for name in self.values:
            self.table.insert("", "end", iid=name, values=(name, "••••••"))

    def choose_rules(self):
        dialog = tk.Toplevel(self.rules)
        dialog.title("Select rules for discovery")
        dialog.geometry("680x470")
        dialog.transient(self.rules.winfo_toplevel())
        box = ttk.Frame(dialog, padding=18)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="Only selected rules apply to this discovery.", style="Title.TLabel").pack(anchor="w")
        buttons = ttk.Frame(box)
        buttons.pack(side="bottom", fill="x")
        pending = self.selected.copy()

        def apply():
            self.selected = pending
            self.refresh()
            dialog.destroy()

        ttk.Button(buttons, text="Apply selection", command=apply, style="Run.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=10)
        self.rule_list(box, pending)
        messagebox.present(dialog)

    def rule_list(self, box, selected):
        if not self.rows:
            ttk.Label(box, text="Import rules in Project & Setup or discover without rules.").pack(pady=20)
            return
        top = ttk.Frame(box)
        top.pack(fill="x", pady=8)
        count = ttk.Label(top)
        count.pack(side="right")
        all_var = tk.BooleanVar(master=box)
        checks = {}

        def update():
            n = len(selected)
            all_var.set(n == len(checks))
            toggle.state(["alternate" if 0 < n < len(checks) else "!alternate"])
            count.configure(text=f"{n} of {len(checks)} selected")
            if selected is self.selected:
                self.choose.configure(text="Business rules · " + count["text"])

        def select_all():
            for key, variable in checks.items():
                variable.set(all_var.get())
            selected.clear()
            if all_var.get():
                selected.update(checks)
            update()

        def change(key):
            if checks[key].get():
                selected.add(key)
            else:
                selected.discard(key)
            update()

        toggle = ttk.Checkbutton(top, text="Select All", variable=all_var, command=select_all)
        toggle.pack(side="left")
        canvas = tk.Canvas(box, height=150, width=390, highlightthickness=0, bg="white")
        scroll = ttk.Scrollbar(box, command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(fill="both", expand=True)
        content = ttk.Frame(canvas)
        canvas.create_window(0, 0, anchor="nw", window=content)
        content.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        for row in self.rows:
            key = row["key"]
            checks[key] = tk.BooleanVar(master=box, value=key in selected)
            label = row["id"] + (" · build " + row["build"] if row["build"] else "")
            ttk.Checkbutton(content, text=label, variable=checks[key],
                            command=lambda k=key: change(k)).pack(anchor="w")
            ttk.Label(content, text=row["reference"], foreground="#506887", wraplength=390).pack(anchor="w", padx=22)
            ttk.Label(content, text=row["text"], wraplength=390).pack(anchor="w", padx=22, pady=(2, 12))
        update()

    def read_bytes(self):
        return self.data_path.read_bytes() if self.data_path.is_file() else None

    def edit_row(self, _event):
        if self.table.selection():
            key = self.table.selection()[0]
            for entry, value in ((self.name, key), (self.value, self.values[key])):
                entry.delete(0, "end")
                entry.insert(0, value)

    def save_row(self):
        name = self.name.get().strip()
        value = self.value.get()
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or len(value.splitlines()) > 1 or not value:
            return messagebox.showerror("Test Data", "Use a valid name and a nonempty single-line value.")
        self.save({**self.values, name: value})

    def remove_row(self):
        if self.table.selection() and messagebox.askyesno("Test Data", "Remove the selected inputs for this app?"):
            self.save({k: v for k, v in self.values.items() if k not in self.table.selection()})

    def import_data(self):
        path = filedialog.askopenfilename(filetypes=[("Name=value", "*.txt")])
        if path:
            try:
                rows = self.request(data=path)
                if set(rows).intersection(self.values) and not messagebox.askyesno(
                        "Test Data", "Replace matching names with the imported values?"):
                    return
                self.save({**self.values, **rows})
            except (OSError, ValueError) as exc:
                messagebox.showerror("Test Data", str(exc))

    def save(self, rows):
        try:
            if not self.available:
                raise ValueError("Fix input errors and refresh before saving.")
            if self.snapshot != self.read_bytes():
                raise ValueError("Test data changed outside Desktop. Refresh before editing.")
            # Keep QA comments, blank lines and formatting on untouched rows.
            original = (self.snapshot or b"").decode("utf-8-sig")
            newline = "\r\n" if "\r\n" in original else "\n"
            kept = []
            for line in original.splitlines():
                name = line.partition("=")[0].strip()
                if not line.strip() or line.lstrip().startswith("#") or (
                        name in rows and rows[name] == self.values.get(name)):
                    kept.append(line)
            kept.extend(f"{k}={v}" for k, v in rows.items() if self.values.get(k) != v)
            content = "".join(line + newline for line in kept).encode()
            with tempfile.TemporaryDirectory(dir=self.data_path.parent) as folder:
                staged = Path(folder) / "data.txt"
                staged.write_bytes(content)
                if self.request(data=str(staged)) != rows:
                    raise ValueError("Invalid name=value input.")
                staged.replace(self.data_path)
            self.snapshot, self.values = content, rows
            self.name.delete(0, "end")
            self.value.delete(0, "end")
            self.refresh()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Test Data", str(exc))
