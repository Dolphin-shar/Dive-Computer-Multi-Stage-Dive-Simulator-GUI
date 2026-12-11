import math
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
