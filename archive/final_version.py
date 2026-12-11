import math

class FullyCorrectBuhlmann:
    def __init__(self, gf_low=0.30, gf_high=0.70):
        self.gf_low = gf_low
        self.gf_high = gf_high
        self.mandatory_safety_stop = False
        # ZH-L16C 參數
        self.half_times = [4.0, 5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3, 77.0, 109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 635.0]
        self.a_coeffs = [1.2599, 1.0000, 0.8618, 0.7562, 0.6667, 0.5933, 0.5282, 0.4701, 0.4187, 0.3745, 0.3374, 0.3049, 0.2739, 0.2457, 0.2220, 0.1931]
        self.b_coeffs = [0.5050, 0.5110, 0.5400, 0.5670, 0.6000, 0.6300, 0.6610, 0.6930, 0.7220, 0.7510, 0.7780, 0.8030, 0.8260, 0.8450, 0.8640, 0.8870]
        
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
            # 採用您指定的精確校正公式
            p_t = p_0 + (p_inspired_n2 - p_0) * (1.0 - math.exp(-k * dt_minutes))
            self.tissue_tensions[i] = p_t

    def dynamic_gf(self,depth):
        gf_low = self.gf_low
        gf_high = self.gf_high
        if depth < 18:
            return gf_high
        if depth >= 18 and depth<30:
            return gf_high - (gf_high-gf_low)* (depth-18)/(30-18)
        if depth >= 30:
            return gf_low
    def calculate_ndl_minutes(self, p_amb,gf):
        """核心修正：將 GF High 納入 NDL 預測公式，確保免減壓極限符合保守度"""
        p_wv = 0.0627
        p_inspired_n2 = (p_amb - p_wv) * self.f_n2
        min_ndl = 999.0

        for i in range(16):
            k = math.log(2) / self.half_times[i]
            p_0 = self.tissue_tensions[i]
            
            # 使用 GF High 縮小海平面允許的最大組織張力
            a = self.a_coeffs[i]
            b = self.b_coeffs[i]
            p_tissue_limit = (a * gf) + (1.013 * (gf * (1.0/b - 1.0) + 1.0))



            # 如果已經超過極限，NDL 歸零
            if p_0 >= p_tissue_limit:
                return 0
            
            # 如果當前吸入的氮氣分壓根本不會讓組織達到極限，該組織永遠不會超載
            if p_inspired_n2 <= p_tissue_limit:
                continue
            # 反對數推導 NDL 分鐘數    
            try:
                fraction = (p_tissue_limit - p_0) / (p_inspired_n2 - p_0)
                t_limit = - (1.0 / k) * math.log(1.0 - fraction)
                if t_limit < min_ndl:
                    min_ndl = t_limit
            except (ValueError, ZeroDivisionError):
                continue
                
        return min(99, max(0, int(min_ndl)))

    def calculate_ceiling_m(self,gf):
        """計算考慮 GF Low 演進到 GF High 的動態安全天花板"""
        max_ceiling_bar = 0.0
        for i in range(16):
            p_tissue = self.tissue_tensions[i]
            a = self.a_coeffs[i]
            b = self.b_coeffs[i]
            
            # 標準 Bühlmann GF 減壓天花板代數式
            p_amb_min = (p_tissue - a * gf) / (gf * (1.0 / b - 1.0) + 1.0)
            if p_amb_min > max_ceiling_bar:
                max_ceiling_bar = p_amb_min
                
        return max(0.0, (max_ceiling_bar - 1.013) * 10.0)

    def process_diyve_packet(self, p_sensor_bar, temperature_c):
        self.update_tissues_1hz(p_sensor_bar)
        
        current_depth_m = (p_sensor_bar - 1.013) * 10.0
        gf = self.dynamic_gf(current_depth_m)

        ceiling_m = self.calculate_ceiling_m(gf)
        ndl_min = self.calculate_ndl_minutes(p_sensor_bar,gf)
        if ndl_min <=3:
            self.mandatory_safety_stop = True

        required_stop_m = max(3.0,math.ceil(ceiling_m / 3.0) * 3.0) if self.mandatory_safety_stop else math.ceil(ceiling_m / 3.0) * 3.0
        
        # --- 三態智慧減壓狀態機 ---
        timer_status = "N/A"
        if required_stop_m > 0:
            if self.current_stop_depth_m != required_stop_m:
                self.current_stop_depth_m = required_stop_m
                self.stop_time_remaining_seconds = 180  # 每站預設 3 分鐘
            
            # 狀態 1：在正確停留窗口內 (+- 1m)
            if abs(current_depth_m - self.current_stop_depth_m) <= 2.0:
                if self.stop_time_remaining_seconds > 0:
                    self.stop_time_remaining_seconds -= 1
                    timer_status = "COUNTING"
                else:
                    timer_status = "STOP CLEAR"
                    self.mandatory_safety_stop = False
            # 狀態 2：衝得太淺，越過天花板危險區 (Violation)
            elif current_depth_m < (self.current_stop_depth_m - 2):
                timer_status = "⚠️ VIOLATION! GO DOWN IMMEDIATELY! ⚠️"
            # 狀態 3：待得太深 (Paused)
            else:
                timer_status = f"PAUSED (Too Deep, Target: {self.current_stop_depth_m}m)"
        else:
            if timer_status != "COUNTING":

                self.current_stop_depth_m = 0.0
                self.stop_time_remaining_seconds = 0
            timer_status = "No Deco Obligation"

        return {
            "depth_m": round(current_depth_m, 1),
            "ndl_min": ndl_min,
            "ceiling_m": round(ceiling_m, 1),
            "target_stop_m": required_stop_m,
            "timer_status": timer_status,
            "timer_remaining_sec": self.stop_time_remaining_seconds
        }

