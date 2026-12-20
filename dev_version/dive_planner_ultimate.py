import math
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


SURFACE_P_AMB = 1.013
P_WV = 0.0627
MAX_SAFE_ASCENT_RATE_M_MIN = 10.0
MIN_SAFE_PO2 = 0.16

# Textbook Bühlmann ZH-L16C (N2) + ZH-L16 (He) 16-compartment parameters
ZHL16C_N2_HT = [
    5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3, 77.0,
    109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 498.0, 635.0
]
ZHL16C_N2_A = [
    1.1696, 1.0000, 0.8618, 0.7562, 0.6200, 0.5043, 0.4410, 0.4000,
    0.3750, 0.3500, 0.3295, 0.3065, 0.2835, 0.2610, 0.2480, 0.2327
]
ZHL16C_N2_B = [
    0.5578, 0.6514, 0.7222, 0.7825, 0.8126, 0.8434, 0.8693, 0.8910,
    0.9092, 0.9222, 0.9319, 0.9403, 0.9477, 0.9544, 0.9602, 0.9653
]

ZHL16_HE_HT = [
    1.88, 3.02, 4.72, 6.99, 10.21, 14.48, 20.53, 29.11,
    41.20, 55.19, 70.69, 90.34, 115.29, 147.42, 188.24, 240.03
]
ZHL16_HE_A = [
    1.6189, 1.3830, 1.1919, 1.0458, 0.9220, 0.8205, 0.7305, 0.6502,
    0.5950, 0.5545, 0.5333, 0.5189, 0.5181, 0.5176, 0.5172, 0.5119
]
ZHL16_HE_B = [
    0.4770, 0.5747, 0.6527, 0.7223, 0.7582, 0.7957, 0.8279, 0.8553,
    0.8757, 0.8903, 0.8997, 0.9073, 0.9122, 0.9171, 0.9217, 0.9267
]

# Bar colors
N2_COLOR_NORMAL = "#38bdf8"   # Sky blue
HE_COLOR_NORMAL = "#39C5BB"   # Hatsune Miku teal-green
BAR_COLOR_WARN = "#f59e0b"    # Amber (>= 85% of limit)
BAR_COLOR_LIMIT = "#ef4444"   # Red (>= 100% of limit)

GAS_PALETTE = ["#38bdf8", "#34d399", "#fbbf24", "#a78bfa", "#39C5BB", "#f472b6", "#fb923c", "#2dd4bf"]

# Default built-in gas library: dicts with id, name, f_o2, f_he, max_po2, color
def _make_default_gases():
    return [
        {"id": "air", "name": "Air", "f_o2": 0.21, "f_he": 0.00, "max_po2": 1.4, "color": "#38bdf8"},
        {"id": "ean30", "name": "EAN30", "f_o2": 0.30, "f_he": 0.00, "max_po2": 1.4, "color": "#22c55e"},
        {"id": "ean32", "name": "EAN32", "f_o2": 0.32, "f_he": 0.00, "max_po2": 1.4, "color": "#34d399"},
        {"id": "ean50", "name": "EAN50", "f_o2": 0.50, "f_he": 0.00, "max_po2": 1.6, "color": "#fbbf24"},
        {"id": "o2", "name": "O2", "f_o2": 1.00, "f_he": 0.00, "max_po2": 1.6, "color": "#a78bfa"},
        {"id": "tx2135", "name": "Tx21/35", "f_o2": 0.21, "f_he": 0.35, "max_po2": 1.4, "color": "#2dd4bf"},
        {"id": "tx1845", "name": "Tx18/45", "f_o2": 0.18, "f_he": 0.45, "max_po2": 1.4, "color": "#39C5BB"},
    ]

# Quick preset buttons: (label, o2_pct, he_pct, max_po2)
GAS_PRESETS = [
    ("Air 21/0", 21.0, 0.0, 1.4),
    ("EAN30", 30.0, 0.0, 1.4),
    ("EAN32", 32.0, 0.0, 1.4),
    ("EAN50", 50.0, 0.0, 1.6),
    ("O2 100%", 100.0, 0.0, 1.6),
    ("Tx 21/35", 21.0, 35.0, 1.4),
    ("Tx 18/45", 18.0, 45.0, 1.4),
    ("Tx 15/55", 15.0, 55.0, 1.4),
]

# Default Trimix multi-gas deco dive profile: (label, mode, target_depth_m, rate_m_min, duration_min, gas_id)
DEFAULT_SEGMENTS = [
    ("Descend to 55m", "RAMP_TO_DEPTH", 55.0, 18.0, 0.0, "tx1845"),
    ("Bottom Stay 12m", "HOLD_TIME", 55.0, 0.0, 12.0, "tx1845"),
    ("Ascend to 21m", "RAMP_TO_DEPTH", 21.0, 9.0, 0.0, "tx1845"),
    ("Switch EAN50 21m", "HOLD_TIME", 21.0, 0.0, 1.0, "ean50"),
    ("Ascend to 15m", "RAMP_TO_DEPTH", 15.0, 9.0, 0.0, "ean50"),
    ("Deco Stop 15m", "HOLD_TIME", 15.0, 0.0, 2.0, "ean50"),
    ("Ascend to 12m", "RAMP_TO_DEPTH", 12.0, 9.0, 0.0, "ean50"),
    ("Deco Stop 12m", "HOLD_TIME", 12.0, 0.0, 2.0, "ean50"),
    ("Ascend to 9m", "RAMP_TO_DEPTH", 9.0, 9.0, 0.0, "ean50"),
    ("Deco Stop 9m", "HOLD_TIME", 9.0, 0.0, 3.0, "ean50"),
    ("Ascend to 6m", "RAMP_TO_DEPTH", 6.0, 9.0, 0.0, "ean50"),
    ("Switch O2 6m", "HOLD_TIME", 6.0, 0.0, 4.0, "o2"),
    ("Ascend to 3m", "RAMP_TO_DEPTH", 3.0, 9.0, 0.0, "o2"),
    ("Safety/Deco 3m", "HOLD_UNTIL_CLEAR", 3.0, 0.0, 15.0, "o2"),
    ("Surface Ascent", "RAMP_TO_DEPTH", 0.0, 6.0, 0.0, "o2"),
]


def calc_mod_m(f_o2, max_po2):
    if f_o2 <= 0:
        return 999.0
    return max(0.0, (max_po2 / f_o2 - SURFACE_P_AMB) * 10.0)


def calc_end_m(p_amb, f_he):
    # Equivalent Narcotic Depth assuming O2 & N2 narcotic, He non-narcotic
    return max(0.0, (p_amb * (1.0 - f_he) - SURFACE_P_AMB) * 10.0)


def _fmt_gas_tag(gas):
    o2 = round(gas["f_o2"] * 100)
    he = round(gas["f_he"] * 100)
    if he > 0:
        return f"Tx {o2}/{he}"
    if o2 == 100:
        return "O2 (100%)"
    if o2 == 21:
        return "Air (21%)"
    return f"EAN{o2}"


