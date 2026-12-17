import tkinter as tk
from tkinter import filedialog, ttk, scrolledtext, messagebox
import os
import threading
import queue
import multiprocessing
import sys

from raw_alchemy import config, metal, orchestrator, utils
from raw_alchemy.acceleration import AccelerationSettings, MODES
from raw_alchemy.orchestrator import SUPPORTED_RAW_EXTENSIONS
from raw_alchemy.preview import open_preview_window

class GuiApplication(tk.Frame):
    def __init__(self, master=None):
        super().__init__(master)
        self.master = master
        self.master.title("Raw Alchemy")
        self.master.geometry("1000x950")
        
        # --- Icon Setting ---
        try:
            if sys.platform.startswith('win'):
                icon_path = utils.resource_path("icon.ico")
                if os.path.exists(icon_path): self.master.iconbitmap(icon_path)
            else:
                icon_path = utils.resource_path("icon.png")
                if os.path.exists(icon_path):
                    icon_image = tk.PhotoImage(file=icon_path)
                    self.master.iconphoto(True, icon_image)
        except Exception as e:
            print(f"Icon load warning: {e}")

        self.pack(fill="both", expand=True)
        
        # --- Queues ---
        # gui_queue: 仅用于主线程读取，更新 UI
        self.gui_queue = queue.Queue()
        
        # 预览窗口引用
        self.preview_window = None
        
        self.acceleration = AccelerationSettings.load()
        self.create_widgets()
        
        # Start the GUI update loop
        self.master.after(100, self.process_gui_queue)

    def create_widgets(self):
        # --- Frame for IO ---
        io_frame = ttk.LabelFrame(self, text="Input / Output Source", padding=(10, 5))
        io_frame.pack(padx=10, pady=5, fill="x")

        # Input
        ttk.Label(io_frame, text="Input Path:").grid(row=0, column=0, sticky="w")
        self.input_path_var = tk.StringVar()
        ttk.Entry(io_frame, textvariable=self.input_path_var, width=60).grid(row=0, column=1, padx=5, sticky="ew")
        
        btn_f1 = ttk.Frame(io_frame)
        btn_f1.grid(row=0, column=2, padx=5)
        ttk.Button(btn_f1, text="File...", command=self.browse_input_file).pack(side="left")
        ttk.Button(btn_f1, text="Folder...", command=self.browse_input_folder).pack(side="left", padx=2)

        # Output
        ttk.Label(io_frame, text="Output Path:").grid(row=1, column=0, sticky="w")
        self.output_path_var = tk.StringVar()
        ttk.Entry(io_frame, textvariable=self.output_path_var, width=60).grid(row=1, column=1, padx=5, sticky="ew")

        btn_f2 = ttk.Frame(io_frame)
        btn_f2.grid(row=1, column=2, padx=5)
        ttk.Button(btn_f2, text="Save As...", command=self.browse_output_file).pack(side="left")
        ttk.Button(btn_f2, text="Folder...", command=self.browse_output_folder).pack(side="left", padx=2)
        
        # Output Format
        ttk.Label(io_frame, text="Output Format:").grid(row=2, column=0, sticky="w", pady=5)
        self.output_format_var = tk.StringVar(value='tif')
        ttk.OptionMenu(io_frame, self.output_format_var, 'tif', 'tif', 'heif', 'jpg').grid(row=2, column=1, sticky="w", padx=5)
        self.output_format_var.trace_add("write", self.on_output_format_change)
        
        io_frame.columnconfigure(1, weight=1)

        # --- Frame for Processing Settings ---
        settings_frame = ttk.LabelFrame(self, text="Processing Core", padding=(10, 5))
        settings_frame.pack(padx=10, pady=5, fill="x")

        # Row 0: Log Space
        ttk.Label(settings_frame, text="Log Space:").grid(row=0, column=0, sticky="w", pady=5)
        self.log_space_var = tk.StringVar(value=list(config.LOG_TO_WORKING_SPACE.keys())[0])
        ttk.OptionMenu(settings_frame, self.log_space_var, self.log_space_var.get(), *config.LOG_TO_WORKING_SPACE.keys()).grid(row=0, column=1, sticky="w", padx=5)

        # Row 1: LUT Folder
        ttk.Label(settings_frame, text="LUT Folder:").grid(row=1, column=0, sticky="w", pady=5)
        self.lut_folder_var = tk.StringVar()
        ttk.Entry(settings_frame, textvariable=self.lut_folder_var).grid(row=1, column=1, columnspan=2, sticky="ew", padx=5)
        ttk.Button(settings_frame, text="Browse...", command=self.browse_lut_folder).grid(row=1, column=3, sticky="ew", padx=5)
        
        # Row 1.5: LUT Selection
        ttk.Label(settings_frame, text="Select LUT:").grid(row=2, column=0, sticky="w", pady=5)
        self.lut_file_var = tk.StringVar()
        self.lut_dropdown = ttk.Combobox(settings_frame, textvariable=self.lut_file_var, state="readonly")
        self.lut_dropdown.grid(row=2, column=1, columnspan=3, sticky="ew", padx=5)
        self.lut_dropdown['values'] = []

        # Row 3: CPU Jobs
        ttk.Label(settings_frame, text="CPU Threads:").grid(row=3, column=0, sticky="w", pady=5)
        self.jobs_var = tk.IntVar(value=min(4, multiprocessing.cpu_count()))
        ttk.Spinbox(settings_frame, from_=1, to=multiprocessing.cpu_count(), textvariable=self.jobs_var, width=5).grid(row=3, column=1, sticky="w", padx=5)

        self.create_acceleration_controls(settings_frame)
        settings_frame.columnconfigure(1, weight=1)
        settings_frame.columnconfigure(2, weight=1)

        # --- Frame for Lens Correction ---
        lens_frame = ttk.LabelFrame(self, text="Lens Correction", padding=(10, 5))
        lens_frame.pack(padx=10, pady=5, fill="x")

        # Row 0: Toggle
        self.lens_correction_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(lens_frame, text="Apply Lens Correction", variable=self.lens_correction_var, command=self.toggle_lens_db_controls).grid(row=0, column=0, columnspan=4, sticky="w", pady=5)

        # Row 1: Lensfun DB
        self.lens_db_label = ttk.Label(lens_frame, text="Custom Lens DB (XML):")
        self.lens_db_label.grid(row=1, column=0, sticky="w", pady=5)
        self.custom_lensfun_db_path_var = tk.StringVar()
        self.lens_db_entry = ttk.Entry(lens_frame, textvariable=self.custom_lensfun_db_path_var)
        self.lens_db_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=5)
        self.lens_db_button = ttk.Button(lens_frame, text="Browse...", command=self.browse_lensfun_db)
        self.lens_db_button.grid(row=1, column=3, sticky="ew", padx=5)

        lens_frame.columnconfigure(1, weight=1)
        lens_frame.columnconfigure(2, weight=1)

        # --- Frame for Exposure ---
        exp_frame = ttk.LabelFrame(self, text="Exposure Control", padding=(10, 5))
        exp_frame.pack(padx=10, pady=5, fill="x")

        self.exposure_mode_var = tk.StringVar(value="Auto")
        
        # Use grid layout for two rows
        exp_frame.columnconfigure(1, weight=1)

        # --- Row 0: Auto ---
        auto_frame = ttk.Frame(exp_frame)
        auto_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        ttk.Radiobutton(auto_frame, text="Auto Exposure: ", variable=self.exposure_mode_var, value="Auto", command=self.toggle_exposure_controls).pack(side="left")
        
        self.auto_opts_frame = ttk.Frame(auto_frame)
        self.auto_opts_frame.pack(padx=10, pady=5, fill="x")
        self.metering_mode_var = tk.StringVar(value='matrix')
        ttk.OptionMenu(self.auto_opts_frame, self.metering_mode_var, 'matrix', *config.METERING_MODES).grid(row=0, column=1, sticky="w", padx=5)

        # --- Row 1: Manual ---
        manual_frame = ttk.Frame(exp_frame)
        manual_frame.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Radiobutton(manual_frame, text="Manual EV: ", variable=self.exposure_mode_var, value="Manual", command=self.toggle_exposure_controls).pack(side="left")

        self.manual_opts_frame = ttk.Frame(manual_frame)
        self.manual_opts_frame.pack(side="left", padx=10, fill="x", expand=True)
        
        self.exposure_stops_var = tk.DoubleVar(value=0.0)
        self.exposure_scale = ttk.Scale(self.manual_opts_frame, from_=-10.0, to=10.0, variable=self.exposure_stops_var, command=lambda v: self.exposure_stops_var.set(round(float(v), 2)))
        self.exposure_scale.pack(side="left", fill="x", expand=True)
        ttk.Entry(self.manual_opts_frame, textvariable=self.exposure_stops_var, width=6).pack(side="left", padx=5)
        
        self.toggle_exposure_controls()
        self.toggle_lens_db_controls()

        # --- Log & Progress ---
        log_frame = ttk.Frame(self)
        log_frame.pack(padx=10, pady=5, fill="both", expand=True)

        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, state="disabled", height=10, font=("Consolas", 9))
        self.log_text.pack(fill="both", expand=True)
        
        # Tags for coloring logs
        self.log_text.tag_config("ERROR", foreground="red")
        self.log_text.tag_config("SUCCESS", foreground="green")
        self.log_text.tag_config("INFO", foreground="blue")
        self.log_text.tag_config("ID", foreground="gray")

        # Progress Bar & Actions
        action_frame = ttk.Frame(self)
        action_frame.pack(padx=10, pady=10, fill="x")
        
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(action_frame, variable=self.progress_var, maximum=100, length=400)
        self.progress_bar.pack(side="left")
        
        self.progress_label = ttk.Label(action_frame, text="Ready", width=16, anchor='w')
        self.progress_label.pack(side="left", padx=(10, 0))

        self.start_button = ttk.Button(action_frame, text="Start Processing", command=self.start_processing_thread)
        self.start_button.pack(side="right")

        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            ttk.Button(action_frame, text="Open Log", command=self.open_log).pack(side="right", padx=8)

    def open_log(self):
        import subprocess
        path = os.path.expanduser("~/Library/Logs/RawAlchemy/RawAlchemy.log")
        if os.path.isfile(path):
            subprocess.Popen(["/usr/bin/open", path])
        else:
            messagebox.showerror("Raw Alchemy", f"Log file unavailable at {path}")

    def create_acceleration_controls(self, frame):
        ttk.Label(frame, text="Acceleration:").grid(row=4, column=0, sticky="w", pady=5)
        controls = ttk.Frame(frame)
        controls.grid(row=4, column=1, columnspan=3, sticky="w", padx=5)
        self.mode_var = tk.StringVar(value=self.acceleration.mode)
        self.preview_gpu_var = tk.BooleanVar(value=self.acceleration.preview)
        self.export_gpu_var = tk.BooleanVar(value=self.acceleration.export)
        self.mode_menu = ttk.Combobox(controls, textvariable=self.mode_var, values=MODES,
                                      state="readonly", width=12)
        self.mode_menu.pack(side="left")
        self.mode_menu.bind("<<ComboboxSelected>>", self.change_acceleration)
        self.gpu_checks = []
        for label, var in (("Accelerate preview", self.preview_gpu_var),
                           ("Accelerate render & export", self.export_gpu_var)):
            check = ttk.Checkbutton(controls, text=label, variable=var,
                                    command=self.change_acceleration)
            check.pack(side="left", padx=(16, 0))
            self.gpu_checks.append(check)

        self.device = metal.device_status()
        self.last_backend = {"preview": "Idle", "export": "Idle"}
        self.gpu_status = tk.StringVar()
        ttk.Label(frame, text="GPU status:").grid(row=5, column=0, sticky="w", pady=3)
        ttk.Label(frame, textvariable=self.gpu_status, wraplength=760).grid(
            row=5, column=1, columnspan=3, sticky="w", padx=5)
        self.update_acceleration_status()

    def update_acceleration_status(self):
        cpu = self.acceleration.mode == "CPU"
        for check in self.gpu_checks:
            check.state(["disabled" if cpu else "!disabled"])
        device = "CPU selected" if cpu else self.device
        self.gpu_status.set(
            f"{device}    ·    Last preview: {self.last_backend['preview']}"
            f"    ·    Last export: {self.last_backend['export']}")

    def change_acceleration(self, event=None):
        previous = self.acceleration
        self.acceleration = AccelerationSettings(
            self.mode_var.get(), self.preview_gpu_var.get(), self.export_gpu_var.get())
        self.update_acceleration_status()
        try:
            self.acceleration.save()
        except OSError as exc:
            self.log_gui(f"Could not save acceleration settings: {exc}", "ERROR")
        preview = self.preview_window
        if (previous.preview_mode != self.acceleration.preview_mode and preview
                and preview.window.winfo_exists()):
            preview.on_param_change()

    def on_output_format_change(self, *args):
        # 只有当输出路径是文件（有扩展名）时才自动替换扩展名
        # 如果是文件夹，则不动
        current_path = self.output_path_var.get()
        if not current_path: return
        
        if os.path.isdir(current_path):
            return # 是文件夹，不改
            
        root, ext = os.path.splitext(current_path)
        if ext: # 看起来像是个文件
            new_ext = self.output_format_var.get()
            # 简单映射
            if new_ext == 'heif': new_ext = '.heif'
            elif new_ext == 'tif': new_ext = '.tif'
            elif new_ext == 'jpg': new_ext = '.jpg'
            self.output_path_var.set(root + new_ext)

    def toggle_exposure_controls(self):
        mode = self.exposure_mode_var.get()
        if mode == "Auto":
            for child in self.auto_opts_frame.winfo_children(): child.configure(state="normal")
            for child in self.manual_opts_frame.winfo_children(): child.configure(state="disabled")
        else:
            for child in self.auto_opts_frame.winfo_children(): child.configure(state="disabled")
            for child in self.manual_opts_frame.winfo_children(): child.configure(state="normal")

    def toggle_lens_db_controls(self):
        state = "normal" if self.lens_correction_var.get() else "disabled"
        self.lens_db_label.configure(state=state)
        self.lens_db_entry.configure(state=state)
        self.lens_db_button.configure(state=state)

    # --- Browsing ---
    def browse_input_file(self):
        exts = " ".join([f"*{e} *{e.upper()}" for e in SUPPORTED_RAW_EXTENSIONS])
        path = filedialog.askopenfilename(filetypes=[("RAW Images", exts), ("All Files", "*.*")])
        if path:
            self.input_path_var.set(path)
            # 自动打开预览窗口
            self.open_preview(path)

    def browse_input_folder(self):
        path = filedialog.askdirectory()
        if path: self.input_path_var.set(path)

    def browse_output_file(self):
        fmt = self.output_format_var.get()
        ext = f".{fmt}"
        path = filedialog.asksaveasfilename(defaultextension=ext, filetypes=[(f"{fmt.upper()} Image", f"*{ext}")])
        if path: self.output_path_var.set(path)

    def browse_output_folder(self):
        path = filedialog.askdirectory()
        if path: self.output_path_var.set(path)

    def browse_lut_folder(self):
        """选择LUT文件夹并扫描其中的.cube文件"""
        path = filedialog.askdirectory(title="Select LUT Folder")
        if path:
            self.lut_folder_var.set(path)
            self.scan_lut_files(path)
    
    def scan_lut_files(self, folder_path):
        """扫描文件夹中的所有.cube文件并更新下拉框"""
        try:
            # 获取文件夹中所有.cube文件
            lut_files = []
            if os.path.isdir(folder_path):
                for file in os.listdir(folder_path):
                    if file.lower().endswith('.cube'):
                        lut_files.append(file)
            
            # 按文件名排序
            lut_files.sort()
            
            # 更新下拉框
            self.lut_dropdown['values'] = lut_files
            
            # 如果有LUT文件，默认选择第一个
            if lut_files:
                self.lut_file_var.set(lut_files[0])
            else:
                self.lut_file_var.set('')
                messagebox.showinfo("Info", "No .cube files found in the selected folder.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to scan LUT folder: {e}")

    def get_selected_lut_path(self):
        """获取当前选择的LUT文件的完整路径"""
        folder = self.lut_folder_var.get()
        lut_file = self.lut_file_var.get()
        
        if folder and lut_file:
            full_path = os.path.join(folder, lut_file)
            if os.path.isfile(full_path):
                return full_path
        return None
    
    def browse_lensfun_db(self):
        path = filedialog.askopenfilename(filetypes=[("Lensfun XML", "*.xml")])
        if path: self.custom_lensfun_db_path_var.set(path)
    
    def open_preview(self, raw_path):
        """打开预览窗口"""
        # 检查是否是支持的RAW文件
        ext = os.path.splitext(raw_path)[1].lower()
        if ext not in SUPPORTED_RAW_EXTENSIONS:
            messagebox.showwarning("Warning", "Selected file is not a supported RAW format.")
            return
        
        # 如果已有预览窗口且窗口仍然存在，重新加载图片
        if self.preview_window and hasattr(self.preview_window, 'window'):
            try:
                # 检查窗口是否仍然存在
                if self.preview_window.window.winfo_exists():
                    # 重新加载新图片
                    self.preview_window.load_new_image(raw_path)
                    return
            except:
                pass
        
        # 打开新的预览窗口
        try:
            self.preview_window = open_preview_window(self.master, raw_path, self)
        except Exception as e:
            messagebox.showerror("Preview Error", f"Failed to open preview: {e}")
            import traceback
            traceback.print_exc()

    # --- Logic ---

    def log_gui(self, msg, level="NORMAL", file_id=None):
        """将消息放入 GUI 队列"""
        self.gui_queue.put({
            'type': 'log', 
            'msg': msg, 
            'level': level, 
            'id': file_id
        })

    def update_progress(self, current, total):
        """将进度信息放入 GUI 队列"""
        self.gui_queue.put({
            'type': 'progress',
            'current': current,
            'total': total
        })

    def process_gui_queue(self):
        """主线程定时器：处理队列中的 UI 更新请求"""
        try:
            while True:
                item = self.gui_queue.get_nowait()
                
                if item['type'] == 'log':
                    self.log_text.config(state="normal")
                    
                    # 插入 ID (灰色)
                    if item.get('id'):
                        self.log_text.insert(tk.END, f"[{item['id']}] ", "ID")
                    
                    # 插入消息
                    tag = item.get('level', 'NORMAL')
                    self.log_text.insert(tk.END, f"{item['msg']}\n", tag)
                    
                    self.log_text.see(tk.END)
                    self.log_text.config(state="disabled")
                
                elif item['type'] == 'acceleration':
                    self.last_backend[item['source']] = item['backend']
                    self.update_acceleration_status()

                elif item['type'] == 'progress':
                    curr = item['current']
                    total = item['total']
                    pct = (curr / total) * 100 if total > 0 else 0
                    self.progress_var.set(pct)
                    self.progress_label.config(text=f"{curr}/{total}")

        except queue.Empty:
            pass
        finally:
            self.master.after(50, self.process_gui_queue)

    def start_processing_thread(self):
        if not self.input_path_var.get() or not self.output_path_var.get():
            messagebox.showerror("Error", "Please select both Input and Output paths.")
            return

        # 1. 收集参数
        params = {
            'acceleration_mode': self.acceleration.export_mode,
            'input_path': self.input_path_var.get(),
            'output_path': self.output_path_var.get(),
            'log_space': self.log_space_var.get(),
            'output_format': self.output_format_var.get(),
            'lut_path': self.get_selected_lut_path(),
            'custom_db_path': self.custom_lensfun_db_path_var.get() or None,
            'jobs': self.jobs_var.get(),
            'lens_correct': self.lens_correction_var.get()
        }
        
        if self.exposure_mode_var.get() == "Manual":
            params['exposure'] = self.exposure_stops_var.get()
            params['metering_mode'] = None
        else:
            params['exposure'] = None
            params['metering_mode'] = self.metering_mode_var.get()

        self.start_button.config(state="disabled")
        self.log_text.config(state="normal")
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state="disabled")
        self.progress_var.set(0)
        self.progress_label.config(text="Initializing...")

        threading.Thread(target=self.run_orchestrator, args=(params,), daemon=True).start()

    def run_orchestrator(self, params):
        # 2. 创建多进程通信桥梁
        manager = multiprocessing.Manager()
        mp_queue = manager.Queue()
        
        # 启动一个“监视线程”，负责把多进程队列的数据搬运到 Tkinter 队列
        monitor = threading.Thread(target=self.monitor_mp_queue, args=(mp_queue,))
        monitor.daemon = True
        monitor.start()

        try:
            # 3. 调用 Orchestrator (假设 orchestrator 已更新以支持 output_format)
            # 注意：这里我们传递 mp_queue 进去
            orchestrator.process_path(
                **params,
                logger_func=mp_queue 
            )
            self.log_gui("All tasks completed.", "SUCCESS")
            
        except Exception as e:
            self.log_gui(f"Critical Error: {e}", "ERROR")
            import traceback
            traceback.print_exc()
        finally:
            # Drain the final backend and progress events before releasing the manager.
            mp_queue.put(None)
            monitor.join()
            manager.shutdown()
            self.master.after(0, lambda: self.start_button.config(state="normal"))

    def monitor_mp_queue(self, mp_q):
        """
        后台线程：从 Multiprocessing Queue 读取数据，
        转发给 Tkinter Queue。
        """
        processed_count = 0
        total_files = 0
        
        while True:
            try:
                item = mp_q.get()
                if item is None: break # 结束信号

                # 处理不同类型的信号
                if isinstance(item, dict):
                    if item.get('type') == 'acceleration':
                        self.gui_queue.put(item)
                    # 1. 结构化日志
                    if 'msg' in item:
                        level = "ERROR" if "Error" in item['msg'] else "NORMAL"
                        self.gui_queue.put({
                            'type': 'log',
                            'msg': item['msg'],
                            'id': item.get('id'),
                            'level': level
                        })
                    
                    # 2. 进度初始化信号 (Orchestrator 需要发这个)
                    if 'total_files' in item:
                        total_files = item['total_files']
                        self.update_progress(0, total_files)
                        
                    # 3. 完成信号
                    if 'status' in item and item['status'] == 'done':
                        processed_count += 1
                        self.update_progress(processed_count, total_files)

                else:
                    # 简单的字符串日志
                    self.gui_queue.put({'type': 'log', 'msg': str(item)})

            except Exception:
                break

def launch_gui():
    multiprocessing.freeze_support()
    root = tk.Tk()
    
    # 尝试设置高 DPI 缩放 (Windows)
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwarenessContext(-4)
    except:
        pass

    app = GuiApplication(master=root)

    def on_window_ready():
        if not root.winfo_ismapped():
            root.after(100, on_window_ready)
            return
        print("RawAlchemy main window ready", flush=True)
        if "--smoke-test" in sys.argv:
            root.destroy()

    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        root.after(100, on_window_ready)
    app.mainloop()

if __name__ == "__main__":
    launch_gui()