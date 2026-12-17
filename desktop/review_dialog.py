"""In-app review for case drafts. The workspace remains the source of truth."""
import re
import xml.etree.ElementTree as ET
import subprocess
import tkinter as tk
from tkinter import ttk

import dialogs as messagebox
from review_file import PERSONAS


KINDS = {"Visible": "visible", "Absent": "absent", "Text equals": "text"}
KIND_LABELS = {value: label for label, value in KINDS.items()}
STATUS = {"pending": "Pending", "approved": "Approved", "rejected": "Rejected"}


def evidence_ids(root, source):
    """Offer app resource IDs from the final action only, never typed values."""
    if not source or not source["steps"]:
        return []
    folder = root / "evidence" / "runs" / source["run"]
    try:
        path, = folder.glob(f"{source['steps'][-1]:03d}-*.xml")
        if path.stat().st_size > 8_000_000:
            return []
        ids = {}
        for node in ET.parse(path).iter():
            resource = node.get("resource-id", "")
            if resource.startswith("android:") or node.get("displayed") == "false":
                continue
            name = resource.split(":id/")[-1]
            if re.fullmatch(r"[A-Za-z0-9_.-]+", name):
                ids[name] = not bool(node.get("text") or node.get("clickable") == "true")
        return sorted(ids, key=ids.get)
    except (ValueError, OSError, ET.ParseError):
        return []


BY = {"Resource ID": "id=", "On-screen text": "text=", "Accessibility ID": "aid=", "XPath": "xpath="}


class CheckRow:
    def __init__(self, owner, pane, item=None):
        self.owner = owner
        self.original = item
        self.frame = ttk.Frame(pane, padding=(2, 5))
        self.frame.pack(fill="x")
        self.frame.columnconfigure(0, weight=1)
        self.kind = tk.StringVar(master=pane)
        self.locator_type = tk.StringVar(master=pane)
        self.locator = tk.StringVar(master=pane)
        self.expected = tk.StringVar(master=pane)
        check = item["check"] if item else "expect visible id="
        match = re.fullmatch(r"expect (visible|absent|text)\s+(id=|aid=|text=|xpath=)(.*)", check)
        if not match:
            raise ValueError("Invalid expected result.")
        kind, locator_type, target = match.groups()
        locator, expected = target.rsplit(" = ", 1) if kind == "text" else (target, "")
        self.kind.set(KIND_LABELS[kind])
        self.locator_type.set(locator_type)
        self.locator.set(locator)
        self.expected.set(expected)
        action = ttk.Combobox(self.frame, textvariable=self.kind, values=tuple(KINDS), state="readonly", width=11)
        action.grid(row=0, column=0, sticky="w")
        action.bind("<<ComboboxSelected>>", self.update_expected)
        self.by = tk.StringVar(master=pane, value=next(k for k, v in BY.items() if v == locator_type))
        select = ttk.Combobox(self.frame, textvariable=self.by, values=tuple(BY), state="readonly", width=15)
        select.grid(row=0, column=1, padx=4)
        select.bind("<<ComboboxSelected>>", self.change_type)
        self.entry = ttk.Combobox(self.frame, textvariable=self.locator, width=12)
        self.entry.grid(row=1, column=0, columnspan=3, sticky="ew", pady=4)
        self.preview = ttk.Label(self.frame, wraplength=330, foreground="#315b80")
        self.preview.grid(row=3, column=0, columnspan=3, sticky="w")
        for variable in (self.locator, self.expected, self.kind):
            variable.trace_add("write", self.describe)
        ttk.Button(self.frame, text="Remove", command=lambda: owner.remove_check(self)).grid(row=0, column=2, padx=(4, 0))
        self.value_row = ttk.Frame(self.frame)
        ttk.Label(self.value_row, text="Expected text").pack(side="left", padx=(0, 5))
        ttk.Entry(self.value_row, textvariable=self.expected).pack(side="left", fill="x", expand=True)
        if item and item.get("rule"):
            ttk.Label(self.frame, text=item["ref"].removeprefix("PENDING "), wraplength=340).grid(
                row=4, column=0, columnspan=3, sticky="w")
        self.update_expected()

    def update_expected(self, _event=None):
        if KINDS[self.kind.get()] == "text":
            self.value_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        else:
            self.value_row.grid_remove()

        self.describe()

    def change_type(self, _event=None):
        self.locator_type.set(BY[self.by.get()])
        self.locator.set("")
        self.entry.focus_set()

    def describe(self, *_):
        ids = self.owner.ids if self.by.get() == "Resource ID" else []
        self.entry.configure(values=ids)
        value = self.locator.get().strip()
        if not value:
            summary = ("Choose an ID from the last screen or type one." if ids else
                       f"Enter the {self.by.get().lower()} from the app.")
        elif self.kind.get() == "Text equals":
            summary = f'“{value}” must show “{self.expected.get()}”.' if self.expected.get() else "Enter the exact expected text."
        else:
            summary = f'“{value}” must be {self.kind.get().lower()} after the last step.'
        self.preview.configure(text=summary)
        self.owner.update_ready()

    def value(self):
        kind = KINDS[self.kind.get()]
        target = self.locator.get().strip()
        if not target:
            raise ValueError("Enter a locator for each check or remove empty rows.")
        check = f"expect {kind} {self.locator_type.get()}{target}"
        if kind == "text":
            check += " = " + self.expected.get().strip()
        reference = self.original["ref"] if self.original and self.original["check"] == check else "QA"
        return check, reference


