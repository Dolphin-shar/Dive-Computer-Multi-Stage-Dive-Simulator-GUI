"""Wokwi / ESP32 e-Paper & ZH-L16C test script (no pressure sensor required).

Upload as `main.py` alongside:
- epaper2in9_v2.py
- epaper_status.py
- zhl16c.py
"""

import time
from zhl16c import ZHL16C
from epaper_status import EpaperStatus


def depth_to_bar(depth_m, surface_bar=1.01325):
    return surface_bar + (depth_m * 1025.0 * 9.80665) / 100000.0


def run_wokwi_test():
    surface_bar = 1.01325
    model = ZHL16C(surface_bar=surface_bar, f_n2=0.79, f_he=0.0, gf_low=0.30, gf_high=0.85)
    display = EpaperStatus()

    # Simulated dive profile: (depth_m, step_dt_min)
    profile = [
        (0.0, 0.5),
        (12.0, 2.0),
        (24.8, 5.0),
        (30.0, 5.0),
        (30.0, 5.0),
        (30.0, 5.0),  # Triggers deco obligation
        (18.0, 3.0),
        (9.0, 4.0),
        (6.0, 5.0),
        (3.0, 3.0),
        (0.0, 1.0),
    ]

    prev_bar = surface_bar
    dive_sec = 0
    max_depth_m = 0.0

    for step_idx, (depth_m, dt_min) in enumerate(profile):
        p_bar = depth_to_bar(depth_m, surface_bar)
        mbar = p_bar * 1000.0
        if depth_m > 0.5:
            dive_sec += int(dt_min * 60)
            if depth_m > max_depth_m:
                max_depth_m = depth_m

        model.update(
            p_amb_bar=p_bar,
            dt_min=dt_min,
            f_n2=0.79,
            f_he=0.0,
            p_amb_start_bar=prev_bar,
        )
        prev_bar = p_bar

        stop_m = model.next_stop_m()
        ceil_m = model.ceiling_depth_m()
        ndl_min = model.estimate_ndl_min(p_bar, f_n2=0.79, f_he=0.0)
        lead_comp, lead_ratio = model.leading_compartment()
        loads = model.compartment_loads()

        print(
            "Step {:2d} | Depth {:4.1f}m | NDL {:2d}m | Stop {:2d}m | Ceil {:4.1f}m | Lead T{:02d} ({:.2f})".format(
                step_idx + 1, depth_m, ndl_min, stop_m, ceil_m, lead_comp, lead_ratio
            )
        )

        display.render_status(
            depth_m=depth_m,
            dive_sec=dive_sec,
            ndl_min=ndl_min,
            stop_m=stop_m,
            pressure_mbar=mbar,
            leading_comp=lead_comp,
            loads=loads,
            max_depth_m=max_depth_m,
            ceil_m=ceil_m,
        )
        time.sleep(3)

    print("Simulated dive complete. Putting e-Paper to sleep.")
    display.sleep()


if __name__ == "__main__":
    run_wokwi_test()