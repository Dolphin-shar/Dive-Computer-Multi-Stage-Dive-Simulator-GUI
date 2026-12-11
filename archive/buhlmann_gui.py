import math
import tkinter as tk
from tkinter import ttk, messagebox
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


class FullyCorrectBuhlmann:
    def __init__(self, gf_low=0.30, gf_high=0.70):
        self.gf_low = gf_low
        self.gf_high = gf_high
        self.mandatory_safety_stop = False
        # ZH-L16C 參數
        self.half_times = [
            4.0, 5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3,
            77.0, 109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 635.0
        ]
        self.a_coeffs = [
            1.2599, 1.0000, 0.8618, 0.7562, 0.6667, 0.5933, 0.5282, 0.4701,
            0.4187, 0.3745, 0.3374, 0.3049, 0.2739, 0.2457, 0.2220, 0.1931
        ]
        self.b_coeffs = [
            0.5050, 0.5110, 0.5400, 0.5670, 0.6000, 0.6300, 0.6610, 0.6930,
            0.7220, 0.7510, 0.7780, 0.8030, 0.8260, 0.8450, 0.8640, 0.8870
        ]

        self.f_n2 = 0.79
        surface_p_amb = 1.013
        p_wv = 0.0627
        self.init_p_n2 = (surface_p_amb - p_wv) * self.f_n2
        self.tissue_tensions = [self.init_p_n2] * 16

        self.current_stop_depth_m = 0.0
        self.stop_time_remaining_seconds = 0

    def update_tissues_1hz(self, p_amb):
        p_wv = 0.0627
        p_inspired_n2 = (p_amb - p_wv) * self.f_n2
        dt_minutes = 1.0 / 60.0
        for i in range(16):
            k = math.log(2) / self.half_times[i]
            p_0 = self.tissue_tensions[i]
            p_t = p_0 + (p_inspired_n2 - p_0) * (1.0 - math.exp(-k * dt_minutes))
            self.tissue_tensions[i] = p_t

    def dynamic_gf(self, depth):
        gf_low = self.gf_low
        gf_high = self.gf_high
        if depth < 18:
            return gf_high
        if 18 <= depth < 30:
            return gf_high - (gf_high - gf_low) * (depth - 18) / (30 - 18)
        return gf_low

    def compartment_limits(self, gf):
        """Return allowable N2 tension limit (bar) at surface (1.013 bar) for each compartment."""
        limits = []
        for i in range(16):
            a = self.a_coeffs[i]
            b = self.b_coeffs[i]
            p_tissue_limit = (a * gf) + (1.013 * (gf * (1.0 / b - 1.0) + 1.0))
            limits.append(p_tissue_limit)
        return limits

    def calculate_ndl_minutes(self, p_amb, gf):
        """核心修正：將 GF High 納入 NDL 預測公式，確保免減壓極限符合保守度"""
        p_wv = 0.0627
        p_inspired_n2 = (p_amb - p_wv) * self.f_n2
        min_ndl = 999.0

        for i in range(16):
            k = math.log(2) / self.half_times[i]
            p_0 = self.tissue_tensions[i]

            a = self.a_coeffs[i]
            b = self.b_coeffs[i]
            p_tissue_limit = (a * gf) + (1.013 * (gf * (1.0 / b - 1.0) + 1.0))

            if p_0 >= p_tissue_limit:
                return 0

            if p_inspired_n2 <= p_tissue_limit:
                continue

            try:
                fraction = (p_tissue_limit - p_0) / (p_inspired_n2 - p_0)
                t_limit = -(1.0 / k) * math.log(1.0 - fraction)
                if t_limit < min_ndl:
                    min_ndl = t_limit
            except (ValueError, ZeroDivisionError):
                continue

        return min(99, max(0, int(min_ndl)))

    def calculate_ceiling_m(self, gf):
        """計算考慮 GF Low 演進到 GF High 的動態安全天花板"""
        max_ceiling_bar = 0.0
        for i in range(16):
            p_tissue = self.tissue_tensions[i]
            a = self.a_coeffs[i]
            b = self.b_coeffs[i]

            p_amb_min = (p_tissue - a * gf) / (gf * (1.0 / b - 1.0) + 1.0)
            if p_amb_min > max_ceiling_bar:
                max_ceiling_bar = p_amb_min

        return max(0.0, (max_ceiling_bar - 1.013) * 10.0)

    def process_diyve_packet(self, p_sensor_bar, temperature_c):
        self.update_tissues_1hz(p_sensor_bar)

        current_depth_m = max(0.0, (p_sensor_bar - 1.013) * 10.0)
        gf = self.dynamic_gf(current_depth_m)

        ceiling_m = self.calculate_ceiling_m(gf)
        ndl_min = self.calculate_ndl_minutes(p_sensor_bar, gf)
        if ndl_min <= 3:
            self.mandatory_safety_stop = True

        required_stop_m = (
            max(3.0, math.ceil(ceiling_m / 3.0) * 3.0)
            if self.mandatory_safety_stop
            else math.ceil(ceiling_m / 3.0) * 3.0
        )

        # --- 三態智慧減壓狀態機 ---
        timer_status = "N/A"
        if required_stop_m > 0:
            if self.current_stop_depth_m != required_stop_m:
                self.current_stop_depth_m = required_stop_m
                self.stop_time_remaining_seconds = 180

            if abs(current_depth_m - self.current_stop_depth_m) <= 2.0:
                if self.stop_time_remaining_seconds > 0:
                    self.stop_time_remaining_seconds -= 1
                    timer_status = "COUNTING"
                else:
                    timer_status = "STOP CLEAR"
                    self.mandatory_safety_stop = False
            elif current_depth_m < (self.current_stop_depth_m - 2):
                timer_status = "⚠️ VIOLATION! GO DOWN IMMEDIATELY! ⚠️"
            else:
                timer_status = f"PAUSED (Too Deep, Target: {self.current_stop_depth_m}m)"
        else:
            if timer_status != "COUNTING":
                self.current_stop_depth_m = 0.0
                self.stop_time_remaining_seconds = 0
            timer_status = "No Deco Obligation"

        return {
            "depth_m": round(current_depth_m, 1),
            "p_amb": round(p_sensor_bar, 3),
            "gf": round(gf * 100, 1),
            "temp_c": temperature_c,
            "ndl_min": ndl_min,
            "ceiling_m": round(ceiling_m, 1),
            "target_stop_m": required_stop_m,
            "timer_status": timer_status,
            "timer_remaining_sec": self.stop_time_remaining_seconds,
        }


class DiveSimulatorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("ZH-L16C Dive Computer & 16-Compartment Monitor")
        self.root.geometry("1280x780")
        self.root.configure(bg="#0f172a")

        self.running = False
        self.sim_timer_id = None
        self.elapsed_sec = 0
        self.current_depth = 0.0
        self.stage_label = "IDLE"
        self.history_t = []
        self.history_depth = []
        self.history_ceiling = []

        self.computer = FullyCorrectBuhlmann(gf_low=0.30, gf_high=0.70)
        self._build_styles()
        self._build_layout()
        self._reset_simulation()

    def _build_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Panel.TFrame", background="#1e293b")
        style.configure("Card.TFrame", background="#020617", relief="solid", borderwidth=1)
        style.configure("Title.TLabel", background="#1e293b", foreground="#f8fafc", font=("Segoe UI", 11, "bold"))
        style.configure("Field.TLabel", background="#1e293b", foreground="#cbd5e1", font=("Segoe UI", 9))

    def _build_layout(self):
        main = tk.Frame(self.root, bg="#0f172a")
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left_col = tk.Frame(main, bg="#0f172a", width=410)
        left_col.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left_col.pack_propagate(False)

        right_col = tk.Frame(main, bg="#0f172a")
        right_col.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self._build_profile_inputs(left_col)
        self._build_dive_computer_hud(left_col)
        self._build_charts(right_col)

    def _build_profile_inputs(self, parent):
        box = ttk.Frame(parent, style="Panel.TFrame", padding=10)
        box.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(box, text="Dive Profile & Parameters", style="Title.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8)
        )

        self.vars = {
            "target_depth": tk.DoubleVar(value=45.0),
            "bottom_min": tk.DoubleVar(value=5.0),
            "descent_rate": tk.DoubleVar(value=15.0),
            "ascent_rate": tk.DoubleVar(value=9.0),
            "gf_low": tk.DoubleVar(value=30.0),
            "gf_high": tk.DoubleVar(value=70.0),
            "temp_c": tk.DoubleVar(value=14.0),
            "speed_mult": tk.IntVar(value=10),  # 1x, 10x, 30x sim speed
        }

        fields = [
            ("Target Depth (m)", "target_depth", 1, 0),
            ("Bottom Time (min)", "bottom_min", 1, 2),
            ("Descent (m/min)", "descent_rate", 2, 0),
            ("Ascent (m/min)", "ascent_rate", 2, 2),
            ("GF Low (%)", "gf_low", 3, 0),
            ("GF High (%)", "gf_high", 3, 2),
            ("Water Temp (°C)", "temp_c", 4, 0),
            ("Speed (ticks/step)", "speed_mult", 4, 2),
        ]

        for label, key, r, c in fields:
            ttk.Label(box, text=label, style="Field.TLabel").grid(row=r, column=c, sticky="w", padx=(0, 4), pady=3)
            ent = tk.Entry(box, textvariable=self.vars[key], width=8, bg="#0f172a", fg="#f8fafc", insertbackground="white")
            ent.grid(row=r, column=c + 1, sticky="w", padx=(0, 8), pady=3)

        # Manual depth override toggle for interactive testing
        self.manual_depth_enabled = tk.BooleanVar(value=False)
        self.manual_depth_val = tk.DoubleVar(value=0.0)
        chk = tk.Checkbutton(
            box,
            text="Manual Depth Override (m):",
            variable=self.manual_depth_enabled,
            bg="#1e293b",
            fg="#facc15",
            selectcolor="#0f172a",
            activebackground="#1e293b",
            activeforeground="#facc15",
            font=("Segoe UI", 9, "bold"),
        )
        chk.grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 2))

        scale = tk.Scale(
            box,
            from_=0.0,
            to=60.0,
            resolution=0.5,
            orient=tk.HORIZONTAL,
            variable=self.manual_depth_val,
            bg="#1e293b",
            fg="#f8fafc",
            highlightthickness=0,
            troughcolor="#0f172a",
            length=175,
        )
        scale.grid(row=5, column=2, columnspan=2, sticky="ew", pady=(2, 2))

        # Action buttons
        btn_row = tk.Frame(box, bg="#1e293b")
        btn_row.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(8, 0))

        self.btn_play = tk.Button(
            btn_row, text="▶ Start", command=self.toggle_play,
            bg="#16a34a", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=4
        )
        self.btn_play.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_step = tk.Button(
            btn_row, text="+1s Step", command=self.step_once,
            bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=4
        )
        self.btn_step.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_reset = tk.Button(
            btn_row, text="↺ Reset", command=self._reset_simulation,
            bg="#475569", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=4
        )
        self.btn_reset.pack(side=tk.LEFT)

    def _build_dive_computer_hud(self, parent):
        hud = tk.Frame(parent, bg="#020617", highlightbackground="#38bdf8", highlightthickness=2, padx=12, pady=10)
        hud.pack(fill=tk.BOTH, expand=True)

        tk.Label(hud, text="DIVE COMPUTER HUD", bg="#020617", fg="#38bdf8", font=("Consolas", 13, "bold")).pack(anchor="w")

        self.lbl_stage = tk.Label(hud, text="STAGE: IDLE | RUNTIME: 00:00", bg="#020617", fg="#94a3b8", font=("Consolas", 10))
        self.lbl_stage.pack(anchor="w", pady=(2, 8))

        grid = tk.Frame(hud, bg="#020617")
        grid.pack(fill=tk.X)

        self.hud_cards = {}
        metrics = [
            ("DEPTH", "depth", "0.0 m", "#38bdf8"),
            ("GF-NDL", "ndl", "99 min", "#4ade80"),
            ("CEILING", "ceiling", "0.0 m", "#f97316"),
            ("TARGET STOP", "stop", "0.0 m", "#facc15"),
            ("STOP TIMER", "timer", "0s", "#e2e8f0"),
            ("ACTIVE GF", "gf", "70%", "#c084fc"),
            ("P_AMB", "p_amb", "1.013 bar", "#94a3b8"),
            ("TEMP", "temp", "14.0 °C", "#94a3b8"),
        ]

        for idx, (title, key, default_txt, color) in enumerate(metrics):
            r, c = divmod(idx, 2)
            cell = tk.Frame(grid, bg="#0f172a", padx=8, pady=6)
            cell.grid(row=r, column=c, sticky="nsew", padx=3, pady=3)
            grid.columnconfigure(c, weight=1)

            tk.Label(cell, text=title, bg="#0f172a", fg="#64748b", font=("Consolas", 8, "bold")).pack(anchor="w")
            val_lbl = tk.Label(cell, text=default_txt, bg="#0f172a", fg=color, font=("Consolas", 13, "bold"))
            val_lbl.pack(anchor="w")
            self.hud_cards[key] = val_lbl

        tk.Label(hud, text="DECO / SAFETY STATUS", bg="#020617", fg="#64748b", font=("Consolas", 8, "bold")).pack(
            anchor="w", pady=(10, 2)
        )
        self.lbl_status = tk.Label(
            hud,
            text="No Deco Obligation",
            bg="#0f172a",
            fg="#4ade80",
            font=("Consolas", 10, "bold"),
            wraplength=360,
            justify="left",
            padx=8,
            pady=6,
        )
        self.lbl_status.pack(fill=tk.X)

    def _build_charts(self, parent):
        self.fig = Figure(figsize=(8.2, 7.2), dpi=100, facecolor="#1e293b")
        gs = self.fig.add_gridspec(2, 1, height_ratios=[2.2, 1.0], hspace=0.38)

        # Top chart: 16 compartments
        self.ax_comp = self.fig.add_subplot(gs[0])
        self.ax_comp.set_facecolor("#0f172a")
        comp_labels = [f"T{i+1}\n({int(h)}m)" if h >= 1 else f"T{i+1}\n({h}m)" for i, h in enumerate(self.computer.half_times)]
        x_pos = list(range(16))

        self.bars = self.ax_comp.bar(x_pos, [1.0] * 16, color="#38bdf8", width=0.62, label="Tissue N2 Tension (bar)")
        self.limit_line, = self.ax_comp.plot(
            x_pos, [2.0] * 16, color="#f43f5e", marker="o", linewidth=1.8, markersize=4, label="Allowable Limit @ GF (bar)"
        )
        self.ax_comp.set_xticks(x_pos)
        self.ax_comp.set_xticklabels(comp_labels, color="#e2e8f0", fontsize=8)
        self.ax_comp.set_ylabel("N2 Pressure (bar)", color="#e2e8f0", fontsize=9)
        self.ax_comp.set_title("ZH-L16C 16 Tissue Compartments (Live N2 Tension vs. GF Limit)", color="#f8fafc", fontsize=11, fontweight="bold")
        self.ax_comp.tick_params(axis="y", colors="#cbd5e1")
        self.ax_comp.set_ylim(0, 5.0)
        self.ax_comp.grid(axis="y", linestyle="--", alpha=0.25, color="#94a3b8")
        self.ax_comp.legend(loc="upper right", facecolor="#020617", edgecolor="#334155", labelcolor="#f8fafc", fontsize=8)

        # Bottom chart: Depth & Ceiling profile
        self.ax_prof = self.fig.add_subplot(gs[1])
        self.ax_prof.set_facecolor("#0f172a")
        self.line_depth, = self.ax_prof.plot([], [], color="#38bdf8", linewidth=1.8, label="Depth (m)")
        self.line_ceil, = self.ax_prof.plot([], [], color="#f97316", linewidth=1.6, linestyle="--", label="Ceiling (m)")
        self.ax_prof.invert_yaxis()
        self.ax_prof.set_xlabel("Elapsed Time (min)", color="#e2e8f0", fontsize=9)
        self.ax_prof.set_ylabel("Depth / Ceiling (m)", color="#e2e8f0", fontsize=9)
        self.ax_prof.tick_params(colors="#cbd5e1")
        self.ax_prof.grid(True, linestyle="--", alpha=0.25, color="#94a3b8")
        self.ax_prof.legend(loc="lower right", facecolor="#020617", edgecolor="#334155", labelcolor="#f8fafc", fontsize=8)

        canvas_frame = tk.Frame(parent, bg="#1e293b", padx=6, pady=6)
        canvas_frame.pack(fill=tk.BOTH, expand=True)
        self.canvas = FigureCanvasTkAgg(self.fig, master=canvas_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _read_params(self):
        try:
            target_depth = max(0.0, float(self.vars["target_depth"].get()))
            bottom_min = max(0.0, float(self.vars["bottom_min"].get()))
            descent_rate = max(0.5, float(self.vars["descent_rate"].get()))
            ascent_rate = max(0.5, float(self.vars["ascent_rate"].get()))
            gf_low = max(0.10, min(1.00, float(self.vars["gf_low"].get()) / 100.0))
            gf_high = max(0.10, min(1.00, float(self.vars["gf_high"].get()) / 100.0))
            temp_c = float(self.vars["temp_c"].get())
            speed_mult = max(1, min(120, int(self.vars["speed_mult"].get())))
            return target_depth, bottom_min, descent_rate, ascent_rate, gf_low, gf_high, temp_c, speed_mult
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter valid numeric dive parameters.")
            return None

    def _reset_simulation(self):
        self.running = False
        if self.sim_timer_id is not None:
            self.root.after_cancel(self.sim_timer_id)
            self.sim_timer_id = None
        self.btn_play.config(text="▶ Start", bg="#16a34a")

        params = self._read_params()
        if params is None:
            return
        _, _, _, _, gf_low, gf_high, temp_c, _ = params

        self.computer = FullyCorrectBuhlmann(gf_low=gf_low, gf_high=gf_high)
        self.elapsed_sec = 0
        self.current_depth = 0.0
        self.stage_label = "DESCENT"
        self.history_t = [0.0]
        self.history_depth = [0.0]
        self.history_ceiling = [0.0]

        res = {
            "depth_m": 0.0,
            "p_amb": 1.013,
            "gf": round(self.computer.dynamic_gf(0.0) * 100, 1),
            "temp_c": temp_c,
            "ndl_min": 99,
            "ceiling_m": 0.0,
            "target_stop_m": 0.0,
            "timer_status": "No Deco Obligation",
            "timer_remaining_sec": 0,
        }
        self._refresh_ui(res)

    def toggle_play(self):
        if self.running:
            self.running = False
            self.btn_play.config(text="▶ Resume", bg="#16a34a")
            if self.sim_timer_id is not None:
                self.root.after_cancel(self.sim_timer_id)
                self.sim_timer_id = None
        else:
            self.running = True
            self.btn_play.config(text="⏸ Pause", bg="#d97706")
            self._tick_loop()

    def step_once(self):
        params = self._read_params()
        if params is None:
            return
        target_depth, bottom_min, descent_rate, ascent_rate, gf_low, gf_high, temp_c, _ = params
        self.computer.gf_low = gf_low
        self.computer.gf_high = gf_high

        self.elapsed_sec += 1
        des_sec = (target_depth / descent_rate) * 60.0
        bottom_sec = bottom_min * 60.0

        if self.manual_depth_enabled.get():
            self.current_depth = max(0.0, float(self.manual_depth_val.get()))
            self.stage_label = "MANUAL"
        else:
            if self.elapsed_sec <= des_sec:
                self.stage_label = "DESCENT"
                self.current_depth = min(target_depth, self.current_depth + descent_rate / 60.0)
            elif self.elapsed_sec <= des_sec + bottom_sec:
                self.stage_label = "BOTTOM"
                self.current_depth = target_depth
            else:
                self.stage_label = "ASCENT / DECO"
                next_d = max(0.0, self.current_depth - ascent_rate / 60.0)
                # Hold at required stop if diver has reached or passed it while stop timer is active
                stop_d = self.computer.current_stop_depth_m
                if stop_d > 0 and self.current_depth >= stop_d and next_d < stop_d and self.computer.stop_time_remaining_seconds > 0:
                    self.current_depth = stop_d
                else:
                    self.current_depth = next_d

        p_amb = (self.current_depth / 10.0) + 1.013
        res = self.computer.process_diyve_packet(p_amb, temp_c)

        if self.elapsed_sec % 5 == 0 or self.elapsed_sec == 1:
            self.history_t.append(self.elapsed_sec / 60.0)
            self.history_depth.append(self.current_depth)
            self.history_ceiling.append(res["ceiling_m"])

        self._refresh_ui(res)

    def _tick_loop(self):
        if not self.running:
            return
        params = self._read_params()
        speed_mult = params[7] if params else 10
        for _ in range(speed_mult):
            self.step_once()
        self.sim_timer_id = self.root.after(100, self._tick_loop)

    def _refresh_ui(self, res):
        mins, secs = divmod(self.elapsed_sec, 60)
        self.lbl_stage.config(text=f"STAGE: {self.stage_label} | RUNTIME: {mins:02d}:{secs:02d}")

        self.hud_cards["depth"].config(text=f"{res['depth_m']:.1f} m")
        ndl_color = "#ef4444" if res["ndl_min"] == 0 else ("#facc15" if res["ndl_min"] <= 3 else "#4ade80")
        self.hud_cards["ndl"].config(text=f"{res['ndl_min']} min", fg=ndl_color)
        self.hud_cards["ceiling"].config(text=f"{res['ceiling_m']:.1f} m")
        self.hud_cards["stop"].config(text=f"{res['target_stop_m']:.1f} m")
        self.hud_cards["timer"].config(text=f"{res['timer_remaining_sec']} s")
        self.hud_cards["gf"].config(text=f"{res['gf']:.0f}%")
        self.hud_cards["p_amb"].config(text=f"{res['p_amb']:.3f} bar")
        self.hud_cards["temp"].config(text=f"{res['temp_c']:.1f} °C")

        status = res["timer_status"]
        if "VIOLATION" in status:
            st_color = "#ef4444"
        elif status == "COUNTING":
            st_color = "#38bdf8"
        elif "PAUSED" in status:
            st_color = "#facc15"
        else:
            st_color = "#4ade80"
        self.lbl_status.config(text=status, fg=st_color)

        # Update 16-compartment bar chart
        active_gf = self.computer.dynamic_gf(self.current_depth)
        limits = self.computer.compartment_limits(active_gf)
        tensions = self.computer.tissue_tensions

        max_val = max(max(tensions), max(limits), 2.5)
        self.ax_comp.set_ylim(0, max_val * 1.15)
        self.limit_line.set_ydata(limits)

        for bar, p_n2, lim in zip(self.bars, tensions, limits):
            bar.set_height(p_n2)
            if p_n2 >= lim:
                bar.set_color("#ef4444")
            elif p_n2 >= lim * 0.85:
                bar.set_color("#f59e0b")
            else:
                bar.set_color("#38bdf8")

        # Update profile chart
        self.line_depth.set_data(self.history_t, self.history_depth)
        self.line_ceil.set_data(self.history_t, self.history_ceiling)
        if self.history_t:
            self.ax_prof.set_xlim(0, max(1.0, self.history_t[-1] * 1.05))
            max_d = max(max(self.history_depth), max(self.history_ceiling), 10.0)
            self.ax_prof.set_ylim(max_d * 1.1, -1.0)

        self.canvas.draw_idle()


if __name__ == "__main__":
    root = tk.Tk()
    app = DiveSimulatorGUI(root)
    root.mainloop()
