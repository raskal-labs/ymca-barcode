#!/usr/bin/env python3
"""
YMCA Card Maker GUI v2.0 (Database & Batching Edition)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

from db_manager import DatabaseManager

APP_VERSION = "2.0"

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = REPO_ROOT / "src" / "ymca_card_maker.py"
USER_CFG = REPO_ROOT / ".user_config.json"
PROFILE_DB = REPO_ROOT / "profiles" / "associations.json"

GENERAL_DEFAULTS = {"header_url": "ymca.org", "header_title": "YMCA", "default_data": "YXXXX0123456"}
REPORTS = [
    ("ymca_letter_6up", "YMCA Letter 6-up (auto-pagination)"),
    ("ymca_letter_1up", "YMCA Letter 1-up (1 per page)"),
    ("ymca_cr80_1up", "YMCA CR80 1-up (card-sized page)"),
    ("barcode_svg", "Barcode SVG (single/batch)"),
    ("barcode_png", "Barcode PNG (single/batch)"),
    ("ymca_letter_6up_mixed", "YMCA Letter 6-up Mixed"),
    ("avery5164_6up", "Avery 5164 / 8164 6-up"),
]

def read_json(path: Path) -> dict:
    if not path.exists(): return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))

def write_json_no_bom(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")

class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"YMCA Card Maker {APP_VERSION}")
        self.resizable(False, False)
        
        self.db = DatabaseManager(str(REPO_ROOT / ".databases"))
        self.user_cfg = read_json(USER_CFG)
        
        # Load associations (base + custom)
        self.associations = self._load_all_associations()
        
        # Barcode Input State (Up to 6)
        self.barcode_vars = [tk.StringVar(value=self.user_cfg.get("default_data", GENERAL_DEFAULTS["default_data"]))]
        self.barcode_frames = []

        self.var_report = tk.StringVar(value=REPORTS[0][0])
        self.var_checksum = tk.BooleanVar(value=False)
        self.var_text = tk.BooleanVar(value=False)
        self.var_plus = tk.BooleanVar(value=False)
        self.var_timestamp = tk.BooleanVar(value=True)
        self.var_no_holes = tk.BooleanVar(value=False)
        self.var_unlock_assoc = tk.BooleanVar(value=False)

        self.var_header_url = tk.StringVar(value=self.user_cfg.get("header_url", GENERAL_DEFAULTS["header_url"]))
        self.var_header_title = tk.StringVar(value=self.user_cfg.get("header_title", GENERAL_DEFAULTS["header_title"]))
        
        # Paths
        self.var_zint_exe = tk.StringVar(value=self.user_cfg.get("zint_exe", ""))
        self.var_ocrb_ttf = tk.StringVar(value=self.user_cfg.get("ocrb_ttf", ""))
        self.var_out_dir = tk.StringVar(value=self.user_cfg.get("out_dir", ""))
        self.var_gen_dir = tk.StringVar(value=self.user_cfg.get("gen_dir", ""))

        self._build_menu()
        self._build_ui()
        self._apply_assoc_lock()
        
        # Set to default association if it exists in config
        def_assoc = self.user_cfg.get("default_association")
        if def_assoc and def_assoc in [a['name'] for a in self.associations]:
            self.var_assoc.set(def_assoc)
            self._on_assoc_selected()

    def _load_all_associations(self) -> list[dict]:
        try:
            base_db = read_json(PROFILE_DB)
            base_list = base_db.get("associations", []) if isinstance(base_db.get("associations"), list) else []
        except: base_list = []
        return base_list + self.db.get_custom_associations()

    def _build_menu(self):
        menubar = tk.Menu(self)
        self.config(menu=menubar)
        db_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Database", menu=db_menu)
        db_menu.add_command(label="Save Current View as Job...", command=self._ui_save_job)
        db_menu.add_command(label="Save Current Barcodes to DB...", command=self._ui_save_barcodes)
        db_menu.add_separator()
        db_menu.add_command(label="Add Custom Association...", command=self._ui_add_assoc)

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        # --- ASSOCIATION & HEADER FRAME ---
        frm_assoc = ttk.LabelFrame(self, text="Association & Header")
        frm_assoc.grid(row=0, column=0, sticky="ew", **pad)
        
        assoc_names = ["(Custom / manual)"] + [a["name"] for a in self.associations]
        self.var_assoc = tk.StringVar(value=assoc_names[0])
        cmb = ttk.Combobox(frm_assoc, textvariable=self.var_assoc, values=assoc_names, state="readonly", width=40)
        cmb.grid(row=0, column=0, sticky="w", padx=8, pady=6)
        cmb.bind("<<ComboboxSelected>>", lambda _e: self._on_assoc_selected())
        
        ttk.Button(frm_assoc, text="Set as Default", command=self._set_default_assoc).grid(row=0, column=1, padx=4)
        
        ttk.Checkbutton(frm_assoc, text="Unlock Manual Editing", variable=self.var_unlock_assoc, command=self._apply_assoc_lock).grid(row=0, column=2, padx=10)

        ttk.Label(frm_assoc, text="URL").grid(row=1, column=0, sticky="w", padx=8, pady=2)
        self.entry_url = ttk.Entry(frm_assoc, textvariable=self.var_header_url, width=40)
        self.entry_url.grid(row=1, column=1, columnspan=2, sticky="w", padx=8, pady=2)

        ttk.Label(frm_assoc, text="Title").grid(row=2, column=0, sticky="w", padx=8, pady=2)
        self.entry_title = ttk.Entry(frm_assoc, textvariable=self.var_header_title, width=40)
        self.entry_title.grid(row=2, column=1, columnspan=2, sticky="w", padx=8, pady=2)

        # --- DYNAMIC BARCODES FRAME ---
        self.frm_barcodes = ttk.LabelFrame(self, text="Barcodes (Max 6 per page)")
        self.frm_barcodes.grid(row=1, column=0, sticky="ew", **pad)
        self._render_barcode_inputs()

        # --- REPORT FRAME ---
        frm_main = ttk.LabelFrame(self, text="Report & Options")
        frm_main.grid(row=2, column=0, sticky="ew", **pad)
        ttk.Label(frm_main, text="Report type").grid(row=0, column=0, sticky="w", padx=8, pady=4)
        cmb_report = ttk.Combobox(frm_main, textvariable=self.var_report, values=[r[0] for r in REPORTS], state="readonly", width=36)
        cmb_report.grid(row=0, column=1, sticky="w", padx=8, pady=4)

        self.chk_checksum = ttk.Checkbutton(frm_main, text="Checksum (Mod43)", variable=self.var_checksum)
        self.chk_checksum.grid(row=1, column=0, sticky="w", padx=8, pady=2)
        ttk.Checkbutton(frm_main, text="Timestamp outputs", variable=self.var_timestamp).grid(row=1, column=1, sticky="w", padx=8, pady=2)
        ttk.Checkbutton(frm_main, text="No holes (YMCA)", variable=self.var_no_holes).grid(row=2, column=0, sticky="w", padx=8, pady=2)

        # --- BUTTONS ---
        frm_btn = ttk.Frame(self)
        frm_btn.grid(row=3, column=0, sticky="ew", padx=10, pady=10)
        ttk.Button(frm_btn, text="Run Generator", command=self._run).pack(side=tk.LEFT, padx=6)
        ttk.Button(frm_btn, text="Open Output Folder", command=self._open_output).pack(side=tk.LEFT, padx=6)

    def _render_barcode_inputs(self):
        # Clear existing
        for widget in self.frm_barcodes.winfo_children(): widget.destroy()

        for i, var in enumerate(self.barcode_vars):
            row_frm = ttk.Frame(self.frm_barcodes)
            row_frm.pack(fill="x", pady=2, padx=8)
            ttk.Label(row_frm, text=f"Position {i+1}:", width=10).pack(side="left")
            ttk.Entry(row_frm, textvariable=var, width=35).pack(side="left", padx=5)
            
            if len(self.barcode_vars) > 1:
                ttk.Button(row_frm, text="-", width=3, command=lambda idx=i: self._remove_barcode(idx)).pack(side="left")

        # Add button
        if len(self.barcode_vars) < 6:
            ttk.Button(self.frm_barcodes, text="+ Add Barcode Slot", command=self._add_barcode).pack(pady=5)

    def _add_barcode(self):
        if len(self.barcode_vars) < 6:
            self.barcode_vars.append(tk.StringVar(value=""))
            self._render_barcode_inputs()

    def _remove_barcode(self, index):
        self.barcode_vars.pop(index)
        self._render_barcode_inputs()

    def _apply_assoc_lock(self):
        state = "normal" if self.var_unlock_assoc.get() else "disabled"
        self.entry_url.config(state=state)
        self.entry_title.config(state=state)

    def _on_assoc_selected(self) -> None:
        name = self.var_assoc.get()
        if name == "(Custom / manual)": return
        for a in self.associations:
            if a["name"] == name:
                # Temporarily unlock to set text programmatically
                self.entry_url.config(state="normal")
                self.entry_title.config(state="normal")
                self.var_header_url.set(a.get("url", GENERAL_DEFAULTS["header_url"]))
                self.var_header_title.set(a.get("title", GENERAL_DEFAULTS["header_title"]))
                self._apply_assoc_lock()
                break

    def _set_default_assoc(self):
        name = self.var_assoc.get()
        if name != "(Custom / manual)":
            self.user_cfg["default_association"] = name
            write_json_no_bom(USER_CFG, self.user_cfg)
            messagebox.showinfo("Saved", f"'{name}' set as default association.")

    # --- DATABASE METHODS ---
    def _ui_save_job(self):
        job_name = simpledialog.askstring("Save Job", "Enter a name for this Job:")
        if not job_name: return
        
        positions = {}
        for i, var in enumerate(self.barcode_vars):
            code = var.get().strip()
            if code:
                positions[str(i+1)] = {
                    "barcode": code,
                    "association": self.var_assoc.get(),
                    "notes": ""
                }
        self.db.save_job(job_name, positions)
        messagebox.showinfo("Saved", f"Job '{job_name}' saved to database.")

    def _ui_save_barcodes(self):
        count = 0
        assoc = self.var_assoc.get()
        for var in self.barcode_vars:
            code = var.get().strip()
            if code:
                self.db.save_barcode(code, assoc, "Saved from GUI")
                count += 1
        messagebox.showinfo("Saved", f"Saved {count} barcodes to JSONL database.")

    def _ui_add_assoc(self):
        name = simpledialog.askstring("Add Association", "Name (e.g., YMCA Springfield):")
        if not name: return
        url = simpledialog.askstring("Add Association", "URL (e.g., ymca.org):")
        title = simpledialog.askstring("Add Association", "Title (e.g., YMCA):")
        if name and url and title:
            self.db.save_custom_association(name, url, title)
            self.associations = self._load_all_associations()
            self.var_assoc.set(name)
            self._on_assoc_selected()
            messagebox.showinfo("Success", "Custom association added!")

    # --- RUNNER ---
    def _run(self) -> None:
        rpt = self.var_report.get().strip()
        cmd = [sys.executable, str(CLI_PATH), "-r", rpt]
        
        # Collect active barcodes
        active_barcodes = [v.get().strip() for v in self.barcode_vars if v.get().strip()]
        if not active_barcodes:
            messagebox.showerror("Error", "Please enter at least one barcode.")
            return

        # Write to a temporary file for the CLI to batch process
        tmp_file = REPO_ROOT / ".gen_barcodes" / "tmp_batch.txt"
        tmp_file.parent.mkdir(exist_ok=True)
        tmp_file.write_text("\n".join(active_barcodes), encoding='utf-8')
        cmd += ["-f", str(tmp_file)]

        if self.var_header_url.get().strip(): cmd += ["--header-url", self.var_header_url.get().strip()]
        if self.var_header_title.get().strip(): cmd += ["--header-title", self.var_header_title.get().strip()]
        if self.var_checksum.get() and rpt != "ymca_letter_6up_mixed": cmd += ["--checksum"]
        if self.var_timestamp.get(): cmd += ["--timestamp"]
        if self.var_no_holes.get(): cmd += ["--no-holes"]
        
        if self.var_zint_exe.get().strip(): cmd += ["--zint-exe", self.var_zint_exe.get().strip()]
        if self.var_ocrb_ttf.get().strip(): cmd += ["--ocrb-ttf", self.var_ocrb_ttf.get().strip()]
        if self.var_out_dir.get().strip(): cmd += ["--out-dir", self.var_out_dir.get().strip()]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0: messagebox.showerror("Error", (proc.stdout + "\n" + proc.stderr).strip())
            else: messagebox.showinfo("Done", proc.stdout.strip() or "Done")
        except Exception as e:
            messagebox.showerror("Run failed", str(e))

    def _open_output(self) -> None:
        out_dir = self.var_out_dir.get().strip() or "out"
        p = (REPO_ROOT / out_dir).resolve() if not Path(out_dir).is_absolute() else Path(out_dir)
        p.mkdir(parents=True, exist_ok=True)
        if sys.platform.startswith("win"): subprocess.run(["explorer", str(p)])
        elif sys.platform == "darwin": subprocess.run(["open", str(p)])
        else: subprocess.run(["xdg-open", str(p)])

def main() -> int:
    App().mainloop()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())