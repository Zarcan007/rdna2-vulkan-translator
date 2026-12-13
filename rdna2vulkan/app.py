from __future__ import annotations

import queue
import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .translator import TranslationError, translate


_STAGE_SUFFIX = {"compute": "comp", "vertex": "vert", "fragment": "frag"}


class TranslatorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("RDNA 2 -> Vulkan shader workbench")
        self.root.minsize(680, 390)
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.input_dir = tk.StringVar()
        self.output_dir = tk.StringVar()
        self.stage = tk.StringVar(value="compute")
        self.compile_spirv = tk.BooleanVar(value=True)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="RDNA 2 assembly folder").grid(row=0, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.input_dir).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(frame, text="Browse...", command=self._choose_input).grid(row=0, column=2)

        ttk.Label(frame, text="Output folder").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Entry(frame, textvariable=self.output_dir).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Button(frame, text="Browse...", command=self._choose_output).grid(row=1, column=2)

        ttk.Label(frame, text="Shader stage").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Combobox(
            frame, textvariable=self.stage, values=("compute", "vertex", "fragment"),
            state="readonly", width=16,
        ).grid(row=2, column=1, sticky="w", padx=8)
        ttk.Checkbutton(
            frame, text="Compile SPIR-V with glslangValidator when available",
            variable=self.compile_spirv,
        ).grid(row=3, column=1, sticky="w", padx=8, pady=6)

        self.run_button = ttk.Button(frame, text="Translate folder", command=self._start)
        self.run_button.grid(row=4, column=1, sticky="w", padx=8, pady=10)
        self.status = tk.StringVar(value="Select an input folder containing .s or .asm files.")
        ttk.Label(frame, textvariable=self.status, wraplength=620).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(4, 10)
        )
        self.log = tk.Text(frame, height=10, wrap="word", state="disabled")
        self.log.grid(row=6, column=0, columnspan=3, sticky="nsew")
        frame.rowconfigure(6, weight=1)
        self.root.after(100, self._poll)

    def _choose_input(self) -> None:
        selected = filedialog.askdirectory(title="Choose assembly folder")
        if selected:
            self.input_dir.set(selected)
            if not self.output_dir.get():
                self.output_dir.set(str(Path(selected) / "vulkan-output"))

    def _choose_output(self) -> None:
        selected = filedialog.askdirectory(title="Choose output folder")
        if selected:
            self.output_dir.set(selected)

    def _start(self) -> None:
        source = Path(self.input_dir.get()).expanduser()
        output = Path(self.output_dir.get()).expanduser()
        if not source.is_dir():
            messagebox.showerror("Invalid input", "Choose an existing input folder.")
            return
        if not self.output_dir.get().strip():
            messagebox.showerror("Invalid output", "Choose an output folder.")
            return
        files = sorted(
            path for path in source.rglob("*")
            if path.is_file() and path.suffix.lower() in {".s", ".asm"}
        )
        if not files:
            messagebox.showinfo("No input files", "No .s or .asm files were found.")
            return
        self.run_button.configure(state="disabled")
        self.status.set(f"Translating {len(files)} file(s)...")
        threading.Thread(
            target=self._translate_folder,
            args=(source, output, files, self.stage.get(), self.compile_spirv.get()),
            daemon=True,
        ).start()

    def _translate_folder(
        self, source: Path, output: Path, files: list[Path], stage: str, compile_binary: bool
    ) -> None:
        compiler = shutil.which("glslangValidator") if compile_binary else None
        errors: list[str] = []
        successes = 0
        if compile_binary and not compiler:
            errors.append("glslangValidator not found; GLSL will be saved, SPIR-V will not be compiled.")
        for assembly_path in files:
            relative = assembly_path.relative_to(source)
            target = output / relative.parent / f"{relative.stem}.{_STAGE_SUFFIX[stage]}.glsl"
            try:
                result = translate(assembly_path.read_text(encoding="utf-8"), stage)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(result.source, encoding="utf-8")
                successes += 1
                if compiler:
                    binary = target.with_suffix(".spv")
                    completed = subprocess.run(
                        [compiler, "-V", "-S", _STAGE_SUFFIX[stage], str(target), "-o", str(binary)],
                        capture_output=True, text=True, timeout=60, check=False,
                    )
                    if completed.returncode:
                        errors.append(
                            f"{relative}: glslangValidator failed: "
                            f"{completed.stderr.strip() or completed.stdout.strip()}"
                        )
            except (OSError, UnicodeError, TranslationError, subprocess.TimeoutExpired) as exc:
                errors.append(f"{relative}: {exc}")

        report = output / "_translation_report.txt"
        try:
            output.mkdir(parents=True, exist_ok=True)
            report.write_text(
                f"Translated: {successes}/{len(files)}\n"
                f"Stage: {stage}\n"
                f"SPIR-V compiler: {compiler or 'not used'}\n\n"
                + ("\n".join(errors) if errors else "No errors.\n"),
                encoding="utf-8",
            )
        except OSError as exc:
            errors.append(f"Could not write translation report: {exc}")
            report = Path(f"(report unavailable: {exc})")
        self.messages.put(("done", (successes, len(files), errors, str(report))))

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "done":
                    successes, total, errors, report = payload
                    self.run_button.configure(state="normal")
                    self.status.set(
                        f"Saved {successes}/{total} GLSL shader(s). Report: {report}"
                    )
                    self.log.configure(state="normal")
                    self.log.delete("1.0", "end")
                    self.log.insert(
                        "end",
                        "\n".join(errors) if errors else "Completed without translation errors.",
                    )
                    self.log.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)


def main() -> None:
    root = tk.Tk()
    TranslatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