class FullyCorrectBuhlmann:
    """Textbook Bühlmann ZH-L16C Nitrogen (N2) decompression model."""

    def __init__(self, gf_low=0.30, gf_high=0.70, f_n2=0.79):
        self.gf_low = gf_low
        self.gf_high = gf_high
        self.mandatory_safety_stop = False
        self.half_times = list(ZHL16C_N2_HT)
        self.a_coeffs = list(ZHL16C_N2_A)
        self.b_coeffs = list(ZHL16C_N2_B)
        self.f_n2 = f_n2
        self.init_p_n2 = (SURFACE_P_AMB - P_WV) * 0.79
        self.tissue_tensions = [self.init_p_n2] * 16
        self.current_stop_depth_m = 0.0
        self.stop_time_remaining_seconds = 0

    def clone(self):
        cp = FullyCorrectBuhlmann(gf_low=self.gf_low, gf_high=self.gf_high, f_n2=self.f_n2)
        cp.mandatory_safety_stop = self.mandatory_safety_stop
        cp.init_p_n2 = self.init_p_n2
        cp.tissue_tensions = list(self.tissue_tensions)
        cp.current_stop_depth_m = self.current_stop_depth_m
        cp.stop_time_remaining_seconds = self.stop_time_remaining_seconds
        return cp

    def set_gas_fraction(self, f_n2):
        self.f_n2 = max(0.0, min(1.0, float(f_n2)))

    def update_tissues_1hz(self, p_amb):
        p_inspired = max(0.0, p_amb - P_WV) * self.f_n2
        dt_min = 1.0 / 60.0
        for i in range(16):
            k = math.log(2) / self.half_times[i]
            p0 = self.tissue_tensions[i]
            self.tissue_tensions[i] = p0 + (p_inspired - p0) * (1.0 - math.exp(-k * dt_min))

    def compartment_limits(self, gf):
        return [
            (self.a_coeffs[i] * gf) + (SURFACE_P_AMB * (gf * (1.0 / self.b_coeffs[i] - 1.0) + 1.0))
            for i in range(16)
        ]


class FullyCorrectBuhlmannHe:
    """Textbook Bühlmann ZH-L16 Helium (He) decompression model."""

    def __init__(self, gf_low=0.30, gf_high=0.70, f_he=0.0):
        self.gf_low = gf_low
        self.gf_high = gf_high
        self.mandatory_safety_stop = False
        self.half_times = list(ZHL16_HE_HT)
        self.a_coeffs = list(ZHL16_HE_A)
        self.b_coeffs = list(ZHL16_HE_B)
        self.f_he = f_he
        self.init_p_he = 0.0
        self.tissue_tensions = [self.init_p_he] * 16
        self.current_stop_depth_m = 0.0
        self.stop_time_remaining_seconds = 0

    def clone(self):
        cp = FullyCorrectBuhlmannHe(gf_low=self.gf_low, gf_high=self.gf_high, f_he=self.f_he)
        cp.mandatory_safety_stop = self.mandatory_safety_stop
        cp.init_p_he = self.init_p_he
        cp.tissue_tensions = list(self.tissue_tensions)
        cp.current_stop_depth_m = self.current_stop_depth_m
        cp.stop_time_remaining_seconds = self.stop_time_remaining_seconds
        return cp

    def set_gas_fraction(self, f_he):
        self.f_he = max(0.0, min(1.0, float(f_he)))

    def update_tissues_1hz(self, p_amb):
        p_inspired = max(0.0, p_amb - P_WV) * self.f_he
        dt_min = 1.0 / 60.0
        for i in range(16):
            k = math.log(2) / self.half_times[i]
            p0 = self.tissue_tensions[i]
            self.tissue_tensions[i] = p0 + (p_inspired - p0) * (1.0 - math.exp(-k * dt_min))

    def compartment_limits(self, gf):
        return [
            (self.a_coeffs[i] * gf) + (SURFACE_P_AMB * (gf * (1.0 / self.b_coeffs[i] - 1.0) + 1.0))
            for i in range(16)
        ]