class ReviewPanel(ttk.Frame):
    def __init__(self, parent, review, export, preferred=None):
        super().__init__(parent)
        self.review = review
        self.export = export
        self.rows = []
        side = ttk.Frame(self, padding=12)
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Cases", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        ttk.Button(side, text=f"Approve All Ready ({len(review.ready_indices)})",
                   command=self.approve_all, state="normal" if review.ready_indices else "disabled"
                   ).pack(anchor="w", pady=(0, 8))
        self.selector = ttk.Treeview(side, show="tree headings", columns=("Status",), selectmode="browse")
        self.selector.heading("#0", text="Case")
        self.selector.heading("Status", text="Review")
        self.selector.column("#0", width=175)
        self.selector.column("Status", width=96)
        self.selector.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(side, command=self.selector.yview)
        scroll.pack(side="right", fill="y")
        self.selector.configure(yscrollcommand=scroll.set)
        for i, case in enumerate(review.cases):
            self.selector.insert("", "end", iid=str(i), text=case["id"], values=[STATUS[case["status"]]])
        self.selector.bind("<<TreeviewSelect>>", self.choose_case)
        pane = ttk.Frame(self, padding=16)
        pane.pack(side="left", fill="both", expand=True)
        assignment = ttk.Frame(pane)
        assignment.pack(side="top", fill="x", pady=(0, 8))
        ttk.Label(assignment, text="Export to persona", style="Caption.TLabel").pack(side="left")
        self.persona = ttk.Combobox(assignment, values=PERSONAS,
                                    state="readonly", width=16)
        self.persona.pack(side="left", padx=8)
        self.progress = ttk.Label(assignment, style="Caption.TLabel")
        self.progress.pack(side="right")
        self.heading = ttk.Label(pane, style="Title.TLabel", wraplength=640)
        self.heading.pack(anchor="w")
        footer = ttk.Frame(pane)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        self.evidence = ttk.Button(footer, text="Open evidence", command=self.open_evidence)
        self.evidence.pack(side="left")
        self.confirmed = tk.BooleanVar(master=self)
        self.confirm = ttk.Checkbutton(footer, text="3. I resolved all questions", variable=self.confirmed, command=self.update_ready)
        self.approve_button = ttk.Button(
            footer, text="Approve & Export", style="Run.TButton", command=self.approve
        )
        self.approve_button.pack(side="right", padx=8)

        body = ttk.Panedwindow(pane, orient="horizontal")
        body.pack(fill="both", expand=True)
        detail = ttk.Frame(body, padding=(0, 0, 8, 0))
        checks = ttk.Frame(body, padding=(8, 0, 0, 0))
        body.add(detail, weight=1)
        body.add(checks, weight=1)

        ttk.Label(detail, text="1. Review steps and questions", style="Caption.TLabel").pack(anchor="w", pady=(0, 6))
        self.details = tk.Text(detail, wrap="word", width=36, height=12, state="disabled", padx=8, pady=8)
        scrollbar = ttk.Scrollbar(detail, command=self.details.yview)
        scrollbar.pack(side="right", fill="y")
        self.details.configure(yscrollcommand=scrollbar.set)
        self.details.pack(fill="both", expand=True)

        ttk.Label(checks, text="Expected results", style="Caption.TLabel").pack(anchor="w")
        self.check_summary = ttk.Label(checks, wraplength=380, justify="left")
        self.edit_checks = ttk.Button(checks, text="Edit checks", command=self.show_check_editor)
        self.editor = ttk.Frame(checks)
        ttk.Button(self.editor, text="Add check", command=self.add_check).pack(side="bottom", anchor="w", pady=(6, 0))
        canvas = tk.Canvas(self.editor, highlightthickness=0, background="white", width=315)
        scroll = ttk.Scrollbar(self.editor, command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(fill="both", expand=True)
        self.check_pane = ttk.Frame(canvas)
        content = canvas.create_window((0, 0), window=self.check_pane, anchor="nw")
        self.check_pane.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(content, width=event.width))
        self.canvas = canvas

        first = next((i for i, case in enumerate(review.cases) if case["status"] == "pending"), 0)
        target = next((i for i, c in enumerate(review.cases) if c["id"] == preferred), first)
        self.selector.selection_set(str(target))
        self.selector.see(str(target))

    def choose_case(self, _event=None):
        if not self.selector.selection():
            return
        self.index = int(self.selector.selection()[0])
        case = self.review.cases[self.index]
        self.persona.set(case.get("persona", "standard").title())
        self.heading.configure(text=case["title"])
        source = case["source"]
        self.ids = evidence_ids(self.review.root, source)
        sections = [
            f"Source · {source['run']}" if source else "QA-authored",
            case["goal"],
            "\n".join(f"Precondition · {item}" for item in case["preconditions"]),
            "\n".join(f"{i}. {step}" for i, step in enumerate(case["steps"], 1)),
            "\n".join(case["observed"] + case["hermes"]),
            "\n".join("Choose the expected result on the right." if item == "No expected result was proposed: add an expect line."
                      else f"Question · {item}" for item in case["questions"]),
        ]
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(section for section in sections if section))
        self.details.configure(state="disabled")
        self.details.yview_moveto(0)
        for row in self.rows:
            row.frame.destroy()
        self.rows.clear()
        for item in case["expects"]:
            self.add_check(item)
        if not self.rows:
            self.add_check()
        if case["expects"] and not case["questions"]:
            self.editor.pack_forget()
            self.check_summary.configure(text="\n\n".join(
                item["check"].removeprefix("expect ")
                + ("\n" + item["ref"].removeprefix("PENDING ") if item.get("rule") else "")
                for item in case["expects"]
            ))
            self.check_summary.pack(anchor="w", pady=10)
            self.edit_checks.pack(anchor="w")
        else:
            self.show_check_editor()
        self.canvas.yview_moveto(0)
        self.confirmed.set(False)
        self.confirm.pack_forget()
        if case["questions"]:
            self.confirm.pack(side="left", padx=8)
        self.update_ready()
        self.evidence.configure(state="normal" if case["source"] else "disabled")

    def show_check_editor(self):
        self.check_summary.pack_forget()
        self.edit_checks.pack_forget()
        self.editor.pack(fill="both", expand=True)

    def update_ready(self):
        case = self.review.cases[self.index]
        if case["status"] == "rejected":
            reason = "Rejected case"
        elif not self.rows:
            reason = "Add an expected result"
        elif any(not row.locator.get().strip() for row in self.rows):
            reason = "Choose an element to check"
        elif any(row.kind.get() == "Text equals" and not row.expected.get().strip() for row in self.rows):
            reason = "Enter the expected text"
        elif case["questions"] and not self.confirmed.get():
            reason = "Confirm the questions below"
        else:
            reason = ""
        self.progress.configure(text=reason or "Ready to approve", foreground="#965100" if reason else "#12704a")
        self.approve_button.configure(state="disabled" if reason or self.winfo_toplevel().busy else "normal")

    def add_check(self, item=None):
        self.rows.append(CheckRow(self, self.check_pane, item))
        self.update_ready()
        if item is None:
            self.rows[-1].entry.focus_set()

    def remove_check(self, row):
        self.rows.remove(row)
        row.frame.destroy()
        self.update_ready()

    def open_evidence(self):
        source = self.review.cases[self.index]["source"]
        if source:
            path = self.review.root / "evidence" / "runs" / source["run"]
            if path.is_dir():
                self.winfo_toplevel().open_result(path)
            else:
                messagebox.showinfo("Evidence", "Discovery evidence folder unavailable.", parent=self)

    def approve(self):
        if self.winfo_toplevel().busy:
            return
        try:
            checks = [row.value() for row in self.rows]
            self.review.approve(self.index, checks, questions_resolved=self.confirmed.get(),
                                persona=self.persona.get().lower())
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            messagebox.showerror("Cannot approve case", str(exc), parent=self)
            return
        self.export(self.review.cases[self.index]["id"])

    def approve_all(self):
        if self.winfo_toplevel().busy or not self.review.ready_indices:
            return
        eligible = [self.review.cases[i] for i in self.review.ready_indices]
        blocked = sum(case["status"] == "pending" for case in self.review.cases) - len(eligible)
        win = tk.Toplevel(self)
        win.title("Approve all ready cases")
        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Ready to approve and export ({len(eligible)})",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"Pending cases still needing review: {blocked}", wraplength=440).pack(anchor="w", pady=6)
        preview = tk.Listbox(body, height=min(8, len(eligible)), width=60)
        for case in eligible:
            preview.insert("end", f"{case['id']}  ·  {case['title']}")
        preview.pack(fill="x", pady=6)
        ttk.Label(body, text="Export to persona").pack(anchor="w")
        keep = "Keep assigned personas"
        assignment = ttk.Combobox(body, values=(keep, *PERSONAS), state="readonly", width=28)
        assignment.set(keep)
        assignment.pack(anchor="w", pady=6)
        footer = ttk.Frame(body)
        footer.pack(fill="x", pady=(10, 0))

        def submit():
            try:
                persona = assignment.get()
                ids = self.review.approve_all_ready(None if persona == keep else persona.lower())
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                win.destroy()
                messagebox.showerror("Cannot approve cases", str(exc), parent=self)
                return
            win.destroy()
            self.export(ids)

        ttk.Button(footer, text="Approve & Export", style="Run.TButton", command=submit).pack(side="right")
        cancel = ttk.Button(footer, text="Cancel", command=win.destroy)
        cancel.pack(side="right", padx=8)
        messagebox.present(win, cancel)
