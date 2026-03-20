"""
WDH to Excel/CSV Converter - GUI
Browse for WDH files or folders and convert them to Excel or CSV.
"""

import threading
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path

from wdh_converter import convert_file, find_wdh_files


class ConverterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("WDH to Excel/CSV Converter")
        self.root.resizable(True, True)
        self.root.minsize(600, 450)

        self.files = []

        self._build_ui()

    def _build_ui(self):
        # --- Top: Browse controls ---
        browse_frame = ttk.LabelFrame(self.root, text="Input", padding=10)
        browse_frame.pack(fill="x", padx=10, pady=(10, 5))

        btn_row = ttk.Frame(browse_frame)
        btn_row.pack(fill="x")

        ttk.Button(btn_row, text="Browse Files", command=self._browse_files).pack(side="left", padx=(0, 5))
        ttk.Button(btn_row, text="Browse Folder", command=self._browse_folder).pack(side="left", padx=(0, 5))
        ttk.Button(btn_row, text="Clear", command=self._clear_files).pack(side="left")

        self.recursive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(btn_row, text="Include subfolders", variable=self.recursive_var).pack(side="right")

        self.file_count_label = ttk.Label(browse_frame, text="No files selected")
        self.file_count_label.pack(anchor="w", pady=(5, 0))

        # --- File list ---
        list_frame = ttk.LabelFrame(self.root, text="Files", padding=5)
        list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        columns = ("file", "folder", "status")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=10)
        self.tree.heading("file", text="File")
        self.tree.heading("folder", text="Folder")
        self.tree.heading("status", text="Status")
        self.tree.column("file", width=150)
        self.tree.column("folder", width=300)
        self.tree.column("status", width=120)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # --- Output options ---
        options_frame = ttk.LabelFrame(self.root, text="Output", padding=10)
        options_frame.pack(fill="x", padx=10, pady=5)

        fmt_row = ttk.Frame(options_frame)
        fmt_row.pack(fill="x")

        ttk.Label(fmt_row, text="Format:").pack(side="left", padx=(0, 5))
        self.format_var = tk.StringVar(value="excel")
        ttk.Radiobutton(fmt_row, text="Excel (.xlsx)", variable=self.format_var, value="excel").pack(side="left", padx=(0, 10))
        ttk.Radiobutton(fmt_row, text="CSV (.csv)", variable=self.format_var, value="csv").pack(side="left")

        out_row = ttk.Frame(options_frame)
        out_row.pack(fill="x", pady=(5, 0))

        self.output_var = tk.StringVar(value="same")
        ttk.Radiobutton(out_row, text="Same folder as input", variable=self.output_var, value="same",
                         command=self._toggle_output).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(out_row, text="Custom folder:", variable=self.output_var, value="custom",
                         command=self._toggle_output).pack(side="left")

        self.output_entry = ttk.Entry(out_row, state="disabled")
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(5, 5))
        self.output_browse_btn = ttk.Button(out_row, text="...", width=3, command=self._browse_output, state="disabled")
        self.output_browse_btn.pack(side="left")

        # --- Convert button + progress ---
        bottom_frame = ttk.Frame(self.root, padding=10)
        bottom_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.progress = ttk.Progressbar(bottom_frame, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 5))

        self.status_label = ttk.Label(bottom_frame, text="Ready")
        self.status_label.pack(side="left")

        self.convert_btn = ttk.Button(bottom_frame, text="Convert", command=self._start_convert)
        self.convert_btn.pack(side="right")

    # --- Browse handlers ---

    def _browse_files(self):
        paths = filedialog.askopenfilenames(
            title="Select WDH/WDQ files",
            filetypes=[("WinDaq files", "*.WDH *.wdh *.WDQ *.wdq"), ("All files", "*.*")],
        )
        if paths:
            new_files = [Path(p) for p in paths]
            self._add_files(new_files)

    def _browse_folder(self):
        folder = filedialog.askdirectory(title="Select folder containing WDH files")
        if folder:
            found = find_wdh_files(folder, recursive=self.recursive_var.get())
            self._add_files(found)

    def _browse_output(self):
        folder = filedialog.askdirectory(title="Select output folder")
        if folder:
            self.output_entry.configure(state="normal")
            self.output_entry.delete(0, "end")
            self.output_entry.insert(0, folder)

    def _toggle_output(self):
        if self.output_var.get() == "custom":
            self.output_entry.configure(state="normal")
            self.output_browse_btn.configure(state="normal")
        else:
            self.output_entry.configure(state="disabled")
            self.output_browse_btn.configure(state="disabled")

    def _add_files(self, new_files):
        existing = {f.resolve() for f in self.files}
        for f in new_files:
            if f.resolve() not in existing:
                self.files.append(f)
                self.tree.insert("", "end", values=(f.name, str(f.parent), "Pending"))
        self.file_count_label.config(text=f"{len(self.files)} file(s) selected")

    def _clear_files(self):
        self.files.clear()
        self.tree.delete(*self.tree.get_children())
        self.file_count_label.config(text="No files selected")
        self.progress["value"] = 0
        self.status_label.config(text="Ready")

    # --- Conversion ---

    def _start_convert(self):
        if not self.files:
            self.status_label.config(text="No files to convert")
            return

        self.convert_btn.configure(state="disabled")
        self.progress["value"] = 0
        self.progress["maximum"] = len(self.files)

        # Reset statuses
        for item in self.tree.get_children():
            self.tree.set(item, "status", "Pending")

        fmt = self.format_var.get()
        ext = ".csv" if fmt == "csv" else ".xlsx"

        output_dir = None
        if self.output_var.get() == "custom":
            out_text = self.output_entry.get().strip()
            if out_text:
                output_dir = Path(out_text)

        # Run conversion in a background thread so UI stays responsive
        thread = threading.Thread(target=self._run_convert, args=(fmt, ext, output_dir), daemon=True)
        thread.start()

    def _run_convert(self, fmt, ext, output_dir):
        items = self.tree.get_children()
        success = 0
        errors = 0

        for i, (filepath, item_id) in enumerate(zip(self.files, items)):
            if output_dir:
                out_path = output_dir / filepath.with_suffix(ext).name
                out_path.parent.mkdir(parents=True, exist_ok=True)
            else:
                out_path = filepath.with_suffix(ext)

            try:
                meta = convert_file(filepath, out_path, fmt)
                info = f"{meta['n_channels']}ch, {meta['samples_per_channel']} samples"
                self.root.after(0, self.tree.set, item_id, "status", info)
                success += 1
            except Exception as e:
                self.root.after(0, self.tree.set, item_id, "status", f"ERROR: {e}")
                errors += 1

            self.root.after(0, self._update_progress, i + 1, success, errors)

        self.root.after(0, self._conversion_done, success, errors)

    def _update_progress(self, value, success, errors):
        self.progress["value"] = value
        self.status_label.config(text=f"Converting... {value}/{len(self.files)}")

    def _conversion_done(self, success, errors):
        self.status_label.config(text=f"Done: {success} converted, {errors} error(s)")
        self.convert_btn.configure(state="normal")


def main():
    root = tk.Tk()
    ConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
