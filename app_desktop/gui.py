"""EngineLog Automator desktop GUI (Tkinter). Processing runs on a worker thread; the UI polls a queue."""
import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from tkinter import END, StringVar, Tk, filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logtool import DEFAULT_CONFIG, load_config, pipeline, report  # noqa: E402
from logtool.ingest import list_logs  # noqa: E402


def open_file(path):
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class App:
    def __init__(self, root: Tk):
        self.root, self.q = root, queue.Queue()
        root.title("EngineLog Automator")
        root.minsize(640, 420)
        self.inp, self.cfg, self.out = StringVar(), StringVar(value=str(DEFAULT_CONFIG)), StringVar()
        frm = ttk.Frame(root, padding=10)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)
        rows = [("Input folder", self.inp, self.pick_dir(self.inp)),
                ("Config file", self.cfg, self.pick_cfg),
                ("Output folder", self.out, self.pick_dir(self.out))]
        for r, (label, var, cmd) in enumerate(rows):
            ttk.Label(frm, text=label).grid(row=r, column=0, sticky="w", pady=3)
            ttk.Entry(frm, textvariable=var).grid(row=r, column=1, sticky="ew", padx=5)
            ttk.Button(frm, text="Browse...", command=cmd).grid(row=r, column=2)
        self.run_btn = ttk.Button(frm, text="Run", command=self.start)
        self.run_btn.grid(row=3, column=0, columnspan=3, pady=8, sticky="ew")
        self.bar = ttk.Progressbar(frm, maximum=1.0)
        self.bar.grid(row=4, column=0, columnspan=3, sticky="ew")
        self.log = ScrolledText(frm, height=14, state="disabled")
        self.log.grid(row=5, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        frm.rowconfigure(5, weight=1)

    def pick_dir(self, var):
        return lambda: var.set(filedialog.askdirectory() or var.get())

    def pick_cfg(self):
        self.cfg.set(filedialog.askopenfilename(filetypes=[("YAML", "*.yaml *.yml")]) or self.cfg.get())

    def write(self, msg):
        self.log.configure(state="normal")
        self.log.insert(END, msg + "\n")
        self.log.see(END)
        self.log.configure(state="disabled")

    def start(self):
        inp, out = Path(self.inp.get()), Path(self.out.get() or self.inp.get())
        if not inp.is_dir():
            messagebox.showerror("EngineLog Automator", "Choose an input folder.")
            return
        files = list_logs(inp)
        if not files:
            messagebox.showerror("EngineLog Automator", f"No .csv files in {inp}")
            return
        self.run_btn.configure(state="disabled")
        self.bar["value"] = 0
        threading.Thread(target=self.work, args=(files, Path(self.cfg.get()), out), daemon=True).start()
        self.root.after(100, self.poll)

    def work(self, files, cfg_path, out):  # worker thread: never touches Tk widgets
        try:
            cfg = load_config(cfg_path)
            res = pipeline.run(files, cfg, progress=lambda f, m: self.q.put(("progress", f * 0.8, m)))
            out.mkdir(parents=True, exist_ok=True)
            self.q.put(("progress", 0.85, "Writing Excel report"))
            report.excel_report(res, out / "enginelog_report.xlsx")
            self.q.put(("progress", 0.95, "Writing PDF report"))
            report.pdf_report(res, out / "enginelog_report.pdf")
            self.q.put(("done", out / "enginelog_report.xlsx",
                        f"{len(files)} files, {len(res.events)} events -> {out}"))
        except Exception:
            self.q.put(("error", traceback.format_exc()))

    def poll(self):
        try:
            while True:
                kind, *rest = self.q.get_nowait()
                if kind == "progress":
                    self.bar["value"] = rest[0]
                    self.write(rest[1])
                    continue
                self.run_btn.configure(state="normal")
                if kind == "done":
                    self.bar["value"] = 1.0
                    self.write(rest[1])
                    open_file(rest[0])
                else:
                    self.write(rest[0])
                    messagebox.showerror("EngineLog Automator", rest[0].strip().splitlines()[-1])
                return
        except queue.Empty:
            self.root.after(100, self.poll)


def main():
    root = Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