# ==============================================================================
# 修正後的真實數據流模擬
# ==============================================================================
if __name__ == "__main__":
    computer = FullyCorrectBuhlmann(gf_low=0.30, gf_high=0.70)
    #desending in 15 m/mins, to 45 m
    des_rate = 15/60 #m/s
    depth = 0.0
    for sec in range(1,181):
        depth += des_rate
        pressure_amb = (depth/10) + 1 #pressure in bar
        res = computer.process_diyve_packet(pressure_amb, 14.0)
        if sec % 5 == 0:
            print(f"時間: {sec//60:02d}分 {sec%60} | 深度: {res['depth_m']}m | GF-NDL: {res['ndl_min']}分 | 天花板: {res['ceiling_m']}m | 目標減壓站: {res['target_stop_m']}m, status: {res['timer_status']}, timer: {res['timer_remaining_sec']}")
    print("=== 階段 1：45 米深處 (5.5 bar) 停留 5 分鐘 ===")
    for sec in range(1, 301):

        res = computer.process_diyve_packet(5.5, 14.0)
        if sec % 5 == 0:
            print(f"時間: {sec//60:02d}分 {sec%60} | 深度: {res['depth_m']}m | GF-NDL: {res['ndl_min']}分 | 天花板: {res['ceiling_m']}m | 目標減壓站: {res['target_stop_m']}m, status: {res['timer_status']}, timer: {res['timer_remaining_sec']}")

    # 記住此時算出來的正確目標減壓站深度 (應為 21 米)
    correct_stop = res['target_stop_m']

    print(f"\n=== 階段 2：潛水員開始上升 ===")
    asent_rate = 9/60 #m/min
    for sec in range(1, 271):
        # 25 米大約是 3.5 bar
        depth -= asent_rate
        pressure_amb = (depth/10) + 1 #pressure in bar
        res = computer.process_diyve_packet(pressure_amb, 14.0)
        if sec % 5 == 0:
            print(f"時間: {sec//60:02d}分 {sec%60} | 深度: {res['depth_m']}m | GF-NDL: {res['ndl_min']}分 | 天花板: {res['ceiling_m']}m | 目標減壓站: {res['target_stop_m']}m, status: {res['timer_status']}, timer: {res['timer_remaining_sec']}")
    #deco stop
    print(f"\n=== 階段 3：潛水員游到 3 米，進入正確的減壓窗口 ===")
    for sec in range(1,181):
        pressure_amb = (depth/10) + 1 #pressure in bar
        res = computer.process_diyve_packet(pressure_amb, 14.0)
        if sec % 5 == 0:
            print(f"時間: {sec//60:02d}分 {sec%60} | 深度: {res['depth_m']}m | GF-NDL: {res['ndl_min']}分 | 天花板: {res['ceiling_m']}m | 目標減壓站: {res['target_stop_m']}m, status: {res['timer_status']}, timer: {res['timer_remaining_sec']}")

    exit()
    print(f"\n=== 階段 3：潛水員游到 21.2 米，進入正確的減壓窗口 ===")
    for sec in range(1, 41):
        # 21.2 米大約是 3.12 bar
        res = computer.process_diyve_packet(3.12, 16.0)
        if sec % 20 == 0 or sec == 1:
            print(f"時間: {sec}秒 | 深度: {res['depth_m']}m | 狀態: {res['timer_status']} | 剩餘時間: {res['timer_remaining_sec']}秒")

    print(f"\n=== 階段 4：危險模擬！潛水員心急直接衝到 12 米 (嚴重超越 {correct_stop} 米天花板) ===")
    for sec in range(1, 41):
        # 12 米大約是 2.2 bar
        res = computer.process_diyve_packet(2.2, 17.0)
        if sec % 20 == 0 or sec == 1:
            print(f"時間: {sec}秒 | 深度: {res['depth_m']}m | 狀態: {res['timer_status']}")