class MultiGasBuhlmann:
    """
    Coordinates ZH-L16C (N2) + ZH-L16 (He) using Bühlmann pressure-weighted
    a/b coefficients and Baker Gradient Factors anchored to the first stop depth.
    """

    def __init__(self, gf_low=0.30, gf_high=0.70, f_o2=0.21, f_he=0.0):
        self.gf_low = gf_low
        self.gf_high = gf_high
        self.f_o2 = 0.21
        self.f_he = 0.0
        self.f_n2 = 0.79
        self.n2_model = FullyCorrectBuhlmann(gf_low=gf_low, gf_high=gf_high, f_n2=0.79)
        self.he_model = FullyCorrectBuhlmannHe(gf_low=gf_low, gf_high=gf_high, f_he=0.0)
        self.set_gas_mix(f_o2, f_he)
        self.mandatory_safety_stop = False
        self.first_stop_depth_m = 0.0
        self.current_stop_depth_m = 0.0
        self.stop_time_remaining_seconds = 0

    def set_gas_mix(self, f_o2, f_he=0.0):
        self.f_o2 = max(0.05, min(1.0, float(f_o2)))
        self.f_he = max(0.0, min(1.0 - self.f_o2, float(f_he)))
        self.f_n2 = max(0.0, 1.0 - self.f_o2 - self.f_he)
        self.n2_model.set_gas_fraction(self.f_n2)
        self.he_model.set_gas_fraction(self.f_he)

    def set_gf(self, gf_low, gf_high):
        self.gf_low = max(0.10, min(1.00, float(gf_low)))
        self.gf_high = max(self.gf_low, min(1.00, float(gf_high)))
        self.n2_model.gf_low = self.gf_low
        self.n2_model.gf_high = self.gf_high
        self.he_model.gf_low = self.gf_low
        self.he_model.gf_high = self.gf_high

    def _combined_ab(self, i):
        p_n2 = self.n2_model.tissue_tensions[i]
        p_he = self.he_model.tissue_tensions[i]
        p_tot = p_n2 + p_he
        if p_tot <= 1e-9:
            return self.n2_model.a_coeffs[i], self.n2_model.b_coeffs[i]
        a_mix = (self.n2_model.a_coeffs[i] * p_n2 + self.he_model.a_coeffs[i] * p_he) / p_tot
        b_mix = (self.n2_model.b_coeffs[i] * p_n2 + self.he_model.b_coeffs[i] * p_he) / p_tot
        return a_mix, b_mix

    def calculate_ceiling_m(self, gf):
        max_ceiling_bar = 0.0
        for i in range(16):
            p_tot = self.n2_model.tissue_tensions[i] + self.he_model.tissue_tensions[i]
            a_mix, b_mix = self._combined_ab(i)
            p_amb_min = (p_tot - a_mix * gf) / (gf * (1.0 / b_mix - 1.0) + 1.0)
            if p_amb_min > max_ceiling_bar:
                max_ceiling_bar = p_amb_min
        return max(0.0, (max_ceiling_bar - SURFACE_P_AMB) * 10.0)

    def dynamic_gf(self, depth_m):
        """Linear Baker GF ramp from GF Low at first deco stop depth to GF High at surface (0 m)."""
        if self.first_stop_depth_m <= 0.0:
            return self.gf_high
        if depth_m >= self.first_stop_depth_m:
            return self.gf_low
        frac = max(0.0, min(1.0, depth_m / self.first_stop_depth_m))
        return self.gf_high - (self.gf_high - self.gf_low) * frac

    def calculate_ndl_minutes(self, p_amb, gf):
        p_insp_n2 = max(0.0, p_amb - P_WV) * self.f_n2
        p_insp_he = max(0.0, p_amb - P_WV) * self.f_he

        if self.calculate_ceiling_m(gf) > 0.0:
            return 0

        n2_t = list(self.n2_model.tissue_tensions)
        he_t = list(self.he_model.tissue_tensions)
        exp_n2 = [1.0 - math.exp(-math.log(2) / ht) for ht in self.n2_model.half_times]
        exp_he = [1.0 - math.exp(-math.log(2) / ht) for ht in self.he_model.half_times]

        for minute in range(1, 100):
            for i in range(16):
                n2_t[i] += (p_insp_n2 - n2_t[i]) * exp_n2[i]
                he_t[i] += (p_insp_he - he_t[i]) * exp_he[i]
                p_tot = n2_t[i] + he_t[i]
                if p_tot > 1e-9:
                    a_mix = (self.n2_model.a_coeffs[i] * n2_t[i] + self.he_model.a_coeffs[i] * he_t[i]) / p_tot
                    b_mix = (self.n2_model.b_coeffs[i] * n2_t[i] + self.he_model.b_coeffs[i] * he_t[i]) / p_tot
                else:
                    a_mix, b_mix = self.n2_model.a_coeffs[i], self.n2_model.b_coeffs[i]
                p_limit = (a_mix * gf) + (SURFACE_P_AMB * (gf * (1.0 / b_mix - 1.0) + 1.0))
                if p_tot >= p_limit:
                    return minute - 1
        return 99

    def process_packet(self, p_sensor_bar, temperature_c):
        self.n2_model.update_tissues_1hz(p_sensor_bar)
        self.he_model.update_tissues_1hz(p_sensor_bar)

        current_depth_m = max(0.0, (p_sensor_bar - SURFACE_P_AMB) * 10.0)

        # Anchor first stop depth to deepest required stop at GF Low
        ceil_gf_low = self.calculate_ceiling_m(self.gf_low)
        stop_gf_low = math.ceil(ceil_gf_low / 3.0) * 3.0 if ceil_gf_low > 0.0 else 0.0
        if stop_gf_low > self.first_stop_depth_m:
            self.first_stop_depth_m = stop_gf_low

        gf = self.dynamic_gf(current_depth_m)
        ceiling_m = self.calculate_ceiling_m(gf)
        ndl_min = self.calculate_ndl_minutes(p_sensor_bar, self.gf_high)
        if ndl_min <= 3:
            self.mandatory_safety_stop = True

        ceil_stop = math.ceil(ceiling_m / 3.0) * 3.0 if ceiling_m > 0.0 else 0.0
        required_stop_m = max(3.0, ceil_stop) if self.mandatory_safety_stop else ceil_stop

        # 3-state deco stop state machine
        timer_status = "No Deco Obligation"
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
            elif current_depth_m < (self.current_stop_depth_m - 2.0):
                timer_status = "⚠️ VIOLATION! GO DOWN IMMEDIATELY! ⚠️"
            else:
                timer_status = f"PAUSED (Too Deep, Target: {self.current_stop_depth_m:.0f}m)"
        else:
            self.current_stop_depth_m = 0.0
            self.stop_time_remaining_seconds = 0
            if current_depth_m <= 0.1:
                self.first_stop_depth_m = 0.0

        po2 = p_sensor_bar * self.f_o2
        end_m = calc_end_m(p_sensor_bar, self.f_he)

        return {
            "depth_m": round(current_depth_m, 1),
            "p_amb": round(p_sensor_bar, 3),
            "po2": round(po2, 2),
            "end_m": round(end_m, 1),
            "gf": round(gf * 100.0, 1),
            "temp_c": temperature_c,
            "ndl_min": ndl_min,
            "ceiling_m": round(ceiling_m, 1),
            "target_stop_m": required_stop_m,
            "timer_status": timer_status,
            "timer_remaining_sec": self.stop_time_remaining_seconds,
        }


def _fmt_mmss(total_sec):
    s = max(0, int(round(total_sec)))
    m, rem = divmod(s, 60)
    return f"{m:02d}:{rem:02d}"


def _evaluate_step_violations(prev_depth, curr_depth, res, gas):
    """Return ([(code, detail_text), ...], ascent_rate_m_min)."""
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
            f"Deco stop violated (Target {res['target_stop_m']:.0f}m)",
        ))
    if gas and res["po2"] > gas["max_po2"] + 0.02:
        reasons.append((
            "HIGH_PO2",
            f"PO₂ exceeded on {gas['name']} ({res['po2']:.2f} > {gas['max_po2']:.1f} bar)",
        ))
    if gas and res["po2"] < MIN_SAFE_PO2 - 0.005:
        reasons.append((
            "LOW_PO2",
            f"Hypoxic PO₂ on {gas['name']} ({res['po2']:.2f} < {MIN_SAFE_PO2:.2f} bar)",
        ))
    return reasons, ascent_rate


class DiveSimulatorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("ZH-L16C Ultimate Multi-Gas Dive Computer (Air / Nitrox / Trimix / O₂)")
        self.root.geometry("1440x920")
        self.root.configure(bg="#0f172a")

        self.gas_mixes = _make_default_gases()
        self.segments = [list(s) for s in DEFAULT_SEGMENTS]
        self.active_gas = self._get_gas_by_id(self.segments[0][5])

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

        self.computer = MultiGasBuhlmann(
            gf_low=0.30, gf_high=0.70,
            f_o2=self.active_gas["f_o2"],
            f_he=self.active_gas["f_he"],
        )
        self._build_styles()
        self._build_layout()
        self._refresh_gas_library()
        self._populate_segment_tree()
        self._reset_simulation()

    def _get_gas_by_id(self, gas_id):
        for g in self.gas_mixes:
            if g["id"] == gas_id:
                return g
        return self.gas_mixes[0]

    def _build_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Panel.TFrame", background="#1e293b")
        style.configure("Title.TLabel", background="#1e293b", foreground="#f8fafc", font=("Segoe UI", 9, "bold"))
        style.configure("Treeview", background="#0f172a", foreground="#e2e8f0", fieldbackground="#0f172a", rowheight=21, font=("Consolas", 8))
        style.configure("Treeview.Heading", background="#334155", foreground="#f8fafc", font=("Segoe UI", 8, "bold"))

    def _build_layout(self):
        main = tk.Frame(self.root, bg="#0f172a")
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        left_col = tk.Frame(main, bg="#0f172a", width=515)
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
        top_row.pack(fill=tk.X, pady=(0, 5))
        for idx, (lbl, key) in enumerate([("GF Low %", "gf_low"), ("GF High %", "gf_high"), ("Temp °C", "temp_c"), ("Speed ×", "speed_mult")]):
            tk.Label(top_row, text=lbl, bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 8)).grid(row=0, column=idx * 2, sticky="w", padx=(0, 2))
            tk.Entry(top_row, textvariable=self.vars[key], width=5, bg="#0f172a", fg="#f8fafc", insertbackground="white").grid(row=0, column=idx * 2 + 1, padx=(0, 7))

        # --- Multi-Gas Library + Custom Mix Adder + Presets ---
        gas_box = tk.Frame(box, bg="#0f172a", padx=6, pady=5, highlightbackground="#334155", highlightthickness=1)
        gas_box.pack(fill=tk.X, pady=(0, 6))

        hdr = tk.Frame(gas_box, bg="#0f172a")
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="BREATHING GAS LIBRARY (MOD auto-calc)", bg="#0f172a", fg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        tk.Label(hdr, text="O₂ / He / N₂", bg="#0f172a", fg="#64748b", font=("Consolas", 7)).pack(side=tk.RIGHT)

        self.gas_chips_frame = tk.Frame(gas_box, bg="#0f172a")
        self.gas_chips_frame.pack(fill=tk.X, pady=(3, 4))

        self.new_gas_name = tk.StringVar(value="")
        self.new_gas_o2 = tk.StringVar(value="18")
        self.new_gas_he = tk.StringVar(value="45")
        self.new_gas_po2 = tk.StringVar(value="1.4")
        self.new_gas_n2_lbl = tk.StringVar(value="N₂ 37%")

        add_row = tk.Frame(gas_box, bg="#0f172a")
        add_row.pack(fill=tk.X, pady=(0, 3))

        tk.Label(add_row, text="Name", bg="#0f172a", fg="#94a3b8", font=("Segoe UI", 7)).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=self.new_gas_name, width=8, bg="#1e293b", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT, padx=(2, 5))
        tk.Label(add_row, text="O₂%", bg="#0f172a", fg="#4ade80", font=("Segoe UI", 7, "bold")).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=self.new_gas_o2, width=4, bg="#1e293b", fg="#f8fafc", insertbackground="white", justify="center").pack(side=tk.LEFT, padx=(1, 4))
        tk.Label(add_row, text="He%", bg="#0f172a", fg=HE_COLOR_NORMAL, font=("Segoe UI", 7, "bold")).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=self.new_gas_he, width=4, bg="#1e293b", fg="#f8fafc", insertbackground="white", justify="center").pack(side=tk.LEFT, padx=(1, 4))
        tk.Label(add_row, text="MaxPO₂", bg="#0f172a", fg="#fbbf24", font=("Segoe UI", 7)).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=self.new_gas_po2, width=4, bg="#1e293b", fg="#f8fafc", insertbackground="white", justify="center").pack(side=tk.LEFT, padx=(1, 4))
        self.lbl_n2_bal = tk.Label(add_row, textvariable=self.new_gas_n2_lbl, bg="#0f172a", fg=N2_COLOR_NORMAL, font=("Consolas", 7, "bold"))
        self.lbl_n2_bal.pack(side=tk.LEFT, padx=(2, 4))
        tk.Button(add_row, text="+ Gas", command=self._add_custom_gas, bg="#059669", fg="white", font=("Segoe UI", 7, "bold"), relief=tk.FLAT, padx=6, pady=1).pack(side=tk.RIGHT)

        self.new_gas_o2.trace_add("write", lambda *_: self._update_n2_preview())
        self.new_gas_he.trace_add("write", lambda *_: self._update_n2_preview())

        p_row1 = tk.Frame(gas_box, bg="#0f172a")
        p_row1.pack(fill=tk.X, pady=(1, 2))
        p_row2 = tk.Frame(gas_box, bg="#0f172a")
        p_row2.pack(fill=tk.X)
        for idx, (label, o2_v, he_v, po2_v) in enumerate(GAS_PRESETS):
            target = p_row1 if idx < 5 else p_row2
            btn_bg = "#0e7490" if he_v > 0 else ("#6d28d9" if o2_v >= 99 else ("#15803d" if o2_v > 21 else "#334155"))
            tk.Button(
                target, text=label,
                command=lambda o=o2_v, h=he_v, p=po2_v: self._apply_preset_to_form(o, h, p),
                bg=btn_bg, fg="white", font=("Segoe UI", 7, "bold"),
                relief=tk.FLAT, padx=5, pady=1,
            ).pack(side=tk.LEFT, padx=(0, 3))

        # --- Multi-Segment Planner ---
        ttk.Label(box, text="Multi-Segment Dive & Gas Switch Planner", style="Title.TLabel").pack(anchor="w", pady=(1, 3))

        cols = ("#", "Label", "Gas", "Mode", "D(m)", "Rate", "Min")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", height=6)
        widths = {"#": 24, "Label": 122, "Gas": 64, "Mode": 100, "D(m)": 44, "Rate": 42, "Min": 40}
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=widths[c], anchor="center" if c not in ("Label", "Gas") else "w")
        self.tree.pack(fill=tk.X)
        self.tree.bind("<<TreeviewSelect>>", self._on_select_segment)

        ed = tk.Frame(box, bg="#1e293b")
        ed.pack(fill=tk.X, pady=(5, 3))

        self.seg_name = tk.StringVar(value="Deco Stop 6m")
        self.seg_mode = tk.StringVar(value="HOLD_TIME")
        self.seg_gas = tk.StringVar(value="air")
        self.seg_depth = tk.DoubleVar(value=6.0)
        self.seg_rate = tk.DoubleVar(value=9.0)
        self.seg_dur = tk.DoubleVar(value=3.0)

        tk.Label(ed, text="Name", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 7)).grid(row=0, column=0, sticky="w")
        tk.Entry(ed, textvariable=self.seg_name, width=16, bg="#0f172a", fg="#f8fafc", insertbackground="white").grid(row=0, column=1, padx=(2, 6))
        tk.Label(ed, text="Mode", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 7)).grid(row=0, column=2, sticky="w")
        ttk.Combobox(ed, textvariable=self.seg_mode, values=["RAMP_TO_DEPTH", "HOLD_TIME", "HOLD_UNTIL_CLEAR"], width=16, state="readonly").grid(row=0, column=3, padx=(2, 0))

        tk.Label(ed, text="Gas", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 7)).grid(row=1, column=0, sticky="w", pady=(3, 0))
        self.seg_gas_cb = ttk.Combobox(ed, textvariable=self.seg_gas, width=14, state="readonly")
        self.seg_gas_cb.grid(row=1, column=1, sticky="w", padx=(2, 6), pady=(3, 0))

        tk.Label(ed, text="D/R/Min", bg="#1e293b", fg="#cbd5e1", font=("Segoe UI", 7)).grid(row=1, column=2, sticky="w", pady=(3, 0))
        nums = tk.Frame(ed, bg="#1e293b")
        nums.grid(row=1, column=3, sticky="w", pady=(3, 0))
        tk.Entry(nums, textvariable=self.seg_depth, width=5, bg="#0f172a", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT, padx=(2, 3))
        tk.Entry(nums, textvariable=self.seg_rate, width=5, bg="#0f172a", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT, padx=(0, 3))
        tk.Entry(nums, textvariable=self.seg_dur, width=5, bg="#0f172a", fg="#f8fafc", insertbackground="white").pack(side=tk.LEFT)

        seg_btns = tk.Frame(box, bg="#1e293b")
        seg_btns.pack(fill=tk.X, pady=(3, 3))
        for txt, cmd, bg in [
            ("+ Add", self._add_segment, "#0284c7"),
            ("Update", self._update_segment, "#4f46e5"),
            ("Delete", self._delete_segment, "#b91c1c"),
            ("▲", lambda: self._move_segment(-1), "#334155"),
            ("▼", lambda: self._move_segment(1), "#334155"),
            ("Trimix Preset", self._load_default_preset, "#0e7490"),
        ]:
            tk.Button(seg_btns, text=txt, command=cmd, bg=bg, fg="white", font=("Segoe UI", 8, "bold"), relief=tk.FLAT, padx=6, pady=2).pack(side=tk.LEFT, padx=(0, 4))

        play_row = tk.Frame(box, bg="#1e293b")
        play_row.pack(fill=tk.X, pady=(3, 0))
        self.btn_play = tk.Button(play_row, text="▶ Start", command=self.toggle_play, bg="#16a34a", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=10, pady=3)
        self.btn_play.pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="+1s Step", command=self.step_once, bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="↺ Reset", command=self._reset_simulation, bg="#475569", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(play_row, text="📋 Buddy Plan", command=self.open_buddy_plan_modal, bg="#0d9488", fg="white", font=("Segoe UI", 9, "bold"), relief=tk.FLAT, padx=9, pady=3).pack(side=tk.RIGHT)

    def _update_n2_preview(self):
        try:
            o2 = float(self.new_gas_o2.get())
            he = float(self.new_gas_he.get())
            n2 = 100.0 - o2 - he
            if o2 < 5 or he < 0 or n2 < -1e-6:
                self.new_gas_n2_lbl.set("INVALID")
                self.lbl_n2_bal.config(fg="#ef4444")
            else:
                self.new_gas_n2_lbl.set(f"N₂ {max(0.0, n2):.0f}%")
                self.lbl_n2_bal.config(fg=N2_COLOR_NORMAL)
        except ValueError:
            self.new_gas_n2_lbl.set("N₂ --")
            self.lbl_n2_bal.config(fg="#f59e0b")

    def _apply_preset_to_form(self, o2_pct, he_pct, max_po2):
        o2_str = f"{int(o2_pct)}" if float(o2_pct).is_integer() else f"{o2_pct:.1f}"
        he_str = f"{int(he_pct)}" if float(he_pct).is_integer() else f"{he_pct:.1f}"
        self.new_gas_o2.set(o2_str)
        self.new_gas_he.set(he_str)
        self.new_gas_po2.set(f"{max_po2:.1f}")
        self.new_gas_name.set("")
        # If matching gas already exists in library, select it in the segment editor dropdown
        for g in self.gas_mixes:
            if abs(g["f_o2"] - o2_pct / 100.0) < 1e-4 and abs(g["f_he"] - he_pct / 100.0) < 1e-4:
                self.seg_gas.set(self._gas_display_choice(g))
                return
        self._add_custom_gas()

    def _gas_display_choice(self, g):
        return f"{g['id']} | {g['name']} ({round(g['f_o2']*100)}/{round(g['f_he']*100)})"

    def _selected_seg_gas_id(self):
        val = self.seg_gas.get()
        if " | " in val:
            return val.split(" | ", 1)[0].strip()
        for g in self.gas_mixes:
            if g["id"] == val or g["name"] == val:
                return g["id"]
        return self.gas_mixes[0]["id"]

    def _refresh_gas_library(self):
        for w in self.gas_chips_frame.winfo_children():
            w.destroy()
        row_frame = None
        for idx, g in enumerate(self.gas_mixes):
            if idx % 4 == 0:
                row_frame = tk.Frame(self.gas_chips_frame, bg="#0f172a")
                row_frame.pack(fill=tk.X, pady=(0, 2))
            mod = calc_mod_m(g["f_o2"], g["max_po2"])
            chip = tk.Frame(row_frame, bg="#1e293b", padx=4, pady=1, highlightbackground=g["color"], highlightthickness=1)
            chip.pack(side=tk.LEFT, padx=(0, 4))
            tk.Label(
                chip,
                text=f"{g['name']} ({round(g['f_o2']*100)}/{round(g['f_he']*100)}) MOD {mod:.0f}m",
                bg="#1e293b", fg=g["color"], font=("Consolas", 7, "bold"),
            ).pack(side=tk.LEFT)
            if len(self.gas_mixes) > 1:
                tk.Button(
                    chip, text="×", bg="#1e293b", fg="#94a3b8", relief=tk.FLAT,
                    font=("Segoe UI", 7, "bold"), padx=1, pady=0,
                    command=lambda gid=g["id"]: self._remove_gas(gid),
                ).pack(side=tk.LEFT, padx=(2, 0))

        choices = [self._gas_display_choice(g) for g in self.gas_mixes]
        self.seg_gas_cb["values"] = choices
        curr_id = self._selected_seg_gas_id()
        self.seg_gas.set(self._gas_display_choice(self._get_gas_by_id(curr_id)))

    def _add_custom_gas(self):
        try:
            o2_pct = float(self.new_gas_o2.get())
            he_pct = float(self.new_gas_he.get())
            max_po2 = float(self.new_gas_po2.get())
        except ValueError:
            messagebox.showerror("Invalid Gas", "Enter valid numeric values for O2%, He%, and Max PO₂.")
            return
        if o2_pct < 5 or o2_pct > 100 or he_pct < 0 or (o2_pct + he_pct) > 100.0 + 1e-6:
            messagebox.showerror("Invalid Gas", "O2% must be 5–100, He% >= 0, and O2% + He% <= 100%.")
            return
        if max_po2 < 0.8 or max_po2 > 1.8:
            messagebox.showerror("Invalid Max PO₂", "Max PO₂ must be between 0.8 and 1.8 bar.")
            return

        name = self.new_gas_name.get().strip()
        if not name:
            if he_pct > 0:
                name = f"Tx{round(o2_pct)}/{round(he_pct)}"
            elif o2_pct >= 99.5:
                name = "O2"
            elif abs(o2_pct - 21.0) < 0.1:
                name = "Air"
            else:
                name = f"EAN{round(o2_pct)}"
        gid = f"{''.join(ch for ch in name.lower() if ch.isalnum())}_{len(self.gas_mixes)}"
        color = GAS_PALETTE[len(self.gas_mixes) % len(GAS_PALETTE)]
        new_g = {
            "id": gid, "name": name,
            "f_o2": o2_pct / 100.0, "f_he": he_pct / 100.0,
            "max_po2": max_po2, "color": color,
        }
        self.gas_mixes.append(new_g)
        self.new_gas_name.set("")
        self._refresh_gas_library()
        self.seg_gas.set(self._gas_display_choice(new_g))

    def _remove_gas(self, gid):
        if len(self.gas_mixes) <= 1:
            return
        self.gas_mixes = [g for g in self.gas_mixes if g["id"] != gid]
        fallback_id = self.gas_mixes[0]["id"]
        for seg in self.segments:
            if seg[5] == gid:
                seg[5] = fallback_id
        self._refresh_gas_library()
        self._populate_segment_tree()

    def _populate_segment_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for idx, (name, mode, depth_m, rate, dur, gid) in enumerate(self.segments, start=1):
            g = self._get_gas_by_id(gid)
            short_mode = mode.replace("RAMP_TO_DEPTH", "RAMP").replace("HOLD_UNTIL_CLEAR", "CLEAR").replace("HOLD_TIME", "HOLD")
            self.tree.insert("", tk.END, values=(idx, name, g["name"], short_mode, f"{depth_m:.1f}", f"{rate:.1f}", f"{dur:.1f}"))

    def _on_select_segment(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        name, mode, depth_m, rate, dur, gid = self.segments[idx]
        self.seg_name.set(name)
        self.seg_mode.set(mode)
        self.seg_depth.set(depth_m)
        self.seg_rate.set(rate)
        self.seg_dur.set(dur)
        self.seg_gas.set(self._gas_display_choice(self._get_gas_by_id(gid)))

    def _form_segment_tuple(self):
        try:
            return [
                self.seg_name.get().strip() or "Segment",
                self.seg_mode.get(),
                max(0.0, float(self.seg_depth.get())),
                max(0.1, float(self.seg_rate.get())),
                max(0.1, float(self.seg_dur.get())),
                self._selected_seg_gas_id(),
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
        self.gas_mixes = _make_default_gases()
        self.segments = [list(s) for s in DEFAULT_SEGMENTS]
        self._refresh_gas_library()
        self._populate_segment_tree()
        self._reset_simulation()

    def _build_dive_computer_hud(self, parent):
        self.hud_frame = tk.Frame(parent, bg="#020617", highlightbackground="#38bdf8", highlightthickness=2, padx=10, pady=8)
        self.hud_frame.pack(fill=tk.BOTH, expand=True)

        top = tk.Frame(self.hud_frame, bg="#020617")
        top.pack(fill=tk.X)
        tk.Label(top, text="DIVE COMPUTER HUD", bg="#020617", fg="#38bdf8", font=("Consolas", 11, "bold")).pack(side=tk.LEFT)
        self.lbl_gas_badge = tk.Label(top, text="Tx 18/45", bg="#0f172a", fg=HE_COLOR_NORMAL, font=("Consolas", 9, "bold"), padx=7, pady=1, highlightbackground=HE_COLOR_NORMAL, highlightthickness=1)
        self.lbl_gas_badge.pack(side=tk.RIGHT)

        self.lbl_stage = tk.Label(self.hud_frame, text="STAGE: IDLE | RUNTIME: 00:00", bg="#020617", fg="#94a3b8", font=("Consolas", 8))
        self.lbl_stage.pack(anchor="w", pady=(1, 5))

        grid = tk.Frame(self.hud_frame, bg="#020617")
        grid.pack(fill=tk.X)

        self.hud_cards = {}
        metrics = [
            ("DEPTH", "depth", "0.0 m", "#38bdf8"),
            ("GF-NDL", "ndl", "99 min", "#4ade80"),
            ("PO₂", "po2", "0.18 bar", "#4ade80"),
            ("CEILING", "ceiling", "0.0 m", "#f97316"),
            ("TARGET STOP", "stop", "0.0 m", "#facc15"),
            ("STOP TIMER", "timer", "0 s", "#e2e8f0"),
            ("ACTIVE GF", "gf", "70%", "#c084fc"),
            ("END (NARC)", "end", "0.0 m", "#2dd4bf"),
            ("P_AMB", "p_amb", "1.013 bar", "#94a3b8"),
        ]
        for idx, (title, key, default_txt, color) in enumerate(metrics):
            r, c = divmod(idx, 3)
            cell = tk.Frame(grid, bg="#0f172a", padx=6, pady=4)
            cell.grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
            grid.columnconfigure(c, weight=1)
            tk.Label(cell, text=title, bg="#0f172a", fg="#64748b", font=("Consolas", 7, "bold")).pack(anchor="w")
            val_lbl = tk.Label(cell, text=default_txt, bg="#0f172a", fg=color, font=("Consolas", 11, "bold"))
            val_lbl.pack(anchor="w")
            self.hud_cards[key] = val_lbl

        tk.Label(self.hud_frame, text="DECO / GAS / SAFETY STATUS", bg="#020617", fg="#64748b", font=("Consolas", 7, "bold")).pack(anchor="w", pady=(5, 2))
        self.lbl_status = tk.Label(self.hud_frame, text="No Deco Obligation", bg="#0f172a", fg="#4ade80", font=("Consolas", 8, "bold"), wraplength=475, justify="left", padx=8, pady=5)
        self.lbl_status.pack(fill=tk.X)

    def _build_charts(self, parent):
        self.fig = Figure(figsize=(8.8, 8.0), dpi=100, facecolor="#1e293b")
        gs = self.fig.add_gridspec(2, 1, height_ratios=[2.1, 1.0], hspace=0.38)

        self.ax_comp = self.fig.add_subplot(gs[0])
        self.ax_comp.set_facecolor("#0f172a")
        comp_labels = [f"T{i+1}\n({int(h)}m)" if h >= 1 else f"T{i+1}\n({h}m)" for i, h in enumerate(ZHL16C_N2_HT)]
        x_pos = list(range(16))
        bar_w = 0.36
        self.bars_n2 = self.ax_comp.bar([x - 0.19 for x in x_pos], [0.75] * 16, color=N2_COLOR_NORMAL, width=bar_w, label="Tissue N₂ Tension (bar)")
        self.bars_he = self.ax_comp.bar([x + 0.19 for x in x_pos], [0.0] * 16, color=HE_COLOR_NORMAL, width=bar_w, label="Tissue He Tension (bar)")
        self.limit_line_n2, = self.ax_comp.plot(x_pos, [2.0] * 16, color="#f43f5e", marker="o", linewidth=1.6, markersize=3.5, label="N₂ Limit @ GF (bar)")
        self.limit_line_he, = self.ax_comp.plot(x_pos, [2.5] * 16, color="#2dd4bf", marker="s", linestyle="--", linewidth=1.5, markersize=3.2, label="He Limit @ GF (bar)")

        self.ax_comp.set_xticks(x_pos)
        self.ax_comp.set_xticklabels(comp_labels, color="#e2e8f0", fontsize=7.5)
        self.ax_comp.set_ylabel("Inert Gas Pressure (bar)", color="#e2e8f0", fontsize=9)
        self.ax_comp.set_title("ZH-L16C 16 Tissue Compartments (Live N₂ & He Tensions vs. GF Limits)", color="#f8fafc", fontsize=11, fontweight="bold")
        self.ax_comp.tick_params(axis="y", colors="#cbd5e1")
        self.ax_comp.set_ylim(0, 5.0)
        self.ax_comp.grid(axis="y", linestyle="--", alpha=0.25, color="#94a3b8")
        self.ax_comp.legend(loc="upper right", ncol=2, facecolor="#020617", edgecolor="#334155", labelcolor="#f8fafc", fontsize=7.5)

        self.ax_prof = self.fig.add_subplot(gs[1])
        self.ax_prof.set_facecolor("#0f172a")
        self.line_depth, = self.ax_prof.plot([], [], color="#38bdf8", linewidth=1.8, label="Depth (m)")
        self.line_ceil, = self.ax_prof.plot([], [], color="#f97316", linewidth=1.6, linestyle="--", label="Ceiling (m)")
        self.viol_scatter, = self.ax_prof.plot([], [], linestyle="None", color="#ef4444", marker="X", markersize=7, zorder=6, label="Violation / PO₂")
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
            gf_high = max(gf_low, min(1.00, float(self.vars["gf_high"].get()) / 100.0))
            temp_c = float(self.vars["temp_c"].get())
            speed_mult = max(1, min(180, int(self.vars["speed_mult"].get())))
            return gf_low, gf_high, temp_c, speed_mult
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter valid numeric global parameters.")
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
        self.active_gas = self._get_gas_by_id(self.segments[0][5]) if self.segments else self.gas_mixes[0]
        self.computer = MultiGasBuhlmann(gf_low=gf_low, gf_high=gf_high, f_o2=self.active_gas["f_o2"], f_he=self.active_gas["f_he"])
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
            "depth_m": 0.0, "p_amb": SURFACE_P_AMB,
            "po2": round(SURFACE_P_AMB * self.active_gas["f_o2"], 2),
            "end_m": 0.0, "gf": round(self.computer.dynamic_gf(0.0) * 100.0, 1),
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
            return (ceiling_m <= 0.0 and stop_rem_sec == 0) or (self.seg_elapsed_sec >= int(round(dur_min * 60.0)))
        return False

    def step_once(self):
        g = self._read_globals()
        if g is None:
            return
        gf_low, gf_high, temp_c, _ = g
        self.computer.set_gf(gf_low, gf_high)

        self.elapsed_sec += 1
        self.seg_elapsed_sec += 1
        prev_depth = self.current_depth

        if self.seg_idx < len(self.segments):
            name, mode, target_d, rate, _, gid = self.segments[self.seg_idx]
            self.active_gas = self._get_gas_by_id(gid)
            self.computer.set_gas_mix(self.active_gas["f_o2"], self.active_gas["f_he"])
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

        p_amb = (self.current_depth / 10.0) + SURFACE_P_AMB
        res = self.computer.process_packet(p_amb, temp_c)

        reasons, _ = _evaluate_step_violations(prev_depth, self.current_depth, res, self.active_gas)
        self.active_violations = [msg for _, msg in reasons]
        if reasons:
            self.dive_violation_count += 1
            for code, _ in reasons:
                self.dive_violation_types.add(code)
            self.viol_history_t.append(self.elapsed_sec / 60.0)
            self.viol_history_d.append(self.current_depth)

        if self.seg_idx < len(self.segments):
            _, mode, target_d, _, dur_min, _ = self.segments[self.seg_idx]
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
        g = self._read_globals()
        if g is None or not self.segments:
            return [], [], [], [], 0.0, 0, {"has_violations": False, "types": [], "viol_times": [], "viol_depths": [], "details": [], "used_gases": []}

        gf_low, gf_high, temp_c, _ = g
        first_gas = self._get_gas_by_id(self.segments[0][5])
        sim = MultiGasBuhlmann(gf_low=gf_low, gf_high=gf_high, f_o2=first_gas["f_o2"], f_he=first_gas["f_he"])
        depth = 0.0
        t_sec = 0
        max_sec = 4 * 3600

        times_min, depths_m, ceilings_m = [0.0], [0.0], [0.0]
        viol_times, viol_depths = [], []
        all_viol_codes, viol_details, used_gases = set(), [], []
        seen_gas_ids = set()
        rows = []

        for idx, (name, mode, target_d, rate, dur_min, gid) in enumerate(self.segments, start=1):
            gas = self._get_gas_by_id(gid)
            sim.set_gas_mix(gas["f_o2"], gas["f_he"])
            if gid not in seen_gas_ids:
                seen_gas_ids.add(gid)
                used_gases.append(f"{_fmt_gas_tag(gas)} (MOD {calc_mod_m(gas['f_o2'], gas['max_po2']):.0f}m)")

            start_sec = t_sec
            seg_sec = 0
            seg_codes = set()
            seg_max_ascent = seg_worst_breach = seg_viol_target = seg_max_po2 = 0.0
            seg_min_po2 = 99.0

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

                p_amb = (depth / 10.0) + SURFACE_P_AMB
                res = sim.process_packet(p_amb, temp_c)
                seg_max_po2 = max(seg_max_po2, res["po2"])
                seg_min_po2 = min(seg_min_po2, res["po2"])

                reasons, ascent_rate = _evaluate_step_violations(prev_d, depth, res, gas)
                if reasons:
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
                    done = (res["ceiling_m"] <= 0.0 and res["timer_remaining_sec"] == 0) or (seg_sec >= int(round(dur_min * 60.0)))
                if done:
                    break

            seg_flags = []
            if "FAST_ASCENT" in seg_codes:
                seg_flags.append(f"Ascent {seg_max_ascent:.1f} m/min (> {MAX_SAFE_ASCENT_RATE_M_MIN:.0f})")
            if "CEILING_BREACH" in seg_codes:
                seg_flags.append(f"Shot through ceiling by {seg_worst_breach:.1f}m")
            if "DECO_VIOLATION" in seg_codes:
                seg_flags.append(f"Violated {seg_viol_target:.0f}m deco stop")
            if "HIGH_PO2" in seg_codes:
                seg_flags.append(f"PO₂ {seg_max_po2:.2f} > {gas['max_po2']:.1f} bar on {gas['name']}")
            if "LOW_PO2" in seg_codes:
                seg_flags.append(f"Hypoxic PO₂ {seg_min_po2:.2f} < {MIN_SAFE_PO2:.2f} bar on {gas['name']}")
            if seg_flags:
                viol_details.append(f"Step {idx} ({name}): " + "; ".join(seg_flags))

            rows.append({
                "step": idx, "name": name, "mode": mode, "gas_name": gas["name"],
                "end_depth": depth, "start_str": _fmt_mmss(start_sec), "end_str": _fmt_mmss(t_sec),
                "dur_min": (t_sec - start_sec) / 60.0, "violations": sorted(seg_codes),
            })

        max_depth_m = max([r["end_depth"] for r in rows] + [0.0])
        viol_data = {
            "has_violations": bool(all_viol_codes), "types": sorted(all_viol_codes),
            "viol_times": viol_times, "viol_depths": viol_depths,
            "details": viol_details, "used_gases": used_gases,
        }
        return rows, times_min, depths_m, ceilings_m, max_depth_m, t_sec, viol_data

    def _format_buddy_text(self, rows, max_depth_m, total_sec, viol_data):
        g = self._read_globals()
        gf_low, gf_high, temp_c, _ = g if g else (0.3, 0.7, 14.0, 1)
        has_viol = bool(viol_data and viol_data.get("has_violations"))
        status_str = "⚠️ UNSAFE — VIOLATION DETECTED" if has_viol else "SAFE — NO VIOLATIONS"
        lines = [
            "======================================================================",
            "        ULTIMATE MULTI-GAS BUDDY DIVE PLAN (ZH-L16C N₂ + He)",
            "======================================================================",
            f"GF Low / GF High : {int(round(gf_low*100))}% / {int(round(gf_high*100))}%   |   Water Temp: {temp_c:.1f} °C",
            f"Max Planned Depth: {max_depth_m:.1f} m    |   Total Run Time (TRT): {_fmt_mmss(total_sec)} ({total_sec/60.0:.1f} min)",
            f"Gases Used       : {' | '.join(viol_data.get('used_gases', []))}",
            f"Plan Safety Check: {status_str}",
        ]
        if has_viol:
            lines.append("----------------------------------------------------------------------")
            lines.append("⚠️ VIOLATION WARNINGS:")
            for d in viol_data["details"]:
                lines.append(f"  * {d}")
        lines.extend([
            "----------------------------------------------------------------------",
            f"{'#':>2}  {'Segment':<18} {'Gas':<8} {'Depth':>6}  {'Start':>5} -> {'End':>5}  {'Dur':>6}  Flag",
            "----------------------------------------------------------------------",
        ])
        for r in rows:
            flag = "⚠️ VIOLATION" if r["violations"] else "OK"
            lines.append(
                f"{r['step']:>2}  {r['name']:<18} {r['gas_name']:<8} {r['end_depth']:>5.1f}m  {r['start_str']:>5} -> {r['end_str']:>5}  {r['dur_min']:>5.1f}m  {flag}"
            )
        lines.append("======================================================================")
        return "\n".join(lines)

    def _build_buddy_figure(self, rows, times_min, depths_m, ceilings_m, max_depth_m, total_sec, viol_data):
        fig = Figure(figsize=(8.4, 4.4), dpi=120, facecolor="white")
        ax = fig.add_subplot(111)
        ax.plot(times_min, depths_m, color="#0284c7", linewidth=2.2, label="Planned Depth (m)")
        ax.plot(times_min, ceilings_m, color="#ea580c", linewidth=1.6, linestyle="--", label="Ceiling (m)")

        breach_mask = [c > 0.0 and d < (c - 0.05) for d, c in zip(depths_m, ceilings_m)]
        if any(breach_mask):
            ax.fill_between(times_min, depths_m, ceilings_m, where=breach_mask, interpolate=True, color="#ef4444", alpha=0.25, label="Ceiling Breach Zone")

        if viol_data["viol_times"]:
            vt, vd = viol_data["viol_times"], viol_data["viol_depths"]
            stride = max(1, len(vt) // 25)
            ax.scatter(vt[::stride], vd[::stride], color="#dc2626", marker="X", s=44, zorder=6, label="Violation / PO₂")

        for r in rows:
            if r["mode"] in ("HOLD_TIME", "HOLD_UNTIL_CLEAR") and r["end_depth"] > 0:
                end_t = int(r["end_str"].split(":")[0]) + int(r["end_str"].split(":")[1]) / 60.0
                ax.scatter([end_t], [r["end_depth"]], color="#dc2626" if r["violations"] else "#0f766e", zorder=5, s=26)
                ax.annotate(f"{r['end_depth']:.0f}m {r['gas_name']} ({r['dur_min']:.1f}m)", xy=(end_t, r["end_depth"]), xytext=(4, -6), textcoords="offset points", fontsize=7.0, color="#0f172a")

        has_viol = viol_data["has_violations"]
        ax.invert_yaxis()
        ax.set_xlabel("Dive Run Time (min)")
        ax.set_ylabel("Depth (m)")
        if has_viol:
            ax.set_title(f"⚠️ DIVE PLAN VIOLATION — Max {max_depth_m:.1f}m | TRT {_fmt_mmss(total_sec)}", color="#dc2626", fontweight="bold")
        else:
            ax.set_title(f"Ultimate Multi-Gas Buddy Profile — Max {max_depth_m:.1f}m | TRT {_fmt_mmss(total_sec)}")
        ax.set_ylim(max(10.0, max_depth_m * 1.12), -2.5)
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
        win.title("Ultimate Multi-Gas Buddy Dive Plan")
        win.geometry("920x780")
        win.configure(bg="#0f172a")

        top_bar = tk.Frame(win, bg="#1e293b", padx=10, pady=8)
        top_bar.pack(fill=tk.X)

        def copy_plan():
            win.clipboard_clear()
            win.clipboard_append(plan_txt)
            messagebox.showinfo("Copied", "Dive plan copied to clipboard.")

        def save_files():
            png_path = filedialog.asksaveasfilename(defaultextension=".png", initialfile="ultimate_buddy_dive_plan.png", filetypes=[("PNG Diagram", "*.png")])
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

        txt_box = tk.Text(win, bg="#020617", fg="#e2e8f0", font=("Consolas", 9), height=16, padx=10, pady=8)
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

        self.lbl_gas_badge.config(
            text=_fmt_gas_tag(self.active_gas),
            fg=self.active_gas["color"],
            highlightbackground=self.active_gas["color"],
        )

        self.hud_cards["depth"].config(text=f"{res['depth_m']:.1f} m", fg="#ef4444" if self.active_violations else "#38bdf8")
        ndl_color = "#ef4444" if res["ndl_min"] == 0 else ("#facc15" if res["ndl_min"] <= 3 else "#4ade80")
        self.hud_cards["ndl"].config(text=f"{res['ndl_min']} min", fg=ndl_color)

        po2_bad = res["po2"] > self.active_gas["max_po2"] + 0.01 or res["po2"] < MIN_SAFE_PO2 - 0.005
        po2_color = "#ef4444" if po2_bad else ("#f59e0b" if res["po2"] > 1.4 else "#4ade80")
        self.hud_cards["po2"].config(text=f"{res['po2']:.2f} bar", fg=po2_color)

        ceil_breached = res["ceiling_m"] > 0.0 and res["depth_m"] < (res["ceiling_m"] - 0.05)
        self.hud_cards["ceiling"].config(text=f"{res['ceiling_m']:.1f} m", fg="#ef4444" if ceil_breached else "#f97316")
        self.hud_cards["stop"].config(text=f"{res['target_stop_m']:.1f} m")
        self.hud_cards["timer"].config(text=f"{res['timer_remaining_sec']} s")
        self.hud_cards["gf"].config(text=f"{res['gf']:.0f}%")
        self.hud_cards["end"].config(text=f"{res['end_m']:.1f} m")
        self.hud_cards["p_amb"].config(text=f"{res['p_amb']:.3f} bar")

        status = res["timer_status"]
        if self.active_violations:
            self.lbl_status.config(text="⚠️ VIOLATION: " + " | ".join(self.active_violations), fg="#fecaca", bg="#7f1d1d")
            self.hud_frame.config(highlightbackground="#ef4444")
        elif self.dive_violation_count > 0:
            past = ", ".join(sorted(self.dive_violation_types))
            self.lbl_status.config(text=f"{status}  [⚠️ Past: {past}]", fg="#fde68a", bg="#451a03")
            self.hud_frame.config(highlightbackground="#f59e0b")
        else:
            st_color = "#38bdf8" if status == "COUNTING" else ("#facc15" if "PAUSED" in status else "#4ade80")
            self.lbl_status.config(text=status, fg=st_color, bg="#0f172a")
            self.hud_frame.config(highlightbackground="#38bdf8")

        active_gf = self.computer.dynamic_gf(self.current_depth)
        limits_n2 = self.computer.n2_model.compartment_limits(active_gf)
        limits_he = self.computer.he_model.compartment_limits(active_gf)
        tensions_n2 = self.computer.n2_model.tissue_tensions
        tensions_he = self.computer.he_model.tissue_tensions

        max_val = max(max(tensions_n2), max(tensions_he), max(limits_n2), max(limits_he), 2.5)
        self.ax_comp.set_ylim(0, max_val * 1.15)
        self.limit_line_n2.set_ydata(limits_n2)
        self.limit_line_he.set_ydata(limits_he)

        for bar, p_n2, lim in zip(self.bars_n2, tensions_n2, limits_n2):
            bar.set_height(p_n2)
            bar.set_color(BAR_COLOR_LIMIT if p_n2 >= lim else (BAR_COLOR_WARN if p_n2 >= lim * 0.85 else N2_COLOR_NORMAL))

        for bar, p_he, lim in zip(self.bars_he, tensions_he, limits_he):
            bar.set_height(p_he)
            bar.set_color(BAR_COLOR_LIMIT if p_he >= lim else (BAR_COLOR_WARN if p_he >= lim * 0.85 else HE_COLOR_NORMAL))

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
            self.prof_warn_text.set_text(f"⚠️ {self.dive_violation_count} violation(s) recorded")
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