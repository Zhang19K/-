from __future__ import annotations

import csv
import os
import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, messagebox, scrolledtext, ttk
import tkinter as tk

from financial_report_system.pipeline import run_pipeline


WINDOW_BG = "#f4efe6"
PANEL_BG = "#fffaf2"
ACCENT = "#1f5f5b"
ACCENT_SOFT = "#dfeee8"
TEXT = "#1d2a2a"
MUTED = "#5c6a6a"
BORDER = "#d8d0c2"
WARN = "#b85c38"


@dataclass
class RunMessage:
    kind: str
    payload: object


class FinanceReportApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("财务报告识别系统")
        self.geometry("1160x760")
        self.minsize(1020, 680)
        self.configure(bg=WINDOW_BG)

        self.queue: Queue[RunMessage] = Queue()
        self.current_output_dir: Path | None = None

        self.input_dir_var = tk.StringVar()
        self.output_root_var = tk.StringVar()
        self.config_path_var = tk.StringVar()
        self.tesseract_cmd_var = tk.StringVar()
        self.input_mode_var = tk.StringVar(value="txt")
        self.status_var = tk.StringVar(value="等待开始")
        self.output_dir_var = tk.StringVar(value="-")
        self.last_mode_var = tk.StringVar(value="-")
        self.recent_details_var = tk.StringVar(value="-")
        self.recent_summary_var = tk.StringVar(value="-")
        self.recent_errors_var = tk.StringVar(value="-")
        self.scanned_files_var = tk.StringVar(value="0")
        self.success_records_var = tk.StringVar(value="0")
        self.failed_records_var = tk.StringVar(value="0")
        self.duplicate_records_var = tk.StringVar(value="0")

        self._configure_style()
        self._build_layout()
        self._bind_events()
        self._update_mode_hint()
        self.after(120, self._poll_queue)

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("App.TFrame", background=WINDOW_BG)
        style.configure("Panel.TFrame", background=PANEL_BG, relief="flat")
        style.configure("Header.TLabel", background=WINDOW_BG, foreground=TEXT, font=("Microsoft YaHei UI", 22, "bold"))
        style.configure("Sub.TLabel", background=WINDOW_BG, foreground=MUTED, font=("Microsoft YaHei UI", 10))
        style.configure("PanelTitle.TLabel", background=PANEL_BG, foreground=TEXT, font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("Field.TLabel", background=PANEL_BG, foreground=TEXT, font=("Microsoft YaHei UI", 10))
        style.configure("Hint.TLabel", background=PANEL_BG, foreground=MUTED, font=("Microsoft YaHei UI", 9))
        style.configure("StatsValue.TLabel", background=ACCENT_SOFT, foreground=ACCENT, font=("Microsoft YaHei UI", 16, "bold"))
        style.configure("StatsName.TLabel", background=ACCENT_SOFT, foreground=MUTED, font=("Microsoft YaHei UI", 9))

        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="white",
            borderwidth=0,
            focusthickness=3,
            focuscolor=ACCENT,
            padding=(12, 8),
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.map("Primary.TButton", background=[("active", "#174946"), ("disabled", "#98b7b1")])

        style.configure(
            "Secondary.TButton",
            background="#efe6d8",
            foreground=TEXT,
            borderwidth=0,
            padding=(10, 7),
            font=("Microsoft YaHei UI", 9),
        )
        style.map("Secondary.TButton", background=[("active", "#e5d8c5")])

        style.configure(
            "Soft.TRadiobutton",
            background=PANEL_BG,
            foreground=TEXT,
            font=("Microsoft YaHei UI", 10),
        )

        style.configure(
            "App.TEntry",
            fieldbackground="white",
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=6,
        )

    def _build_layout(self) -> None:
        root = ttk.Frame(self, style="App.TFrame", padding=20)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=4)
        root.columnconfigure(1, weight=3)
        root.rowconfigure(1, weight=1)

        header = ttk.Frame(root, style="App.TFrame")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 18))
        ttk.Label(header, text="财务报告识别系统", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="统一处理 txt 文本账单与票据截图，自动提取明细、分类汇总并导出结果。",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(6, 0))
        self._create_capability_chips(header)

        left = ttk.Frame(root, style="Panel.TFrame", padding=18)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        left.columnconfigure(1, weight=1)
        left.rowconfigure(8, weight=1)

        right = ttk.Frame(root, style="Panel.TFrame", padding=18)
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(4, weight=1)

        self._create_finance_banner(right)

        ttk.Label(left, text="运行配置", style="PanelTitle.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.mode_hint_label = ttk.Label(left, text="", style="Hint.TLabel")
        self.mode_hint_label.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 14))

        self._add_mode_selector(left, start_row=2)
        row = 4
        row = self._add_path_row(left, row, "输入目录", self.input_dir_var, self._choose_input_dir, directory=True)
        row = self._add_path_row(left, row, "输出目录", self.output_root_var, self._choose_output_root, directory=True, optional=True)
        row = self._add_path_row(left, row, "规则配置", self.config_path_var, self._choose_config_file, filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")], optional=True)
        row = self._add_path_row(left, row, "Tesseract", self.tesseract_cmd_var, self._choose_tesseract, filetypes=[("可执行文件", "tesseract.exe"), ("所有文件", "*.*")], optional=True)

        actions = ttk.Frame(left, style="Panel.TFrame")
        actions.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(8, 10))
        actions.columnconfigure(0, weight=0)
        actions.columnconfigure(1, weight=0)
        actions.columnconfigure(2, weight=1)

        self.run_button = ttk.Button(actions, text="开始识别", style="Primary.TButton", command=self._start_run)
        self.run_button.grid(row=0, column=0, sticky="w")
        ttk.Button(actions, text="清空日志", style="Secondary.TButton", command=self._clear_log).grid(row=0, column=1, sticky="w", padx=(10, 0))
        ttk.Button(actions, text="打开结果目录", style="Secondary.TButton", command=self._open_output_dir).grid(row=0, column=2, sticky="e")

        ttk.Label(left, text="运行日志", style="PanelTitle.TLabel").grid(row=row + 1, column=0, columnspan=3, sticky="w", pady=(12, 8))
        self.log_text = scrolledtext.ScrolledText(
            left,
            wrap="word",
            height=18,
            bg="#fffdf9",
            fg=TEXT,
            bd=1,
            relief="solid",
            font=("Consolas", 10),
            insertbackground=TEXT,
        )
        self.log_text.grid(row=row + 2, column=0, columnspan=3, sticky="nsew")
        left.rowconfigure(row + 2, weight=1)

        ttk.Label(right, text="本次结果", style="PanelTitle.TLabel").grid(row=1, column=0, sticky="w", pady=(16, 0))
        stats_grid = ttk.Frame(right, style="Panel.TFrame")
        stats_grid.grid(row=2, column=0, sticky="new", pady=(10, 14))
        for idx in range(2):
            stats_grid.columnconfigure(idx, weight=1)

        self._create_stat_card(stats_grid, 0, 0, "扫描文件", self.scanned_files_var)
        self._create_stat_card(stats_grid, 0, 1, "成功记录", self.success_records_var)
        self._create_stat_card(stats_grid, 1, 0, "失败记录", self.failed_records_var)
        self._create_stat_card(stats_grid, 1, 1, "疑似重复", self.duplicate_records_var)

        result_box = ttk.Frame(right, style="Panel.TFrame")
        result_box.grid(row=3, column=0, sticky="new")
        result_box.columnconfigure(0, weight=1)

        ttk.Label(result_box, text="最近一次识别结果", style="PanelTitle.TLabel").grid(row=0, column=0, sticky="w")
        self._create_recent_result_panel(result_box)

        ttk.Label(result_box, text="输出目录", style="PanelTitle.TLabel").grid(row=2, column=0, sticky="w", pady=(16, 0))
        output_label = tk.Label(
            result_box,
            textvariable=self.output_dir_var,
            bg=PANEL_BG,
            fg=ACCENT,
            font=("Consolas", 10),
            justify="left",
            anchor="w",
            wraplength=360,
        )
        output_label.grid(row=3, column=0, sticky="ew", pady=(8, 14))

        ttk.Label(result_box, text="状态", style="PanelTitle.TLabel").grid(row=4, column=0, sticky="w")
        self.status_label = tk.Label(
            result_box,
            textvariable=self.status_var,
            bg=ACCENT_SOFT,
            fg=ACCENT,
            font=("Microsoft YaHei UI", 10, "bold"),
            justify="left",
            anchor="w",
            padx=12,
            pady=12,
            wraplength=360,
        )
        self.status_label.grid(row=5, column=0, sticky="ew", pady=(8, 18))

        tips = tk.Label(
            result_box,
            text=(
                "建议：\n"
                "1. 文本模式用于批量 txt 账单。\n"
                "2. 图片模式用于票据截图，需先安装 Tesseract 与 chi_sim。\n"
                "3. 识别完成后可直接打开结果目录查看 CSV / Excel。"
            ),
            bg="#f8f2e7",
            fg=MUTED,
            justify="left",
            anchor="nw",
            padx=14,
            pady=14,
            font=("Microsoft YaHei UI", 9),
        )
        tips.grid(row=6, column=0, sticky="nsew")

        self._create_preview_panel(right)

    def _create_capability_chips(self, parent: ttk.Frame) -> None:
        chips = ttk.Frame(parent, style="App.TFrame")
        chips.pack(anchor="w", pady=(10, 0))
        for text in ("票据 OCR", "日汇总报表", "Excel / CSV 导出"):
            chip = tk.Label(
                chips,
                text=text,
                bg="#efe4d2",
                fg=ACCENT,
                padx=10,
                pady=5,
                font=("Microsoft YaHei UI", 9, "bold"),
            )
            chip.pack(side="left", padx=(0, 10))

    def _create_finance_banner(self, parent: ttk.Frame) -> None:
        banner = tk.Canvas(
            parent,
            height=220,
            bg="#173f43",
            bd=0,
            highlightthickness=0,
            relief="flat",
        )
        banner.grid(row=0, column=0, sticky="ew")
        banner.bind("<Configure>", self._draw_finance_banner)
        self.banner_canvas = banner

    def _create_recent_result_panel(self, parent: ttk.Frame) -> None:
        panel = tk.Frame(parent, bg="#f8f2e7", highlightbackground="#e3d8c9", highlightthickness=1, padx=14, pady=12)
        panel.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        panel.grid_columnconfigure(0, weight=1)

        self._create_recent_line(panel, 0, "模式", self.last_mode_var)
        self._create_recent_line(panel, 1, "明细文件", self.recent_details_var)
        self._create_recent_line(panel, 2, "汇总文件", self.recent_summary_var)
        self._create_recent_line(panel, 3, "异常文件", self.recent_errors_var)

        buttons = ttk.Frame(panel, style="Panel.TFrame")
        buttons.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(buttons, text="打开明细", style="Secondary.TButton", command=lambda: self._open_recent_file("details")).pack(side="left")
        ttk.Button(buttons, text="打开汇总", style="Secondary.TButton", command=lambda: self._open_recent_file("summary")).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="打开异常", style="Secondary.TButton", command=lambda: self._open_recent_file("errors")).pack(side="left", padx=(8, 0))

    def _create_recent_line(self, parent: tk.Frame, row: int, label: str, variable: tk.StringVar) -> None:
        line = tk.Frame(parent, bg="#f8f2e7")
        line.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        line.grid_columnconfigure(1, weight=1)
        tk.Label(line, text=label, bg="#f8f2e7", fg=MUTED, font=("Microsoft YaHei UI", 9, "bold"), width=8, anchor="w").grid(row=0, column=0, sticky="w")
        tk.Label(line, textvariable=variable, bg="#f8f2e7", fg=TEXT, font=("Consolas", 9), anchor="w", justify="left", wraplength=280).grid(row=0, column=1, sticky="ew")

    def _create_preview_panel(self, parent: ttk.Frame) -> None:
        preview = ttk.Frame(parent, style="Panel.TFrame")
        preview.grid(row=4, column=0, sticky="nsew", pady=(14, 0))
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(1, weight=1)

        header = ttk.Frame(preview, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="结果表格预览", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(header, text="显示最近一次识别结果的前几行，便于快速核对。", style="Hint.TLabel").pack(anchor="w", pady=(4, 10))

        notebook = ttk.Notebook(preview)
        notebook.grid(row=1, column=0, sticky="nsew")

        summary_tab = ttk.Frame(notebook, style="Panel.TFrame", padding=8)
        details_tab = ttk.Frame(notebook, style="Panel.TFrame", padding=8)
        notebook.add(summary_tab, text="汇总预览")
        notebook.add(details_tab, text="明细预览")

        self.summary_tree = self._create_preview_tree(summary_tab)
        self.details_tree = self._create_preview_tree(details_tab)

    def _create_preview_tree(self, parent: ttk.Frame) -> ttk.Treeview:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        container = ttk.Frame(parent, style="Panel.TFrame")
        container.grid(row=0, column=0, sticky="nsew")
        container.columnconfigure(0, weight=1)
        container.rowconfigure(0, weight=1)

        tree = ttk.Treeview(container, show="headings", height=9)
        tree.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
        xscroll.grid(row=1, column=0, sticky="ew")
        tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        return tree

    def _draw_finance_banner(self, event) -> None:
        canvas = event.widget
        width = max(event.width, 360)
        height = max(event.height, 220)
        canvas.delete("all")

        canvas.create_rectangle(0, 0, width, height, fill="#173f43", outline="")
        canvas.create_oval(width - 160, -40, width + 90, 160, fill="#215a57", outline="")
        canvas.create_oval(width - 60, 100, width + 130, 280, fill="#2a6f68", outline="")
        canvas.create_oval(-40, height - 60, 140, height + 90, fill="#d1e5dc", outline="")

        canvas.create_text(26, 28, text="财务工作台", anchor="nw", fill="#f8f4ea", font=("Microsoft YaHei UI", 20, "bold"))
        canvas.create_text(
            26,
            64,
            text="让票据识别、分类汇总和报表导出\n在一个界面里完成。",
            anchor="nw",
            fill="#cde2da",
            font=("Microsoft YaHei UI", 10),
        )

        self._draw_chart_cluster(canvas, width, height)
        self._draw_report_sheet(canvas, width, height)

    def _draw_chart_cluster(self, canvas: tk.Canvas, width: int, height: int) -> None:
        chart_x = 30
        chart_y = 130
        bars = [36, 58, 84, 66]
        colors = ["#d8efe4", "#f1c87b", "#81c4b4", "#f0efe8"]
        for idx, bar_height in enumerate(bars):
            x0 = chart_x + idx * 24
            y0 = chart_y + 70 - bar_height
            x1 = x0 + 14
            y1 = chart_y + 70
            canvas.create_rectangle(x0, y0, x1, y1, fill=colors[idx], outline="")

        points = [
            chart_x - 2,
            chart_y + 42,
            chart_x + 28,
            chart_y + 28,
            chart_x + 52,
            chart_y + 34,
            chart_x + 76,
            chart_y + 18,
            chart_x + 100,
            chart_y + 6,
        ]
        canvas.create_line(points, fill="#f8f4ea", width=3, smooth=True)
        for i in range(0, len(points), 2):
            canvas.create_oval(points[i] - 3, points[i + 1] - 3, points[i] + 3, points[i + 1] + 3, fill="#f8f4ea", outline="")

        canvas.create_text(chart_x, chart_y + 82, text="月度趋势", anchor="nw", fill="#d6ebe3", font=("Microsoft YaHei UI", 9, "bold"))
        canvas.create_text(chart_x, chart_y + 100, text="收入 / 支出 / 净额", anchor="nw", fill="#a8cbc1", font=("Microsoft YaHei UI", 8))

    def _draw_report_sheet(self, canvas: tk.Canvas, width: int, height: int) -> None:
        sheet_x = width - 205
        sheet_y = 26
        sheet_w = 165
        sheet_h = 166
        canvas.create_rectangle(sheet_x, sheet_y, sheet_x + sheet_w, sheet_y + sheet_h, fill="#fffaf2", outline="")
        canvas.create_rectangle(sheet_x, sheet_y, sheet_x + sheet_w, sheet_y + 26, fill="#e4f0ea", outline="")
        canvas.create_text(sheet_x + 12, sheet_y + 7, text="财务日报", anchor="nw", fill=ACCENT, font=("Microsoft YaHei UI", 10, "bold"))

        row_y = sheet_y + 42
        for idx, label in enumerate(("日期", "项目", "金额", "分类", "状态")):
            canvas.create_text(sheet_x + 12, row_y + idx * 22, text=label, anchor="nw", fill=MUTED, font=("Microsoft YaHei UI", 8))
            canvas.create_line(sheet_x + 56, row_y + 8 + idx * 22, sheet_x + 145, row_y + 8 + idx * 22, fill="#d3ded8", width=2)

        canvas.create_text(sheet_x + 115, sheet_y + 138, text="¥", anchor="center", fill="#dbe8e2", font=("Georgia", 34, "bold"))
        canvas.create_rectangle(sheet_x + 104, sheet_y + 116, sheet_x + 145, sheet_y + 152, outline="#dbe8e2", width=1)

    def _add_mode_selector(self, parent: ttk.Frame, start_row: int) -> None:
        ttk.Label(parent, text="输入模式", style="Field.TLabel").grid(row=start_row, column=0, sticky="w", pady=(0, 8))
        mode_frame = ttk.Frame(parent, style="Panel.TFrame")
        mode_frame.grid(row=start_row + 1, column=0, columnspan=3, sticky="w", pady=(0, 14))
        ttk.Radiobutton(mode_frame, text="文本模式", value="txt", variable=self.input_mode_var, style="Soft.TRadiobutton").pack(side="left")
        ttk.Radiobutton(mode_frame, text="图片模式", value="image", variable=self.input_mode_var, style="Soft.TRadiobutton").pack(side="left", padx=(16, 0))

    def _add_path_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        browse_command,
        *,
        directory: bool = False,
        filetypes: list[tuple[str, str]] | None = None,
        optional: bool = False,
    ) -> int:
        label_text = f"{label}{'（可选）' if optional else ''}"
        ttk.Label(parent, text=label_text, style="Field.TLabel").grid(row=row, column=0, sticky="w", pady=(0, 6))
        entry = ttk.Entry(parent, textvariable=variable, style="App.TEntry")
        entry.grid(row=row + 1, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        ttk.Button(parent, text="浏览", style="Secondary.TButton", command=browse_command).grid(row=row + 1, column=2, sticky="e", padx=(10, 0), pady=(0, 12))
        parent.columnconfigure(1, weight=1)
        return row + 2

    def _create_stat_card(self, parent: ttk.Frame, row: int, column: int, name: str, value_var: tk.StringVar) -> None:
        card = tk.Frame(parent, bg=ACCENT_SOFT, highlightbackground="#c7ddd5", highlightthickness=1, padx=14, pady=14)
        card.grid(row=row, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 0), pady=(0 if row == 0 else 8, 8 if row == 0 else 0))
        tk.Label(card, textvariable=value_var, bg=ACCENT_SOFT, fg=ACCENT, font=("Microsoft YaHei UI", 18, "bold")).pack(anchor="w")
        tk.Label(card, text=name, bg=ACCENT_SOFT, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(6, 0))

    def _bind_events(self) -> None:
        self.input_mode_var.trace_add("write", lambda *_: self._update_mode_hint())

    def _update_mode_hint(self) -> None:
        mode = self.input_mode_var.get()
        if mode == "image":
            self.mode_hint_label.configure(text="图片模式会扫描截图图片，并调用 Tesseract OCR 识别票据内容。")
        else:
            self.mode_hint_label.configure(text="文本模式会递归扫描目录下的 txt 文件，自动识别账单明细与票据块。")

    def _choose_input_dir(self) -> None:
        path = filedialog.askdirectory(title="选择输入目录")
        if path:
            self.input_dir_var.set(path)

    def _choose_output_root(self) -> None:
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            self.output_root_var.set(path)

    def _choose_config_file(self) -> None:
        path = filedialog.askopenfilename(title="选择规则配置", filetypes=[("JSON 文件", "*.json"), ("所有文件", "*.*")])
        if path:
            self.config_path_var.set(path)

    def _choose_tesseract(self) -> None:
        path = filedialog.askopenfilename(title="选择 tesseract.exe", filetypes=[("可执行文件", "tesseract.exe"), ("所有文件", "*.*")])
        if path:
            self.tesseract_cmd_var.set(path)

    def _start_run(self) -> None:
        input_dir = self.input_dir_var.get().strip()
        if not input_dir:
            messagebox.showwarning("缺少输入目录", "请先选择要扫描的输入目录。")
            return

        input_path = Path(input_dir)
        if not input_path.exists() or not input_path.is_dir():
            messagebox.showwarning("输入目录无效", "你选择的输入目录不存在，或者不是文件夹。")
            return

        self.run_button.state(["disabled"])
        self.status_var.set("正在运行，请稍候…")
        self._append_log("开始识别任务")
        self._append_log(f"输入目录: {input_dir}")
        self._append_log(f"输入模式: {self.input_mode_var.get()}")

        worker = threading.Thread(target=self._run_pipeline_worker, daemon=True)
        worker.start()

    def _run_pipeline_worker(self) -> None:
        try:
            result = run_pipeline(
                input_dir=Path(self.input_dir_var.get().strip()),
                output_root=Path(self.output_root_var.get().strip()) if self.output_root_var.get().strip() else None,
                config_path=Path(self.config_path_var.get().strip()) if self.config_path_var.get().strip() else None,
                input_mode=self.input_mode_var.get(),
                tesseract_cmd=self.tesseract_cmd_var.get().strip() or None,
            )
            self.queue.put(RunMessage("success", result))
        except Exception as error:  # noqa: BLE001
            self.queue.put(RunMessage("error", f"{error}\n\n{traceback.format_exc()}"))

    def _poll_queue(self) -> None:
        try:
            while True:
                message = self.queue.get_nowait()
                if message.kind == "success":
                    self._handle_success(message.payload)
                elif message.kind == "error":
                    self._handle_error(str(message.payload))
        except Empty:
            pass
        finally:
            self.after(120, self._poll_queue)

    def _handle_success(self, result) -> None:
        self.run_button.state(["!disabled"])
        self.current_output_dir = result.output_dir
        self.output_dir_var.set(str(result.output_dir))
        self.last_mode_var.set("图片模式" if self.input_mode_var.get() == "image" else "文本模式")
        self.scanned_files_var.set(str(result.scanned_files))
        self.success_records_var.set(str(result.success_records))
        self.failed_records_var.set(str(result.failed_records))
        self.duplicate_records_var.set(str(result.duplicate_records))
        self.recent_details_var.set("bill_details.csv")
        self.recent_summary_var.set("daily_summary.csv")
        self.recent_errors_var.set("parse_errors.csv")
        self.status_var.set("识别完成，可以直接打开结果目录查看导出文件。")
        self._populate_preview_tables(result.output_dir)
        self._append_log("识别完成")
        self._append_log(f"输出目录: {result.output_dir}")
        self._append_log(f"扫描文件数: {result.scanned_files}")
        self._append_log(f"成功记录数: {result.success_records}")
        self._append_log(f"失败记录数: {result.failed_records}")
        self._append_log(f"疑似重复数: {result.duplicate_records}")

    def _handle_error(self, error_text: str) -> None:
        self.run_button.state(["!disabled"])
        self.status_var.set("运行失败，请查看日志中的错误信息。")
        self._append_log("识别失败")
        self._append_log(error_text)
        messagebox.showerror("运行失败", error_text.split("\n\n", 1)[0])

    def _append_log(self, text: str) -> None:
        self.log_text.insert("end", f"{text}\n")
        self.log_text.see("end")

    def _clear_log(self) -> None:
        self.log_text.delete("1.0", "end")

    def _open_output_dir(self) -> None:
        if not self.current_output_dir or not self.current_output_dir.exists():
            messagebox.showinfo("暂无结果", "还没有可打开的结果目录，请先运行一次识别。")
            return
        os.startfile(self.current_output_dir)  # type: ignore[attr-defined]

    def _open_recent_file(self, file_kind: str) -> None:
        if not self.current_output_dir or not self.current_output_dir.exists():
            messagebox.showinfo("暂无结果", "还没有最近一次识别结果。")
            return

        file_map = {
            "details": self.current_output_dir / "bill_details.csv",
            "summary": self.current_output_dir / "daily_summary.csv",
            "errors": self.current_output_dir / "parse_errors.csv",
        }
        target = file_map[file_kind]
        if not target.exists():
            messagebox.showinfo("文件不存在", f"没有找到文件：{target.name}")
            return
        os.startfile(target)  # type: ignore[attr-defined]

    def _populate_preview_tables(self, output_dir: Path) -> None:
        self._load_csv_into_tree(output_dir / "daily_summary.csv", self.summary_tree, max_rows=8)
        self._load_csv_into_tree(output_dir / "bill_details.csv", self.details_tree, max_rows=8)

    def _load_csv_into_tree(self, file_path: Path, tree: ttk.Treeview, max_rows: int = 8) -> None:
        for item in tree.get_children():
            tree.delete(item)
        tree["columns"] = ()

        if not file_path.exists():
            return

        with file_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            rows = list(reader)

        if not rows:
            return

        headers = rows[0]
        tree["columns"] = headers
        for header in headers:
            tree.heading(header, text=header)
            width = 110 if len(header) < 8 else 160
            tree.column(header, width=width, stretch=True, anchor="w")

        for row in rows[1 : max_rows + 1]:
            values = [self._truncate_cell(value) for value in row]
            tree.insert("", "end", values=values)

    def _truncate_cell(self, value: str, limit: int = 36) -> str:
        if len(value) <= limit:
            return value
        return f"{value[:limit]}..."


def launch_gui() -> None:
    app = FinanceReportApp()
    app.mainloop()
