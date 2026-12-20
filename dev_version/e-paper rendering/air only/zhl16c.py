"""Bühlmann ZH-L16C decompression core for MicroPython.

References:
- Wikipedia: Bühlmann decompression algorithm (ZH-L16C parameters, bar/minute units)
  https://en.wikipedia.org/wiki/B%C3%BChlmann_decompression_algorithm
"""

import math


# ZH-L16C Parameters (bar, minute units) from Wikipedia
N2_HALF_TIMES = (
    5.0, 8.0, 12.5, 18.5, 27.0, 38.3, 54.3, 77.0,
    109.0, 146.0, 187.0, 239.0, 305.0, 390.0, 498.0, 635.0,
)
N2_A = (
    1.1696, 1.0, 0.8618, 0.7562, 0.62, 0.5043, 0.441, 0.4,
    0.375, 0.35, 0.3295, 0.3065, 0.2835, 0.261, 0.248, 0.2327,
)
N2_B = (
    0.5578, 0.6514, 0.7222, 0.7825, 0.8126, 0.8434, 0.8693, 0.8910,
    0.9092, 0.9222, 0.9319, 0.9403, 0.9477, 0.9544, 0.9602, 0.9653,
)

HE_HALF_TIMES = (
    1.88, 3.02, 4.72, 6.99, 10.21, 14.48, 20.53, 29.11,
    41.20, 55.19, 70.69, 90.34, 115.29, 147.42, 188.24, 240.03,
)
HE_A = (
    1.6189, 1.383, 1.1919, 1.0458, 0.922, 0.8205, 0.7305, 0.6502,
    0.595, 0.5545, 0.5333, 0.5189, 0.5181, 0.5176, 0.5172, 0.5119,
)
HE_B = (
    0.4770, 0.5747, 0.6527, 0.7223, 0.7582, 0.7957, 0.8279, 0.8553,
    0.8757, 0.8903, 0.8997, 0.9073, 0.9122, 0.9171, 0.9217, 0.9267,
)

P_H2O_BAR = 0.0627  # Water vapor pressure at 37 C (bar)
LN2 = math.log(2.0)


