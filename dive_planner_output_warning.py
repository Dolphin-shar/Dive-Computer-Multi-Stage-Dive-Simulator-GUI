import math
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


MAX_SAFE_ASCENT_RATE_M_MIN = 10.0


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

    def clone(self):
        cp = FullyCorrectBuhlmann(gf_low=self.gf_low, gf_high=self.gf_high)
        cp.mandatory_safety_stop = self.mandatory_safety_stop
        cp.f_n2 = self.f_n2
        cp.init_p_n2 = self.init_p_n2
        cp.tissue_tensions = list(self.tissue_tensions)
        cp.current_stop_depth_m = self.current_stop_depth_m
        cp.stop_time_remaining_seconds = self.stop_time_remaining_seconds
        return cp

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
        limits = []
        for i in range(16):
            a = self.a_coeffs[i]
            b = self.b_coeffs[i]
            p_tissue_limit = (a * gf) + (1.013 * (gf * (1.0 / b - 1.0) + 1.0))
            limits.append(p_tissue_limit)
        return limits

    def calculate_ndl_minutes(self, p_amb, gf):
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


DEFAULT_SEGMENTS = [
    ("Descend to 45m", "RAMP_TO_DEPTH", 45.0, 15.0, 0.0),
    ("Bottom Stay 5m", "HOLD_TIME", 45.0, 0.0, 5.0),
    ("Ascend to 12m", "RAMP_TO_DEPTH", 12.0, 9.0, 0.0),
    ("Planned Stop 12m", "HOLD_TIME", 12.0, 0.0, 1.0),
    ("Ascend to 9m", "RAMP_TO_DEPTH", 9.0, 9.0, 0.0),
    ("Planned Stop 9m", "HOLD_TIME", 9.0, 0.0, 2.0),
    ("Ascend to 6m", "RAMP_TO_DEPTH", 6.0, 9.0, 0.0),
    ("Planned Stop 6m", "HOLD_TIME", 6.0, 0.0, 3.0),
    ("Ascend to 3m", "RAMP_TO_DEPTH", 3.0, 9.0, 0.0),
    ("Safety/Deco 3m", "HOLD_UNTIL_CLEAR", 3.0, 0.0, 10.0),
    ("Surface Ascent", "RAMP_TO_DEPTH", 0.0, 6.0, 0.0),
]


def _fmt_mmss(total_sec):
    s = max(0, int(round(total_sec)))
    m, rem = divmod(s, 60)
    return f"{m:02d}:{rem:02d}"


def _evaluate_step_violations(prev_depth, curr_depth, res):
    """Return list of (code, detail_text) for 1Hz step violations."""
    reasons = []
    ascent_rate = (prev_depth - curr_depth) * 60.0 if curr_depth < prev_depth else 0.0
    if ascent_rate > MAX_SAFE_ASCENT_RATE_M_MIN + 1e-6:
        reasons.append((
            "FAST_ASCENT",
            f"Ascent too fast ({ascent_rate:.1f} > {MAX_SAFE_ASCENT_RATE_M_MIN:.0f} m/min)",
        ))
    if res["ceiling_m"] > 0.0 and curr_depth < (res["ceiling_m"] - 0.05):
        reasons.append((
            "CEILING_BREACH",
            f"Shot through ceiling ({curr_depth:.1f}m < {res['ceiling_m']:.1f}m)",
        ))
    if "VIOLATION" in res["timer_status"]:
        reasons.append((
            "DECO_VIOLATION",
            f"Deco stop violated (Target {res['target_stop_m']:.1f}m)",
        ))
    return reasons, ascent_rate


class DiveSimulatorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("ZH-L16C Dive Computer, Multi-Stop Planner & 16-Compartment Monitor")
        self.root.geometry("1360x840")
        self.root.configure(bg="#0f172a")

        self.running = False
        self.sim_timer_id = None
        self.elapsed_sec = 0
        self.current_depth = 0.0
        self.seg_idx = 0
        self.seg_elapsed_sec = 0
        self.stage_label = "IDLE"
        self.history_t = []
        self.history_depth = []
        self.history_ceiling = []
        self.viol_history_t = []
        self.viol_history_d = []
        self.active_violations = []
        self.dive_violation_count = 0
        self.dive_violation_types = set()

        self.segments = [list(s) for s in DEFAULT_SEGMENTS]
        self.computer = FullyCorrectBuhlmann(gf_low=0.30, gf_high=0.70)
        self._build_styles()
        self._build_layout()
        self._populate_segment_tree()
        self._reset_simulation()

    def _build_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Panel.TFrame", background="#1e293b")
        style.configure("Title.TLabel", background="#1e293b", foreground="#f8fafc", font=("Segoe UI", 10, "bold"))
        style.configure("Field.TLabel", background="#1e293b", foreground="#cbd5e1", font=("Segoe UI", 9))
        style.configure("Treeview", background="#0f172a", foreground="#e2e8f0", fieldbackground="#0f172a", rowheight=22, font=("Consolas", 8))
        style.configure("Treeview.Heading", background="#334155", foreground="#f8fafc", font=("Segoe UI", 8, "bold"))

    def _build_layout(self):
        main = tk.Frame(self.root, bg="#0f172a")
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left_col = tk.Frame(main, bg="#0f172a", width=470)
        left_col.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left_col.pack_propagate(False)

        right_col = tk.Frame(main, bg="#0f172a")
        right_col.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self._build_global_and_planner(left_col)
        self._build_dive_computer_hud(left_col)
        self._build_charts(right_col)

    def _build_global_and_planner(self, parent):
        box = ttk.Frame(parent, style="Panel.TFrame", padding=8)
        box.pack(fill=tk.X, pady=(0, 8))

        self.vars = {
            "gf_low": tk.DoubleVar(value=30.0),
            "gf_high": tk.DoubleVar(value=70.0),
            "temp_c": tk.DoubleVar(value=14.0),
            "speed_mult": tk.IntVar(value=15),
        }

        top_row = tk.Frame(box, bg="#1e293b")
        top_row.pack(fill=tk.X, pady=(0, 6))
        for idx, (lbl, key) in enumerate([("GF Low (%)", "gf_low"), ("GF High (%)", "gf_high"), ("Temp (°C)", "temp_c"), ("Speed", "speed_mult")]):
            tk.Label(top_row, text=lbl, bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=0, column=idx * 2, sticky="w", padx=(0, 2))
            tk.Entry(top_row, textvariable=self.vars[key], width=5, bg="#0f172a", fg="#f8fafc", insertbackground="white").grid(row=0, column=idx * 2 + 1, padx=(0, 6))

        ttk.Label(box, text="Multi-Segment Dive & Deco Stop Planner", style="Title.TLabel").pack(anchor="w", pady=(2, 4))

        cols = ("#", "Label", "Mode", "Depth", "Rate", "Min")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", height=6)
        widths = {"#": 26, "Label": 135, "Mode": 115, "Depth": 52, "Rate": 46, "Min": 45}
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=widths[c], anchor="center" if c != "Label" else "w")
        self.tree.pack(fill=tk.X)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_segment)

        ed = tk.Frame(box, bg="#1e293b")
        ed.pack(fill=tk.X, pady=(6, 4))

        self.seg_name = tk.StringVar(value="Custom Stop 6m")
        self.seg_mode = tk.StringVar(value="HOLD_TIME")
        self.seg_depth = tk.DoubleVar(value=6.0)
        self.seg_rate = tk.DoubleVar(value=9.0)
        self.seg_dur = tk.DoubleVar(value=3.0)

        tk.Label(ed, text="Name", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=0, column=0, sticky="w")
        tk.Entry(ed, textvariable=self.seg_name, width=15, bg="#0f172a", fg="#f8fafc", insertbackground="white").grid(row=0, column=1, padx=(2, 6))

        tk.Label(ed, text="Mode", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=0, column=2, sticky="w")
        mode_cb = ttk.Combobox(ed, textvariable=self.seg_mode, values=["RAMP_TO_DEPTH", "HOLD_TIME", "HOLD_UNTIL_CLEAR"], width=16, state="readonly")
        mode_cb.grid(row=0, column=3, padx=(2, 0))

        tk.Label(ed, text="Depth(m)", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=1, column=0, sticky="w", pady=(4, 0))
        tk.Entry(ed, textvariable=self.seg_depth, width=7, bg="#0f172a", fg="#f8fafc", insertbackground="white").grid(row=1, column=1, sticky="w", pady=(4, 0))

        tk.Label(ed, text="Rate/Min", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=1, column=2, sticky="e", pady=(4, 0))
        sub_num = tk.Frame(ed, bg="#1e293b")
        sub_num.grid(row=1, column=3, sticky="w", pady=(4, 0))
        tk.Entry(sub_num, textvariable=self.seg_rate, width=6, bg="#0f172a", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT, padx=(2, 4))
        tk.Label(sub_num, text="Min", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).pack(side=tk.LEFT)
        tk.Entry(sub_num, textvariable=self.seg_dur, width=6, bg="#0f172a", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT, padx=(2, 0))

        seg_btns = tk.Frame(box, bg="#1e293b")
        seg_btns.pack(fill=tk.X, pady=(2, 4))
        for txt, cmd, bg in [
            ("+ Add", self._add_segment, "#0284c7"),
            ("Update", self._update_segment, "#4f46e5"),
            ("Delete", self._delete_segment, "#b91c1c"),
            ("▲", lambda: self._move_segment(-1), "#334155"),
            ("▼", lambda: self._move_segment(1), "#334155"),
            ("Preset", self._load_default_preset, "#475569"),
        ]:
            tk.Button(seg_btns, text=txt, command=cmd, bg=bg, fg="white", font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=6, pady=2).pack(side=tk.LEFT, padx=(0, 4))

        play_row = tk.Frame(box, bg="#1e293b")
        play_row.pack(fill=tk.X, pady=(4, 0))
        self.btn_play = tk.Button(play_row, text="▶ Start", command=self.toggle_play, bg="#16a34a", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3)
        self.btn_play.pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="+1s Step", command=self.step_once, bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="↺ Reset", command=self._reset_simulation, bg="#475569", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="📋 Buddy Plan", command=self.open_buddy_plan_modal, bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.LEFT)

    def _populate_segment_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, (name, mode, depth_m, rate, dur) in enumerate(self.segments, start=1):
            self.tree.insert("", tk.END, values=(idx, name, mode, f"{depth_m:.1f}", f"{rate:.1f}", f"{dur:.1f}"))

    def _on_select_segment(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        name, mode, depth_m, rate, dur = self.segments[idx]
        self.seg_name.set(name)
        self.seg_mode.set(mode)
        self.seg_depth.set(depth_m)
        self.seg_rate.set(rate)
        self.seg_dur.set(dur)

    def _form_segment_tuple(self):
        try:
            return [
                self.seg_name.get().strip() or "Segment",
                self.seg_mode.get(),
                max(0.0, float(self.seg_depth.get())),
                max(0.1, float(self.seg_rate.get())),
                max(0.1, float(self.seg_dur.get())),
            ]
        except ValueError:
            messagebox.showerror("Invalid Segment", "Check numeric values for Depth, Rate, and Min.")
            return None

    def _add_segment(self):
        seg = self._form_segment_tuple()
        if seg:
            self.segments.append(seg)
            self._populate_segment_tree()

    def _update_segment(self):
        sel = self.tree.selection()
        if not sel:
            return
        seg = self._form_segment_tuple()
        if seg:
            self.segments[self.tree.index(sel[0])] = seg
            self._populate_segment_tree()

    def _delete_segment(self):
        sel = self.tree.selection()
        if not sel or len(self.segments) <= 1:
            return
        self.segments.pop(self.tree.index(sel[0]))
        self._populate_segment_tree()

    def _move_segment(self, delta):
        sel = self.tree.selection()
        if not sel:
            return
        i = self.tree.index(sel[0])
        j = i + delta
        if 0 <= j < len(self.segments):
            self.segments[i], self.segments[j] = self.segments[j], self.segments[i]
            self._populate_segment_tree()
            self.tree.selection_set(self.tree.get_children()[j])

    def _load_default_preset(self):
        self.segments = [list(s) for s in DEFAULT_SEGMENTS]
        self._populate_segment_tree()
        self._reset_simulation()

    def _build_dive_computer_hud(self, parent):
        self.hud_frame = tk.Frame(parent, bg="#020617", highlightbackground="#38bdf8", highlightthickness=2, padx=10, pady=8)
        self.hud_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(self.hud_frame, text="DIVE COMPUTER HUD", bg="#020617", fg="#38bdf8", font=("Consolas", 12, "bold")).pack(anchor="w")
        self.lbl_stage = tk.Label(self.hud_frame, text="STAGE: IDLE | RUNTIME: 00:00", bg="#020617", fg="#94a3b8", font=("Consolas", 9))
        self.lbl_stage.pack(anchor="w", pady=(1, 6))

        grid = tk.Frame(self.hud_frame, bg="#020617")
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
            cell = tk.Frame(grid, bg="#0f172a", padx=7, pady=4)
            cell.grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
            grid.columnconfigure(c, weight=1)
            tk.Label(cell, text=title, bg="#0f172a", fg="#64748b", font=("Consolas", 8, "bold")).pack(anchor="w")
            val_lbl = tk.Label(cell, text=default_txt, bg="#0f172a", fg=color, font=("Consolas", 12, "bold"))
            val_lbl.pack(anchor="w")
            self.hud_cards[key] = val_lbl

        tk.Label(self.hud_frame, text="DECO / SAFETY STATUS", bg="#020617", fg="#64748b", font=("Consolas", 8, "bold")).pack(anchor="w", pady=(6, 2))
        self.lbl_status = tk.Label(self.hud_frame, text="No Deco Obligation", bg="#0f172a", fg="#4ade80", font=("Consolas", 9, "bold"), wraplength=430, justify="left", padx=8, pady=5)
        self.lbl_status.pack(fill=tk.X)

    def _build_charts(self, parent):
        self.fig = Figure(figsize=(8.4, 7.6), dpi=100, facecolor="#1e293b")
        gs = self.fig.add_gridspec(2, 1, height_ratios=[2.1, 1.0], hspace=0.38)

        self.ax_comp = self.fig.add_subplot(gs[0])
        self.ax_comp.set_facecolor("#0f172a")
        comp_labels = [f"T{i+1}\n({int(h)}m)" if h >= 1 else f"T{i+1}\n({h}m)" for i, h in enumerate(self.computer.half_times)]
        x_pos = list(range(16))

        self.bars = self.ax_comp.bar(x_pos, [1.0] * 16, color="#38bdf8", width=0.62, label="Tissue N2 Tension (bar)")
        self.limit_line, = self.ax_comp.plot(x_pos, [2.0] * 16, color="#f43f5e", marker="o", linewidth=1.8, markersize=4, label="Allowable Limit @ GF (bar)")
        self.ax_comp.set_xticks(x_pos)
        self.ax_comp.set_xticklabels(comp_labels, color="#e2e8f0", fontsize=8)
        self.ax_comp.set_ylabel("N2 Pressure (bar)", color="#e2e8f0", fontsize=9)
        self.ax_comp.set_title("ZH-L16C 16 Tissue Compartments (Live N2 Tension vs. GF Limit)", color="#f8fafc", fontsize=11, fontweight="bold")
        self.ax_comp.tick_params(axis="y", colors="#cbd5e1")
        self.ax_comp.set_ylim(0, 5.0)
        self.ax_comp.grid(axis="y", linestyle="--", alpha=0.25, color="#94a3b8")
        self.ax_comp.legend(loc="upper right", facecolor="#020617", edgecolor="#334155", labelcolor="#f8fafc", fontsize=8)

        self.ax_prof = self.fig.add_subplot(gs[1])
        self.ax_prof.set_facecolor("#0f172a")
        self.line_depth, = self.ax_prof.plot([], [], color="#38bdf8", linewidth=1.8, label="Depth (m)")
        self.line_ceil, = self.ax_prof.plot([], [], color="#f97316", linewidth=1.6, linestyle="--", label="Ceiling (m)")
        self.viol_scatter, = self.ax_prof.plot([], [], linestyle="None", color="#ef4444", marker="X", markersize=7, zorder=6, label="Violation")
        self.prof_warn_text = self.ax_prof.text(
            0.02, 0.93, "", transform=self.ax_prof.transAxes,
            color="#fecaca", fontsize=8.5, fontweight="bold", va="top",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#7f1d1d", edgecolor="#ef4444", alpha=0.92),
            visible=False,
        )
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

    def _read_globals(self):
        try:
            gf_low = max(0.10, min(1.00, float(self.vars["gf_low"].get()) / 100.0))
            gf_high = max(0.10, min(1.00, float(self.vars["gf_high"].get()) / 100.0))
            temp_c = float(self.vars["temp_c"].get())
            speed_mult = max(1, min(180, int(self.vars["speed_mult"].get())))
            return gf_low, gf_high, temp_c, speed_mult
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter valid numeric parameters.")
            return None

    def _reset_simulation(self):
        self.running = False
        if self.sim_timer_id is not None:
            self.root.after_cancel(self.sim_timer_id)
            self.sim_timer_id = None
        self.btn_play.config(text="▶ Start", bg="#16a34a")

        g = self._read_globals()
        if g is None:
            return
        gf_low, gf_high, temp_c, _ = g

        self.computer = FullyCorrectBuhlmann(gf_low=gf_low, gf_high=gf_high)
        self.elapsed_sec = 0
        self.current_depth = 0.0
        self.seg_idx = 0
        self.seg_elapsed_sec = 0
        self.stage_label = self.segments[0][0] if self.segments else "COMPLETE"
        self.history_t = [0.0]
        self.history_depth = [0.0]
        self.history_ceiling = [0.0]
        self.viol_history_t = []
        self.viol_history_d = []
        self.active_violations = []
        self.dive_violation_count = 0
        self.dive_violation_types = set()

        self._refresh_ui({
            "depth_m": 0.0, "p_amb": 1.013, "gf": round(self.computer.dynamic_gf(0.0) * 100, 1),
            "temp_c": temp_c, "ndl_min": 99, "ceiling_m": 0.0, "target_stop_m": 0.0,
            "timer_status": "No Deco Obligation", "timer_remaining_sec": 0,
        })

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

    def _advance_segment_if_done(self, mode, target_d, dur_min, ceiling_m, stop_rem_sec):
        if mode == "RAMP_TO_DEPTH":
            return abs(self.current_depth - target_d) < 1e-6
        if mode == "HOLD_TIME":
            return self.seg_elapsed_sec >= int(round(dur_min * 60.0))
        if mode == "HOLD_UNTIL_CLEAR":
            cleared = (ceiling_m <= 0.0 and stop_rem_sec == 0)
            timed_out = (self.seg_elapsed_sec >= int(round(dur_min * 60.0)))
            return cleared or timed_out
        return False

    def step_once(self):
        g = self._read_globals()
        if g is None:
            return
        gf_low, gf_high, temp_c, _ = g
        self.computer.gf_low = gf_low
        self.computer.gf_high = gf_high

        self.elapsed_sec += 1
        self.seg_elapsed_sec += 1
        prev_depth = self.current_depth

        if self.seg_idx < len(self.segments):
            name, mode, target_d, rate, _ = self.segments[self.seg_idx]
            self.stage_label = f"{self.seg_idx + 1}/{len(self.segments)}: {name}"

            if mode == "RAMP_TO_DEPTH":
                step_m = rate / 60.0
                if self.current_depth < target_d:
                    self.current_depth = min(target_d, self.current_depth + step_m)
                elif self.current_depth > target_d:
                    self.current_depth = max(target_d, self.current_depth - step_m)
            else:
                self.current_depth = target_d
        else:
            self.stage_label = "SURFACE / COMPLETE"
            self.current_depth = 0.0

        p_amb = (self.current_depth / 10.0) + 1.013
        res = self.computer.process_diyve_packet(p_amb, temp_c)

        reasons, _ = _evaluate_step_violations(prev_depth, self.current_depth, res)
        self.active_violations = [msg for _, msg in reasons]
        if reasons:
            self.dive_violation_count += 1
            for code, _ in reasons:
                self.dive_violation_types.add(code)
            self.viol_history_t.append(self.elapsed_sec / 60.0)
            self.viol_history_d.append(self.current_depth)

        if self.seg_idx < len(self.segments):
            _, mode, target_d, _, dur_min = self.segments[self.seg_idx]
            if self._advance_segment_if_done(mode, target_d, dur_min, res["ceiling_m"], res["timer_remaining_sec"]):
                self.seg_idx += 1
                self.seg_elapsed_sec = 0

        if self.elapsed_sec % 5 == 0 or self.elapsed_sec == 1 or reasons:
            self.history_t.append(self.elapsed_sec / 60.0)
            self.history_depth.append(self.current_depth)
            self.history_ceiling.append(res["ceiling_m"])

        self._refresh_ui(res)

    def _tick_loop(self):
        if not self.running:
            return
        g = self._read_globals()
        speed_mult = g[3] if g else 15
        for _ in range(speed_mult):
            self.step_once()
        self.sim_timer_id = self.root.after(100, self._tick_loop)

    def _compute_plan_schedule(self):
        """Simulate the configured segments from surface to compute step timings, profile, and violations."""
        g = self._read_globals()
        if g is None or not self.segments:
            return [], [], [], [], 0.0, 0, {"has_violations": False, "types": [], "viol_times": [], "viol_depths": [], "details": []}

        gf_low, gf_high, temp_c, _ = g
        sim = FullyCorrectBuhlmann(gf_low=gf_low, gf_high=gf_high)
        depth = 0.0
        t_sec = 0
        max_sec = 4 * 3600  # 4-hour safety cap

        times_min = [0.0]
        depths_m = [0.0]
        ceilings_m = [0.0]
        viol_times = []
        viol_depths = []
        all_viol_codes = set()
        viol_details = []
        rows = []

        for idx, (name, mode, target_d, rate, dur_min) in enumerate(self.segments, start=1):
            start_sec = t_sec
            seg_sec = 0
            start_depth = depth
            seg_codes = set()
            seg_max_ascent = 0.0
            seg_worst_breach = 0.0
            seg_viol_target = 0.0
            first_viol_t = None

            while t_sec < max_sec:
                t_sec += 1
                seg_sec += 1
                prev_d = depth
                if mode == "RAMP_TO_DEPTH":
                    step_m = rate / 60.0
                    if depth < target_d:
                        depth = min(target_d, depth + step_m)
                    elif depth > target_d:
                        depth = max(target_d, depth - step_m)
                else:
                    depth = target_d

                p_amb = (depth / 10.0) + 1.013
                res = sim.process_diyve_packet(p_amb, temp_c)

                reasons, ascent_rate = _evaluate_step_violations(prev_d, depth, res)
                if reasons:
                    if first_viol_t is None:
                        first_viol_t = t_sec / 60.0
                    viol_times.append(t_sec / 60.0)
                    viol_depths.append(depth)
                    for code, _ in reasons:
                        seg_codes.add(code)
                        all_viol_codes.add(code)
                    seg_max_ascent = max(seg_max_ascent, ascent_rate)
                    if res["ceiling_m"] > 0.0 and depth < res["ceiling_m"]:
                        seg_worst_breach = max(seg_worst_breach, res["ceiling_m"] - depth)
                    if "VIOLATION" in res["timer_status"]:
                        seg_viol_target = max(seg_viol_target, res["target_stop_m"])

                if t_sec % 5 == 0 or reasons:
                    times_min.append(t_sec / 60.0)
                    depths_m.append(depth)
                    ceilings_m.append(res["ceiling_m"])

                done = False
                if mode == "RAMP_TO_DEPTH":
                    done = abs(depth - target_d) < 1e-6
                elif mode == "HOLD_TIME":
                    done = seg_sec >= int(round(dur_min * 60.0))
                elif mode == "HOLD_UNTIL_CLEAR":
                    done = (res["ceiling_m"] <= 0.0 and res["timer_remaining_sec"] == 0) or (
                        seg_sec >= int(round(dur_min * 60.0))
                    )

                if done:
                    break

            dur_s = t_sec - start_sec
            seg_flags = []
            if "FAST_ASCENT" in seg_codes:
                lbl = f"Ascent {seg_max_ascent:.1f} m/min (> {MAX_SAFE_ASCENT_RATE_M_MIN:.0f})"
                seg_flags.append(lbl)
            if "CEILING_BREACH" in seg_codes:
                seg_flags.append(f"Shot through ceiling by {seg_worst_breach:.1f}m")
            if "DECO_VIOLATION" in seg_codes:
                seg_flags.append(f"Violated {seg_viol_target:.0f}m deco stop")

            if seg_flags:
                viol_details.append(f"Step {idx} ({name}): " + "; ".join(seg_flags))

            rows.append({
                "step": idx,
                "name": name,
                "mode": mode,
                "start_depth": start_depth,
                "end_depth": depth,
                "start_str": _fmt_mmss(start_sec),
                "end_str": _fmt_mmss(t_sec),
                "dur_min": dur_s / 60.0,
                "violations": sorted(seg_codes),
                "viol_summary": "; ".join(seg_flags),
                "first_viol_t": first_viol_t,
            })

        max_depth_m = max([r["end_depth"] for r in rows] + [0.0])
        viol_data = {
            "has_violations": bool(all_viol_codes),
            "types": sorted(all_viol_codes),
            "viol_times": viol_times,
            "viol_depths": viol_depths,
            "details": viol_details,
        }
        return rows, times_min, depths_m, ceilings_m, max_depth_m, t_sec, viol_data

    def _format_buddy_text(self, rows, max_depth_m, total_sec, viol_data=None):
        g = self._read_globals()
        gf_low, gf_high, temp_c, _ = g if g else (0.3, 0.7, 14.0, 1)
        has_viol = bool(viol_data and viol_data.get("has_violations"))
        status_str = "⚠️ UNSAFE — VIOLATION DETECTED" if has_viol else "SAFE — NO VIOLATIONS"
        lines = [
            "==========================================================",
            "               BUDDY DIVE PLAN (ZH-L16C)",
            "==========================================================",
            f"GF Low / GF High : {int(round(gf_low*100))}% / {int(round(gf_high*100))}%   |   Water Temp: {temp_c:.1f} °C",
            f"Max Planned Depth: {max_depth_m:.1f} m    |   Total Run Time (TRT): {_fmt_mmss(total_sec)} ({total_sec/60.0:.1f} min)",
            f"Plan Safety Check: {status_str}",
        ]
        if has_viol:
            lines.append("----------------------------------------------------------")
            lines.append("⚠️ VIOLATION WARNINGS:")
            for d in viol_data["details"]:
                lines.append(f"  * {d}")
        lines.extend([
            "----------------------------------------------------------",
            f"{'#':>2}  {'Segment':<18} {'Depth':>6}  {'Start':>5} -> {'End':>5}  {'Dur':>6}  {'Flag'}",
            "----------------------------------------------------------",
        ])
        for r in rows:
            flag = "⚠️ VIOLATION" if r.get("violations") else "OK"
            lines.append(
                f"{r['step']:>2}  {r['name']:<18} {r['end_depth']:>5.1f}m  {r['start_str']:>5} -> {r['end_str']:>5}  {r['dur_min']:>5.1f}m  {flag}"
            )
        lines.append("==========================================================")
        return "\n".join(lines)

    def _build_buddy_figure(self, rows, times_min, depths_m, ceilings_m, max_depth_m, total_sec, viol_data=None):
        fig = Figure(figsize=(8.2, 4.4), dpi=120, facecolor="white")
        ax = fig.add_subplot(111)
        ax.plot(times_min, depths_m, color="#0284c7", linewidth=2.2, label="Planned Depth (m)")
        ax.plot(times_min, ceilings_m, color="#ea580c", linewidth=1.6, linestyle="--", label="Ceiling (m)")

        breach_mask = [c > 0.0 and d < (c - 0.05) for d, c in zip(depths_m, ceilings_m)]
        if any(breach_mask):
            ax.fill_between(
                times_min, depths_m, ceilings_m,
                where=breach_mask, interpolate=True,
                color="#ef4444", alpha=0.28, label="Ceiling Breach Zone",
            )

        if viol_data and viol_data.get("viol_times"):
            # Downsample dense 1Hz markers slightly for clean visual readability
            vt = viol_data["viol_times"]
            vd = viol_data["viol_depths"]
            stride = max(1, len(vt) // 25)
            ax.scatter(
                vt[::stride], vd[::stride],
                color="#dc2626", marker="X", s=44, zorder=6,
                label="Violation (Ascent/Ceiling/Stop)",
            )

        # Mark stop holds and violating segments
        for r in rows:
            if r["mode"] in ("HOLD_TIME", "HOLD_UNTIL_CLEAR") and r["end_depth"] > 0:
                end_t = int(r["end_str"].split(":")[0]) + int(r["end_str"].split(":")[1]) / 60.0
                ax.scatter([end_t], [r["end_depth"]], color="#dc2626" if r.get("violations") else "#0f766e", zorder=5, s=28)
                ax.annotate(
                    f"{r['end_depth']:.0f}m ({r['dur_min']:.1f}m @ {r['end_str']})",
                    xy=(end_t, r["end_depth"]),
                    xytext=(4, -6),
                    textcoords="offset points",
                    fontsize=7.5,
                    color="#0f172a",
                )

        has_viol = bool(viol_data and viol_data.get("has_violations"))
        ax.invert_yaxis()
        ax.set_xlabel("Dive Run Time (min)")
        ax.set_ylabel("Depth (m)")
        if has_viol:
            label_map = {
                "FAST_ASCENT": "Ascent Too Fast",
                "CEILING_BREACH": "Shot Through Ceiling",
                "DECO_VIOLATION": "Deco Stop Violated",
            }
            summary_tags = ", ".join(label_map.get(t, t) for t in viol_data["types"])
            ax.set_title(
                f"⚠️ DIVE PLAN VIOLATION — Max {max_depth_m:.1f}m | TRT {_fmt_mmss(total_sec)}",
                color="#dc2626", fontweight="bold",
            )
            ax.text(
                0.5, 0.97,
                f"⚠️ VIOLATION WARNING: {summary_tags}",
                transform=ax.transAxes,
                ha="center", va="top",
                fontsize=8.5, fontweight="bold", color="#991b1b",
                bbox=dict(boxstyle="round,pad=0.35", facecolor="#fee2e2", edgecolor="#dc2626", linewidth=1.2),
                zorder=10,
            )
        else:
            ax.set_title(f"Buddy Dive Profile — Max {max_depth_m:.1f}m | TRT {_fmt_mmss(total_sec)}")

        top_pad = -6.5 if has_viol else -1.0
        ax.set_ylim(max(10.0, max_depth_m * 1.12), top_pad)
        ax.grid(True, linestyle=":", alpha=0.5)
        ax.legend(loc="lower right", fontsize=8)
        fig.tight_layout()
        return fig

    def open_buddy_plan_modal(self):
        rows, times_min, depths_m, ceilings_m, max_depth_m, total_sec, viol_data = self._compute_plan_schedule()
        if not rows:
            return

        plan_txt = self._format_buddy_text(rows, max_depth_m, total_sec, viol_data)

        win = tk.Toplevel(self.root)
        win.title("Buddy Dive Plan — Steps, Timing & Depth Diagram")
        win.geometry("880x760")
        win.configure(bg="#0f172a")

        top_bar = tk.Frame(win, bg="#1e293b", padx=10, pady=8)
        top_bar.pack(fill=tk.X)

        def copy_plan():
            win.clipboard_clear()
            win.clipboard_append(plan_txt)
            messagebox.showinfo("Copied", "Dive plan copied to clipboard for your buddy.")

        def save_files():
            png_path = filedialog.asksaveasfilename(
                defaultextension=".png",
                initialfile="buddy_dive_plan.png",
                filetypes=[("PNG Diagram", "*.png")],
            )
            if not png_path:
                return
            fig = self._build_buddy_figure(rows, times_min, depths_m, ceilings_m, max_depth_m, total_sec, viol_data)
            fig.savefig(png_path, dpi=150)

            txt_path = os.path.splitext(png_path)[0] + "_schedule.txt"
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(plan_txt + "\n")

            messagebox.showinfo("Exported", f"Saved diagram:\n{png_path}\n\nSaved schedule:\n{txt_path}")

        tk.Button(top_bar, text="📋 Copy Text Plan", command=copy_plan, bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(top_bar, text="💾 Save Diagram + Schedule", command=save_files, bg="#16a34a", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=4).pack(side=tk.LEFT)

        fig = self._build_buddy_figure(rows, times_min, depths_m, ceilings_m, max_depth_m, total_sec, viol_data)
        chart_frame = tk.Frame(win, bg="#1e293b", padx=8, pady=6)
        chart_frame.pack(fill=tk.BOTH, expand=False)
        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        txt_box = tk.Text(win, bg="#020617", fg="#e2e8f0", font=("Consolas", 9), height=15, padx=10, pady=8)
        txt_box.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        txt_box.insert("1.0", plan_txt)
        txt_box.config(state=tk.DISABLED)

    def _refresh_ui(self, res):
        mins, secs = divmod(self.elapsed_sec, 60)
        stage_txt = f"STAGE: {self.stage_label} | RUNTIME: {mins:02d}:{secs:02d}"
        if self.dive_violation_count > 0:
            stage_txt += f" | ⚠️ VIOLATIONS: {self.dive_violation_count}"
            self.lbl_stage.config(text=stage_txt, fg="#fca5a5")
        else:
            self.lbl_stage.config(text=stage_txt, fg="#94a3b8")

        depth_color = "#ef4444" if self.active_violations else "#38bdf8"
        self.hud_cards["depth"].config(text=f"{res['depth_m']:.1f} m", fg=depth_color)
        ndl_color = "#ef4444" if res["ndl_min"] == 0 else ("#facc15" if res["ndl_min"] <= 3 else "#4ade80")
        self.hud_cards["ndl"].config(text=f"{res['ndl_min']} min", fg=ndl_color)
        ceil_breached = res["ceiling_m"] > 0.0 and res["depth_m"] < (res["ceiling_m"] - 0.05)
        self.hud_cards["ceiling"].config(text=f"{res['ceiling_m']:.1f} m", fg="#ef4444" if ceil_breached else "#f97316")
        self.hud_cards["stop"].config(text=f"{res['target_stop_m']:.1f} m")
        self.hud_cards["timer"].config(text=f"{res['timer_remaining_sec']} s")
        self.hud_cards["gf"].config(text=f"{res['gf']:.0f}%")
        self.hud_cards["p_amb"].config(text=f"{res['p_amb']:.3f} bar")
        self.hud_cards["temp"].config(text=f"{res['temp_c']:.1f} °C")

        status = res["timer_status"]
        if self.active_violations:
            warn_msg = "⚠️ VIOLATION: " + " | ".join(self.active_violations)
            self.lbl_status.config(text=warn_msg, fg="#fecaca", bg="#7f1d1d")
            self.hud_frame.config(highlightbackground="#ef4444")
        elif self.dive_violation_count > 0:
            past_types = ", ".join(sorted(self.dive_violation_types))
            self.lbl_status.config(
                text=f"{status}  [⚠️ Past Dive Violations: {past_types}]",
                fg="#fde68a", bg="#451a03",
            )
            self.hud_frame.config(highlightbackground="#f59e0b")
        else:
            if "VIOLATION" in status:
                st_color = "#ef4444"
            elif status == "COUNTING":
                st_color = "#38bdf8"
            elif "PAUSED" in status:
                st_color = "#facc15"
            else:
                st_color = "#4ade80"
            self.lbl_status.config(text=status, fg=st_color, bg="#0f172a")
            self.hud_frame.config(highlightbackground="#38bdf8")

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

        self.line_depth.set_data(self.history_t, self.history_depth)
        self.line_ceil.set_data(self.history_t, self.history_ceiling)
        if self.viol_history_t:
            stride = max(1, len(self.viol_history_t) // 30)
            self.viol_scatter.set_data(self.viol_history_t[::stride], self.viol_history_d[::stride])
        else:
            self.viol_scatter.set_data([], [])

        if self.active_violations:
            self.prof_warn_text.set_text("⚠️ " + " | ".join(self.active_violations))
            self.prof_warn_text.set_visible(True)
        elif self.dive_violation_count > 0:
            self.prof_warn_text.set_text(f"⚠️ {self.dive_violation_count} violation(s) recorded in dive")
            self.prof_warn_text.set_visible(True)
        else:
            self.prof_warn_text.set_visible(False)

        if self.history_t:
            self.ax_prof.set_xlim(0, max(1.0, self.history_t[-1] * 1.05))
            max_d = max(max(self.history_depth), max(self.history_ceiling), 10.0)
            self.ax_prof.set_ylim(max_d * 1.1, -1.0)

        self.canvas.draw_idle()


if __name__ == "__main__":
    root = tk.Tk()
    app = DiveSimulatorGUI(root)
    root.mainloop()