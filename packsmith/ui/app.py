"""
Packsmith Desktop UI - Tkinter, clean modern look.
Location: packsmith/ui/app.py
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pathlib, json, threading, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from packsmith.core.scanner import scan_instance
from packsmith.core.diagnostics import analyze, dependency_debug_view
from packsmith.core.providers.modrinth import ModrinthProvider
from packsmith.core.test_env.local import LocalTestEnvironment
from packsmith.core.repair.engine import RepairEngine
from packsmith.core import backup as backup_mod
from packsmith.core import mrpack as mrpack_mod

APP_TITLE="Packsmith"
BG="#0f1115"
CARD="#1a1d24"
ACCENT="#6c5ce7"
ACCENT2="#00cec9"
TEXT="#e8e8e8"
MUTED="#9aa0b0"
ERROR="#ff6b6b"
WARN="#fdcb6e"
OK="#00b894"

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x680")
        self.configure(bg=BG)
        # ttk style
        style=ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI",10))
        style.configure("Title.TLabel", font=("Segoe UI",22,"bold"), foreground=TEXT)
        style.configure("Subtitle.TLabel", font=("Segoe UI",10), foreground=MUTED)
        style.configure("H2.TLabel", font=("Segoe UI",11,"bold"), foreground=TEXT, background=CARD)
        style.configure("Accent.TButton", font=("Segoe UI",10,"bold"), padding=10)
        style.map("Accent.TButton", background=[("active",ACCENT)], foreground=[("active","white")])

        self.instance_path: pathlib.Path | None = None
        self.info=None
        self.problems=[]
        self.candidates=[]
        self.verified=None
        self.backup_path=None
        self.recent_file = pathlib.Path.home()/".cache/packsmith/recent.json"
        self.recent_file.parent.mkdir(parents=True, exist_ok=True)
        self.provider=ModrinthProvider()
        self.test_env=LocalTestEnvironment()
        self.engine=RepairEngine(self.test_env, self.provider)

        self.container=ttk.Frame(self)
        self.container.pack(fill="both", expand=True)
        self.debug_text = ""
        self.last_import_info = None
        self.show_home()

    def _safe_after(self, ms, func):
        try:
            if self.winfo_exists():
                self.after(ms, func)
        except tk.TclError:
            pass
        except:
            pass

    # ---------- helpers ----------
    def clear(self):
        for w in self.container.winfo_children(): w.destroy()

    def add_recent(self, p: pathlib.Path):
        try:
            data=[]
            if self.recent_file.exists(): data=json.loads(self.recent_file.read_text(encoding="utf-8"))
            data=[x for x in data if x!=str(p)]
            data.insert(0,str(p))
            data=data[:6]
            self.recent_file.write_text(json.dumps(data), encoding="utf-8")
        except: pass

    def get_recent(self):
        try:
            if self.recent_file.exists(): return json.loads(self.recent_file.read_text(encoding="utf-8"))
        except: pass
        return []

    # ---------- HOME ----------
    def show_home(self):
        self.clear()
        outer=tk.Frame(self.container, bg=BG)
        outer.pack(fill="both", expand=True, padx=32, pady=24)

        tk.Label(outer, text="Packsmith", font=("Segoe UI",32,"bold"), bg=BG, fg=TEXT).pack(pady=(40,4))
        tk.Label(outer, text="Repair your Minecraft modpack.", font=("Segoe UI",12), bg=BG, fg=MUTED).pack(pady=(0,32))

        btn_frame=tk.Frame(outer, bg=BG)
        btn_frame.pack()

        def style_btn(b): 
            b.configure(bg=ACCENT, fg="white", activebackground="#5a4bd1", activeforeground="white",
                        font=("Segoe UI",11,"bold"), bd=0, padx=22, pady=10, cursor="hand2", relief="flat")
            b.bind("<Enter>", lambda e: b.configure(bg="#5a4bd1"))
            b.bind("<Leave>", lambda e: b.configure(bg=ACCENT))
        b1=tk.Button(btn_frame, text="  Select Instance  ", command=self.select_instance)
        b2=tk.Button(btn_frame, text="  Import .mrpack  ", command=self.import_mrpack)
        # style secondary
        b2.configure(bg=CARD, fg=TEXT, activebackground="#252836", font=("Segoe UI",11,"bold"), bd=0, padx=22, pady=10, cursor="hand2")
        b2.bind("<Enter>", lambda e: b2.configure(bg="#252836"))
        b2.bind("<Leave>", lambda e: b2.configure(bg=CARD))
        style_btn(b1)
        b1.pack(side="left", padx=8)
        b2.pack(side="left", padx=8)

        # Recent
        tk.Label(outer, text="Recent instances", font=("Segoe UI",10,"bold"), bg=BG, fg=MUTED).pack(pady=(36,8))
        rec=self.get_recent()
        if rec:
            for r in rec:
                row=tk.Frame(outer, bg=CARD, bd=0)
                row.pack(fill="x", pady=4, padx=60)
                tk.Label(row, text=r, bg=CARD, fg=TEXT, font=("Segoe UI",9), anchor="w").pack(side="left", padx=12, pady=10, fill="x", expand=True)
                tk.Button(row, text="Open", bg=ACCENT, fg="white", bd=0, padx=12, pady=4, cursor="hand2",
                          command=lambda p=r: self.open_instance(pathlib.Path(p))).pack(side="right", padx=8)
        else:
            tk.Label(outer, text="No recent instances.", bg=BG, fg=MUTED, font=("Segoe UI",9,"italic")).pack()

        # footer
        tk.Label(outer, text="Prototype • Real diagnostics • Verified fixes only", bg=BG, fg="#555", font=("Segoe UI",8)).pack(side="bottom", pady=20)

    def select_instance(self):
        p=filedialog.askdirectory(title="Select Minecraft instance directory")
        if p: self.open_instance(pathlib.Path(p))

    def import_mrpack(self):
        f=filedialog.askopenfilename(title="Select .mrpack", filetypes=[("Modrinth Pack","*.mrpack"),("All","*.*")])
        if not f: return
        # Destination defaults to a new folder next to mrpack or temp under imports/
        default_dest = pathlib.Path(f).stem + "_instance"
        dest=filedialog.askdirectory(title="Select destination folder for imported instance (will be created if empty)")
        if not dest: return
        # If user selected an existing folder, use subfolder for isolation when folder not empty
        dest_path = pathlib.Path(dest)
        # If dest contains files already, create subfolder
        if any(dest_path.iterdir()):
            dest_path = dest_path / default_dest
            dest_path.mkdir(parents=True, exist_ok=True)

        # Show progress dialog with debug log
        dlg = tk.Toplevel(self)
        dlg.title("Importing .mrpack")
        dlg.geometry("700x500")
        dlg.configure(bg=BG)
        dlg.transient(self); dlg.grab_set()
        tk.Label(dlg, text="Importing .mrpack — downloading mod JARs from Modrinth...", bg=BG, fg=TEXT, font=("Segoe UI",11,"bold")).pack(pady=10)
        log_text = tk.Text(dlg, bg=CARD, fg=TEXT, font=("Consolas",8), wrap="word", height=22)
        log_text.pack(fill="both", expand=True, padx=12, pady=6)
        log_text.configure(state="disabled")
        status_var = tk.StringVar(value="Opening archive...")
        tk.Label(dlg, textvariable=status_var, bg=BG, fg=MUTED, font=("Segoe UI",8)).pack(pady=4)
        def append_log(msg):
            try:
                if not log_text.winfo_exists():
                    return
                log_text.configure(state="normal")
                log_text.insert("end", msg + "\n")
                log_text.see("end")
                log_text.configure(state="disabled")
                if status_var.winfo_exists():
                    status_var.set(msg[:100])
            except tk.TclError:
                return
        append_log(f"Selected: {f}")
        append_log(f"Destination: {dest_path}")

        def work():
            try:
                def cb(msg):
                    try:
                        if self.winfo_exists():
                            self.after(0, lambda m=msg: append_log(m))
                    except:
                        pass
                info = mrpack_mod.import_mrpack(pathlib.Path(f), dest_path, progress_cb=cb)
                self.last_import_info = info
                def done():
                    try:
                        if not dlg.winfo_exists():
                            return
                    except:
                        return
                    append_log("--- Import complete ---")
                    append_log(f"Minecraft: {info.get('mcVersion')}")
                    append_log(f"Loader: {info.get('loader')} {info.get('loaderVersion')}")
                    append_log(f"Manifest files: {len(info.get('files',[]))}")
                    append_log(f"Mod files: {len(info.get('modEntries',[]))}")
                    append_log(f"Downloaded: {info.get('downloadedCount',0)}")
                    append_log(f"Mods parsed: {info.get('mods',0)}")
                    # Keep dialog for user to review, add buttons
                    btn_frame = tk.Frame(dlg, bg=BG)
                    btn_frame.pack(pady=8)
                    def open_and_close():
                        dlg.destroy()
                        # short info popup with summary + debug lines
                        summary = (
                            f"Minecraft: {info.get('mcVersion')}\n"
                            f"Loader: {info.get('loader')} {info.get('loaderVersion') or ''}\n"
                            f"Mods: {info.get('mods',0)}\n"
                            f"Manifest files: {len(info.get('files',[]))}\n"
                            f"Mod files: {len(info.get('modEntries',[]))}\n"
                            f"Downloaded: {info.get('downloadedCount',0)}/{len(info.get('files',[]))}\n"
                            f"Unresolved: {len(info.get('unresolved',[]))}"
                        )
                        # Show debug log in scrollable message
                        top = tk.Toplevel(self)
                        top.title("Import Debug Log")
                        top.geometry("720x460")
                        top.configure(bg=CARD)
                        top.transient(self); top.grab_set()
                        tk.Label(top, text=f"Imported {info.get('name')}", bg=CARD, fg=OK, font=("Segoe UI",12,"bold")).pack(pady=8)
                        tk.Label(top, text=summary, bg=CARD, fg=TEXT, font=("Consolas",9), justify="left").pack(pady=6)
                        txt = tk.Text(top, bg=BG, fg=TEXT, font=("Consolas",7), wrap="word")
                        txt.pack(fill="both", expand=True, padx=10, pady=6)
                        txt.insert("end", "\n".join(info.get("log",[])))
                        txt.configure(state="disabled")
                        tk.Button(top, text="Open Instance", bg=ACCENT, fg="white", bd=0, padx=16, pady=6,
                                  command=lambda: (top.destroy(), self.open_instance(dest_path))).pack(pady=8)
                        tk.Button(top, text="Close", bg=BG, fg=TEXT, bd=0, padx=12, pady=4, command=top.destroy).pack()
                    tk.Button(btn_frame, text="View Result & Open", bg=ACCENT, fg="white", bd=0, padx=18, pady=8, command=open_and_close).pack(side="left", padx=6)
                    tk.Button(btn_frame, text="Close", bg=CARD, fg=TEXT, bd=0, padx=12, pady=6, command=dlg.destroy).pack(side="left", padx=6)
                try:
                    if self.winfo_exists():
                        self.after(0, done)
                except:
                    pass
            except Exception as e:
                try:
                    if self.winfo_exists():
                        self.after(0, lambda: (append_log(f"IMPORT FAILED: {e}"), messagebox.showerror("Import failed", str(e)), dlg.destroy() if dlg.winfo_exists() else None))
                except:
                    pass
        threading.Thread(target=work, daemon=True).start()

    def open_instance(self, path: pathlib.Path):
        if not path.exists():
            messagebox.showerror("Not found", str(path))
            return
        self.instance_path=path
        self.add_recent(path)
        self.show_instance()

    # ---------- INSTANCE ----------
    def show_instance(self):
        self.clear()
        # header
        header=tk.Frame(self.container, bg=CARD, height=70)
        header.pack(fill="x")
        header.pack_propagate(False)
        left=tk.Frame(header, bg=CARD)
        left.pack(side="left", padx=20, pady=12)
        tk.Label(left, text="Packsmith  ›  "+self.instance_path.name, bg=CARD, fg=MUTED, font=("Segoe UI",9)).pack(anchor="w")
        tk.Label(left, text=self.instance_path.name, bg=CARD, fg=TEXT, font=("Segoe UI",14,"bold")).pack(anchor="w")
        tk.Label(left, text=str(self.instance_path), bg=CARD, fg=MUTED, font=("Segoe UI",7)).pack(anchor="w")
        tk.Button(header, text="← Home", bg=CARD, fg=MUTED, bd=1, relief="solid", padx=10, pady=4, cursor="hand2", command=self.show_home).pack(side="right", padx=20)

        # body scrollable
        body=tk.Frame(self.container, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=16)

        # Info card
        self.info_card=tk.Frame(body, bg=CARD, bd=0)
        self.info_card.pack(fill="x", pady=(0,12))
        self.info_labels={}
        # Will populate after scan
        # Problems area
        self.problems_frame=tk.Frame(body, bg=BG)
        self.problems_frame.pack(fill="both", expand=True)

        # bottom buttons
        btns=tk.Frame(body, bg=BG)
        btns.pack(fill="x", pady=10)

        self.status_var=tk.StringVar(value="Ready to analyze")
        tk.Label(btns, textvariable=self.status_var, bg=BG, fg=MUTED, font=("Segoe UI",9)).pack(side="left")

        def mk_btn(txt, cmd, primary=True):
            b=tk.Button(btns, text=txt, command=cmd, bd=0, padx=18, pady=8, cursor="hand2", font=("Segoe UI",10,"bold"))
            if primary:
                b.configure(bg=ACCENT, fg="white", activebackground="#5a4bd1")
                b.bind("<Enter>", lambda e: b.configure(bg="#5a4bd1"))
                b.bind("<Leave>", lambda e: b.configure(bg=ACCENT))
            else:
                b.configure(bg=CARD, fg=TEXT, activebackground="#252836")
                b.bind("<Enter>", lambda e: b.configure(bg="#252836"))
                b.bind("<Leave>", lambda e: b.configure(bg=CARD))
            b.pack(side="right", padx=6)
            return b
        self.btn_debug=mk_btn("View Dependencies", self.show_dependency_debug, primary=False)
        self.btn_dev_debug=mk_btn("Developer Debug", self.show_developer_debug, primary=False)
        self.btn_analyze=mk_btn("Analyze", self.do_analyze)
        self.btn_repair=mk_btn("Repair", self.do_repair)
        self.btn_apply=mk_btn("Apply Fix", self.do_apply)
        self.btn_undo=mk_btn("Undo", self.do_undo, primary=False)
        self.btn_apply.configure(state="disabled")
        self.btn_undo.configure(state="disabled")
        self.btn_debug.configure(state="disabled")
        self.btn_dev_debug.configure(state="disabled")

        # Auto-analyze
        self.do_analyze()

    def refresh_info_card(self):
        for w in self.info_card.winfo_children(): w.destroy()
        if not self.info:
            tk.Label(self.info_card, text="No instance scanned yet.", bg=CARD, fg=MUTED, font=("Segoe UI",10)).pack(pady=16)
            return
        inner=tk.Frame(self.info_card, bg=CARD)
        inner.pack(fill="x", padx=16, pady=14)
        # row1
        r1=tk.Frame(inner, bg=CARD)
        r1.pack(fill="x")
        def chip(parent, label, val):
            f=tk.Frame(parent, bg="#242734", bd=0)
            f.pack(side="left", padx=(0,10))
            tk.Label(f, text=label, bg="#242734", fg=MUTED, font=("Segoe UI",7)).pack(anchor="w", padx=8, pady=(6,0))
            tk.Label(f, text=val or "—", bg="#242734", fg=TEXT, font=("Segoe UI",9,"bold")).pack(anchor="w", padx=8, pady=(0,6))
        chip(r1,"Minecraft", self.info.minecraft_version)
        chip(r1,"Loader", f"{self.info.loader or '—'} {self.info.loader_version or ''}")
        chip(r1,"Mods", str(len(self.info.mods)))
        # status summary
        errs=len([p for p in self.problems if p.severity=="error"])
        warns=len([p for p in self.problems if p.severity=="warning"])
        suggs=len([p for p in self.problems if p.severity=="suggestion"])
        r2=tk.Frame(inner, bg=CARD)
        r2.pack(fill="x", pady=(10,0))
        status_txt=f"{errs} Error(s)  •  {warns} Warning(s)  •  {suggs} Suggestion(s)"
        color=ERROR if errs else (WARN if warns else OK)
        tk.Label(r2, text="Status: ", bg=CARD, fg=MUTED, font=("Segoe UI",9)).pack(side="left")
        tk.Label(r2, text=status_txt, bg=CARD, fg=color, font=("Segoe UI",9,"bold")).pack(side="left")

    def refresh_problems(self):
        for w in self.problems_frame.winfo_children(): w.destroy()
        if not self.problems:
            tk.Label(self.problems_frame, text="No problems detected — instance looks healthy.", bg=BG, fg=OK, font=("Segoe UI",10)).pack(pady=20)
            return
        # canvas scroll
        canvas=tk.Canvas(self.problems_frame, bg=BG, highlightthickness=0)
        vsb=tk.Scrollbar(self.problems_frame, orient="vertical", command=canvas.yview)
        scrollf=tk.Frame(canvas, bg=BG)
        scrollf.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=scrollf, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        def _on_wheel(e):
            canvas.yview_scroll(int(-1*(e.delta/120)), "units")
        canvas.bind_all("<MouseWheel>", _on_wheel)

        for prob in self.problems:
            card=tk.Frame(scrollf, bg=CARD, bd=0, highlightbackground="#2a2d3a", highlightthickness=1)
            card.pack(fill="x", pady=6, padx=2)
            sev_color=ERROR if prob.severity=="error" else (WARN if prob.severity=="warning" else MUTED)
            top=tk.Frame(card, bg=CARD)
            top.pack(fill="x", padx=12, pady=(10,2))
            tk.Label(top, text=prob.severity.upper(), bg=sev_color, fg="white", font=("Segoe UI",7,"bold"), padx=6, pady=2).pack(side="left")
            if getattr(prob,'source',''):
                tk.Label(top, text=prob.source, bg="#2a2d3a", fg=MUTED, font=("Segoe UI",6), padx=4, pady=1).pack(side="left", padx=4)
            tk.Label(top, text=prob.title, bg=CARD, fg=TEXT, font=("Segoe UI",10,"bold"), wraplength=640, justify="left").pack(side="left", padx=8, anchor="w")
            tk.Label(card, text=prob.description, bg=CARD, fg=MUTED, font=("Segoe UI",9), wraplength=760, justify="left", anchor="w").pack(fill="x", padx=12, pady=2)
            if prob.evidence:
                ev=tk.Frame(card, bg="#242734")
                ev.pack(fill="x", padx=12, pady=6)
                tk.Label(ev, text="Evidence:", bg="#242734", fg=MUTED, font=("Segoe UI",8,"bold")).pack(anchor="w", padx=6, pady=(6,2))
                for e in prob.evidence[:3]:
                    tk.Label(ev, text="• "+e, bg="#242734", fg="#cfd2dc", font=("Consolas",7), wraplength=740, justify="left", anchor="w").pack(anchor="w", padx=6, pady=1)
                if prob.affected_mods:
                    tk.Label(ev, text="Affected: "+", ".join(prob.affected_mods), bg="#242734", fg=ACCENT2, font=("Segoe UI",7)).pack(anchor="w", padx=6, pady=(4,6))
                if prob.raw and prob.raw.get("raw"):
                    tk.Label(ev, text=f"Raw: {prob.raw.get('raw')[:120]}", bg="#242734", fg="#888", font=("Consolas",6), wraplength=740, justify="left", anchor="w").pack(anchor="w", padx=6, pady=1)

            # Possible fixes for this problem (filtered candidates)
            rel_cands=[c for c in self.candidates if any(ch.get("modId") in prob.affected_mods for ch in c.changes) or prob.severity=="error"]
            # For prototype, show first 2 candidates per problem
            if self.candidates and prob.severity=="error":
                fixes=tk.Frame(card, bg=CARD)
                fixes.pack(fill="x", padx=12, pady=(2,8))
                tk.Label(fixes, text="Possible fixes:", bg=CARD, fg=MUTED, font=("Segoe UI",8)).pack(anchor="w")
                for cand in self.candidates[:3]:
                    row=tk.Frame(fixes, bg=CARD)
                    row.pack(fill="x", pady=2)
                    tk.Label(row, text="• "+cand.description, bg=CARD, fg=TEXT, font=("Segoe UI",9)).pack(side="left")
                    tk.Label(row, text="["+cand.id+"]", bg=CARD, fg=MUTED, font=("Segoe UI",7)).pack(side="left", padx=6)

    def show_dependency_debug(self):
        if not self.info:
            messagebox.showinfo("No data", "Analyze an instance first.")
            return
        top = tk.Toplevel(self)
        top.title("Dependency Resolution Debug View")
        top.geometry("800x600")
        top.configure(bg=BG)
        top.transient(self); top.grab_set()
        tk.Label(top, text="Dependency Resolution Debug View", bg=BG, fg=TEXT, font=("Segoe UI",12,"bold")).pack(pady=8)
        tk.Label(top, text=f"Canonical mods: {len(self.info.mods)}  |  Errors: {len([p for p in self.problems if p.severity=='error'])}", bg=BG, fg=MUTED, font=("Segoe UI",8)).pack()
        txt = tk.Text(top, bg=CARD, fg=TEXT, font=("Consolas",8), wrap="word")
        txt.pack(fill="both", expand=True, padx=10, pady=8)
        try:
            view = dependency_debug_view(self.info)
        except Exception as e:
            view = f"Failed to build debug view: {e}"
        txt.insert("end", view)
        txt.configure(state="disabled")
        btnf = tk.Frame(top, bg=BG)
        btnf.pack(pady=6)
        tk.Button(btnf, text="Copy to Clipboard", bg=CARD, fg=TEXT, bd=0, padx=12, pady=4,
                  command=lambda: (self.clipboard_clear(), self.clipboard_append(view), messagebox.showinfo("Copied", "Debug view copied"))).pack(side="left", padx=6)
        tk.Button(btnf, text="Close", bg=ACCENT, fg="white", bd=0, padx=12, pady=4, command=top.destroy).pack(side="left", padx=6)

    def show_developer_debug(self):
        top = tk.Toplevel(self)
        top.title("Developer Debug Panel")
        top.geometry("900x650")
        top.configure(bg=BG)
        top.transient(self); top.grab_set()
        tk.Label(top, text="Developer Debug Panel", bg=BG, fg=TEXT, font=("Segoe UI",12,"bold")).pack(pady=6)
        txt = tk.Text(top, bg=CARD, fg=TEXT, font=("Consolas",7), wrap="word")
        txt.pack(fill="both", expand=True, padx=8, pady=6)
        lines = []
        lines.append("=== IMPORT ===")
        if self.last_import_info:
            info = self.last_import_info
            lines.append(f"Archive: {info.get('name')}")
            lines.append(f"Minecraft: {info.get('mcVersion')}")
            lines.append(f"Loader: {info.get('loader')} {info.get('loaderVersion')}")
            lines.append(f"Manifest entries: {len(info.get('files',[]))}")
            lines.append(f"Mod entries: {len(info.get('modEntries',[]))}")
            lines.append(f"Downloaded: {info.get('downloadedCount',0)}")
            lines.append(f"Mods parsed: {info.get('mods',0)}")
            lines.append(f"Unresolved: {len(info.get('unresolved',[]))}")
            for u in info.get('unresolved',[])[:5]:
                lines.append(f"  - {u}")
            lines.append("Log tail:")
            for l in info.get('log',[])[-10:]:
                lines.append(f"  {l}")
        else:
            lines.append("No import yet")
        lines.append("\n=== MOD SCANNER ===")
        if self.info:
            lines.append(f"Instance: {self.instance_path}")
            lines.append(f"MC: {self.info.minecraft_version} Loader: {self.info.loader} {self.info.loader_version} Mods: {len(self.info.mods)}")
            for m in self.info.mods[:15]:
                lines.append(f"  JAR: {getattr(m,'file_name','')} -> {getattr(m,'mod_id',getattr(m,'id',''))} {getattr(m,'version','')} [{getattr(m,'loader','')}] source={getattr(m,'source','')} metadata={getattr(m,'metadata_source','')}")
            if len(self.info.mods) > 15:
                lines.append(f"  ... and {len(self.info.mods)-15} more")
        else:
            lines.append("No scan yet")
        lines.append("\n=== DEPENDENCY RESOLUTION ===")
        if self.info:
            try:
                lines.append(dependency_debug_view(self.info)[:3000])
            except Exception as e:
                lines.append(f"Failed: {e}")
        lines.append("\n=== DIAGNOSTICS ===")
        for p in self.problems:
            lines.append(f"[{p.severity}] {p.source}: {p.title}")
            for ev in p.evidence[:2]:
                lines.append(f"  evidence: {ev[:120]}")
            if p.raw:
                lines.append(f"  raw: {str(p.raw)[:120]}")
        if not self.problems:
            lines.append("No problems")
        lines.append("\n=== REPAIR ===")
        for c in self.candidates:
            lines.append(f"Candidate {c.id}: {c.description} -> {c.changes}")
        if not self.candidates:
            lines.append("No candidates")
        if self.verified:
            lines.append(f"Verified fix: {self.verified.id} {self.verified.description}")
        lines.append("\n=== TEST ===")
        lines.append("TestEnvironment: LocalTestEnvironment")
        lines.append(f"Timeout: 60s, Success detection: log patterns {['Minecraft started','Done','Packsmith test marker: SUCCESS']}")
        if self.info and self.info.latest_log:
            lines.append(f"Latest log tail: {self.info.latest_log[:500]}")
        txt.insert("end", "\n".join(lines))
        txt.configure(state="disabled")
        tk.Button(top, text="Close", bg=ACCENT, fg="white", bd=0, padx=12, pady=4, command=top.destroy).pack(pady=6)

    # ---------- actions ----------
    def do_analyze(self):
        try:
            self.status_var.set("Scanning instance…")
            self.btn_analyze.configure(state="disabled")
        except:
            pass
        try:
            if hasattr(self, 'btn_debug'):
                self.btn_debug.configure(state="disabled")
            if hasattr(self, 'btn_dev_debug'):
                self.btn_dev_debug.configure(state="disabled")
        except:
            pass
        def work():
            try:
                info, probs = self.engine.diagnose(self.instance_path)
                cands=[]
                if probs:
                    cands=self.engine.find_candidates(info, probs)
                try:
                    dbg = dependency_debug_view(info)
                except Exception as e:
                    dbg = f"debug failed: {e}"
                def ui():
                    try:
                        if not self.winfo_exists() or not self.container.winfo_exists():
                            return
                        self.info=info; self.problems=probs; self.candidates=cands
                        self.debug_text = dbg
                        self.verified=None
                        self.refresh_info_card()
                        self.refresh_problems()
                        self.status_var.set(f"Analyzed: {len(probs)} problem(s), {len(cands)} candidate fix(es). | Canonical mods: {len(info.mods)}")
                        self.btn_analyze.configure(state="normal")
                        self.btn_repair.configure(state="normal" if cands else "disabled")
                        self.btn_apply.configure(state="disabled")
                        if hasattr(self, 'btn_debug'):
                            self.btn_debug.configure(state="normal")
                        if hasattr(self, 'btn_dev_debug'):
                            self.btn_dev_debug.configure(state="normal")
                    except tk.TclError:
                        pass
                self._safe_after(0, ui)
            except Exception as e:
                import traceback; traceback.print_exc()
                try:
                    self._safe_after(0, lambda: (messagebox.showerror("Scan failed", str(e)), self.btn_analyze.configure(state="normal"), self.status_var.set("Scan failed")))
                except:
                    pass
        threading.Thread(target=work, daemon=True).start()

    def do_repair(self):
        if not self.candidates:
            messagebox.showinfo("No fixes", "No candidate fixes generated.")
            return
        self.status_var.set("Repairing: creating temporary copy & testing candidates…")
        self.btn_repair.configure(state="disabled")
        dlg=tk.Toplevel(self)
        dlg.title("Repair - DIAGNOSE → TEST → VERIFY")
        dlg.geometry("700x500")
        dlg.configure(bg=BG)
        dlg.transient(self); dlg.grab_set()
        tk.Label(dlg, text="Repair progress  [POSSIBLE FIX → TEST → VERIFIED/FAILED]", bg=BG, fg=TEXT, font=("Segoe UI",10,"bold")).pack(pady=6)
        tk.Label(dlg, text="Never modifies original during testing. Each candidate is tested in an isolated copy.", bg=BG, fg=MUTED, font=("Segoe UI",7)).pack()
        log=tk.Text(dlg, bg=CARD, fg=TEXT, font=("Consolas",8), wrap="word", height=22)
        log.pack(fill="both", expand=True, padx=12, pady=6)
        def append(txt):
            try:
                if not dlg.winfo_exists() or not log.winfo_exists():
                    return
                log.configure(state="normal")
                log.insert("end", txt+"\n")
                log.see("end")
                log.configure(state="disabled")
                if self.winfo_exists():
                    self.status_var.set(txt[:80])
            except tk.TclError:
                return
        def safe_after(fn):
            try:
                if self.winfo_exists():
                    self.after(0, fn)
            except:
                pass
        def work():
            safe_after(lambda: append("DIAGNOSE: Found {} problems, {} candidates".format(len(self.problems), len(self.candidates))))
            for c in self.candidates:
                safe_after(lambda c=c: append(f"  POSSIBLE FIX: {c.id} -> {c.description} | {c.reason}"))
            def on_attempt(attempt):
                # Called from worker thread - schedule on main thread
                def do_append():
                    status = "VERIFIED FIX" if attempt.success else "FAILED FIX"
                    append(f"")
                    append(f"--- Testing candidate {attempt.index}/{len(self.candidates)}: {attempt.candidate.id} ---")
                    append(f"Change: {attempt.candidate.description}")
                    append(f"Creating isolated test instance... (copy mods, config, preserve metadata)")
                    append(f"Installing actual files: {attempt.candidate.changes}")
                    append(f"Launching Minecraft (timeout 60s)...")
                    append(f"Capturing stdout/stderr/latest.log...")
                    append(f"Result: {status} | {attempt.reason}")
                    if attempt.stdout:
                        for line in attempt.stdout.splitlines()[:5]:
                            append(f"  log: {line[:120]}")
                    if not attempt.success:
                        append(f"Reverting test instance... (original untouched)")
                    else:
                        append(f"Test PASSED: Minecraft reached expected startup state")
                safe_after(do_append)

            result=self.engine.try_repairs(self.instance_path, self.candidates, on_attempt=on_attempt, timeout=60)
            def done():
                try:
                    if dlg.winfo_exists():
                        dlg.destroy()
                except:
                    pass
                try:
                    if self.winfo_exists():
                        self.btn_repair.configure(state="normal")
                except:
                    pass
                if result.success:
                    self.verified=result.verified_fix
                    safe_after(lambda: append(f"VERIFIED FIX: {result.verified_fix.description}"))
                    if self.winfo_exists():
                        self.status_var.set(f"VERIFIED FIX: {result.verified_fix.description} — click Apply Fix to update real instance")
                        self.btn_apply.configure(state="normal")
                    # update problems view to show verified
                    # show result dialog
                    box=tk.Toplevel(self)
                    box.title("Verified fix found")
                    box.geometry("520x360")
                    box.configure(bg=CARD)
                    box.transient(self); box.grab_set()
                    tk.Label(box, text="VERIFIED FIX FOUND", bg=CARD, fg=OK, font=("Segoe UI",14,"bold")).pack(pady=16)
                    tk.Label(box, text=result.verified_fix.description, bg=CARD, fg=TEXT, font=("Segoe UI",11)).pack()
                    tk.Label(box, text="Changes:", bg=CARD, fg=MUTED, font=("Segoe UI",9,"bold")).pack(pady=(12,4))
                    for ch in result.verified_fix.changes:
                        tk.Label(box, text=str(ch), bg=CARD, fg=TEXT, font=("Consolas",9)).pack()
                    tk.Label(box, text="Test: PASSED — Minecraft successfully reached expected startup state.", bg=CARD, fg=OK, font=("Segoe UI",9)).pack(pady=10)
                    btns2=tk.Frame(box, bg=CARD)
                    btns2.pack(pady=12)
                    tk.Button(btns2, text="Apply Fix", bg=ACCENT, fg="white", bd=0, padx=16, pady=6, command=lambda: (box.destroy(), self.do_apply())).pack(side="left", padx=6)
                    tk.Button(btns2, text="Cancel", bg=BG, fg=TEXT, bd=0, padx=16, pady=6, command=box.destroy).pack(side="left", padx=6)
                    # attempts summary
                    tk.Label(box, text=f"Attempts: {len(result.attempts)}", bg=CARD, fg=MUTED, font=("Segoe UI",8)).pack()
                    for a in result.attempts:
                        tk.Label(box, text=f"#{a.index} {a.candidate.description} -> {'PASS' if a.success else 'FAIL'}", bg=CARD, fg=OK if a.success else ERROR, font=("Segoe UI",8)).pack()
                else:
                    self.verified=None
                    self.status_var.set("Unable to automatically repair this instance.")
                    tk.messagebox.showinfo("Repair result", f"Unable to automatically repair this instance.\nAttempts: {len(result.attempts)}\nNo tested candidate successfully started Minecraft.")
                    # show attempts
                    for a in result.attempts:
                        append(f"#{a.index} {a.candidate.id} FAILED: {a.reason}")
            self.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def do_apply(self):
        if not self.verified:
            messagebox.showwarning("No verified fix", "No verified fix to apply. Run Repair first.")
            return
        if not messagebox.askyesno("Apply fix", f"Apply verified fix?\n\n{self.verified.description}\n\nA backup will be created."):
            return
        try:
            self.backup_path=backup_mod.create_backup(self.instance_path)
            backup_mod.apply_verified_fix(self.instance_path, self.verified, self.test_env, provider=self.provider)
            self.status_var.set(f"Fix applied. Backup at {self.backup_path.name}")
            self.btn_undo.configure(state="normal")
            self.btn_apply.configure(state="disabled")
            messagebox.showinfo("Fix applied", f"Fix applied:\n{self.verified.description}\n\nBackup: {self.backup_path}\n\n[Undo] available to rollback.")
            self.do_analyze()
        except Exception as e:
            messagebox.showerror("Apply failed", str(e))

    def do_undo(self):
        if not self.backup_path or not self.backup_path.exists():
            messagebox.showwarning("No backup", "No backup found to undo.")
            return
        if not messagebox.askyesno("Undo", f"Restore backup {self.backup_path.name}?"):
            return
        try:
            backup_mod.rollback(self.instance_path, self.backup_path)
            self.status_var.set("Rollback complete.")
            self.btn_undo.configure(state="disabled")
            messagebox.showinfo("Rollback", "Instance restored from backup.")
            self.do_analyze()
        except Exception as e:
            messagebox.showerror("Rollback failed", str(e))

def main():
    app=App()
    app.mainloop()

if __name__=="__main__":
    main()