class ZHL16C:
    """16-compartment Bühlmann ZH-L16C tissue model with Gradient Factors."""

    def __init__(self, surface_bar=1.01325, f_n2=0.79, f_he=0.0, gf_low=0.30, gf_high=0.85):
        self.surface_bar = surface_bar
        self.gf_low = gf_low
        self.gf_high = gf_high

        # Initialize compartments equilibrated at surface air (79% N2, 0% He)
        p_alv_n2_init = max(0.0, (surface_bar - P_H2O_BAR) * f_n2)
        p_alv_he_init = max(0.0, (surface_bar - P_H2O_BAR) * f_he)
        self.p_n2 = [p_alv_n2_init] * 16
        self.p_he = [p_alv_he_init] * 16

        self._k_n2 = [LN2 / h for h in N2_HALF_TIMES]
        self._k_he = [LN2 / h for h in HE_HALF_TIMES]

    @staticmethod
    def alveolar_pressure(p_amb_bar, gas_fraction):
        return max(0.0, (p_amb_bar - P_H2O_BAR) * gas_fraction)

    def update(self, p_amb_bar, dt_min, f_n2=0.79, f_he=0.0, p_amb_start_bar=None):
        """Advance all 16 tissue compartments by dt_min using Haldane or Schreiner."""
        if dt_min <= 0.0:
            return

        if p_amb_start_bar is None or abs(p_amb_bar - p_amb_start_bar) < 1e-6:
            p_alv_n2 = self.alveolar_pressure(p_amb_bar, f_n2)
            p_alv_he = self.alveolar_pressure(p_amb_bar, f_he)
            for i in range(16):
                e_n2 = math.exp(-self._k_n2[i] * dt_min)
                self.p_n2[i] = p_alv_n2 + (self.p_n2[i] - p_alv_n2) * e_n2
                if f_he > 0.0 or self.p_he[i] > 0.0:
                    e_he = math.exp(-self._k_he[i] * dt_min)
                    self.p_he[i] = p_alv_he + (self.p_he[i] - p_alv_he) * e_he
        else:
            # Schreiner equation for linear ambient pressure change
            rate_bar_min = (p_amb_bar - p_amb_start_bar) / dt_min
            p_alv_n2_0 = self.alveolar_pressure(p_amb_start_bar, f_n2)
            p_alv_he_0 = self.alveolar_pressure(p_amb_start_bar, f_he)
            r_n2 = rate_bar_min * f_n2
            r_he = rate_bar_min * f_he
            for i in range(16):
                kn = self._k_n2[i]
                en = math.exp(-kn * dt_min)
                self.p_n2[i] = (
                    p_alv_n2_0
                    + r_n2 * (dt_min - 1.0 / kn)
                    - (p_alv_n2_0 - self.p_n2[i] - r_n2 / kn) * en
                )
                if f_he > 0.0 or self.p_he[i] > 0.0:
                    kh = self._k_he[i]
                    eh = math.exp(-kh * dt_min)
                    self.p_he[i] = (
                        p_alv_he_0
                        + r_he * (dt_min - 1.0 / kh)
                        - (p_alv_he_0 - self.p_he[i] - r_he / kh) * eh
                    )

    def _combined_ab(self, idx):
        p_tot = self.p_n2[idx] + self.p_he[idx]
        if p_tot <= 1e-9 or self.p_he[idx] <= 1e-9:
            return N2_A[idx], N2_B[idx], p_tot
        r = self.p_he[idx] / p_tot
        a = N2_A[idx] * (1.0 - r) + HE_A[idx] * r
        b = N2_B[idx] * (1.0 - r) + HE_B[idx] * r
        return a, b, p_tot

    def ceiling_bar(self, gf=None):
        """Return controlling ceiling ambient pressure (bar) across all 16 compartments."""
        if gf is None:
            gf = self.gf_high
        max_ceil = 0.0
        for i in range(16):
            a, b, p_tot = self._combined_ab(i)
            # GF-adjusted M-value ceiling: P_amb_ceil = (P_tot - a * GF) / (GF / b + 1 - GF)
            denom = (gf / b) + (1.0 - gf)
            p_ceil = (p_tot - a * gf) / denom
            if p_ceil > max_ceil:
                max_ceil = p_ceil
        return max_ceil

    def ceiling_depth_m(self, gf=None, water_density_kg_m3=1025.0):
        """Return ceiling depth in meters (0.0 if no decompression stop required)."""
        p_ceil = self.ceiling_bar(gf=gf)
        if p_ceil <= self.surface_bar:
            return 0.0
        delta_pa = (p_ceil - self.surface_bar) * 100000.0
        return delta_pa / (water_density_kg_m3 * 9.80665)

    def next_stop_m(self, water_density_kg_m3=1025.0):
        """Return next 3m-quantized decompression stop depth in meters (0 if NDL)."""
        ceil_m = self.ceiling_depth_m(gf=self.gf_low, water_density_kg_m3=water_density_kg_m3)
        if ceil_m <= 0.0:
            return 0
        return int(math.ceil(ceil_m / 3.0) * 3)

    def leading_compartment(self):
        """Return (index_1_to_16, saturation_ratio) of the most loaded compartment."""
        best_idx = 1
        best_ratio = 0.0
        for i in range(16):
            a, b, p_tot = self._combined_ab(i)
            m_surf = a + self.surface_bar / b
            ratio = p_tot / m_surf if m_surf > 0.0 else 0.0
            if ratio > best_ratio:
                best_ratio = ratio
                best_idx = i + 1
        return best_idx, best_ratio

    def compartment_loads(self):
        """Return list of 16 normalized saturation ratios (0.0..1.0+) against surface M-value."""
        loads = []
        for i in range(16):
            a, b, p_tot = self._combined_ab(i)
            m_surf = a + self.surface_bar / b
            loads.append(p_tot / m_surf if m_surf > 0.0 else 0.0)
        return loads

    def estimate_ndl_min(self, p_amb_bar, f_n2=0.79, f_he=0.0, max_ndl=99):
        """Estimate remaining No-Decompression Limit (minutes) at current depth."""
        if self.ceiling_bar(gf=self.gf_high) > self.surface_bar:
            return 0

        p_alv_n2 = self.alveolar_pressure(p_amb_bar, f_n2)
        p_alv_he = self.alveolar_pressure(p_amb_bar, f_he)
        ndl = max_ndl

        for i in range(16):
            # Simplified NDL check against GF-high surface limit per compartment
            a, b, _ = self._combined_ab(i)
            p_limit = a * self.gf_high + self.surface_bar * ((self.gf_high / b) + 1.0 - self.gf_high)
            p_alv_tot = p_alv_n2 + p_alv_he
            p_cur = self.p_n2[i] + self.p_he[i]
            if p_alv_tot <= p_limit or p_cur >= p_limit:
                continue
            # Approximate using dominant N2 rate (or faster He rate when trimix)
            k = self._k_n2[i] if f_he <= 0.0 else max(self._k_n2[i], self._k_he[i])
            ratio = (p_alv_tot - p_limit) / (p_alv_tot - p_cur)
            if ratio > 0.0:
                t_i = -math.log(ratio) / k
                if t_i < ndl:
                    ndl = int(t_i)
        return max(0, ndl)