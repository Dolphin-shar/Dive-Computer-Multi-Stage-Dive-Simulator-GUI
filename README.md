# DIY Dive Computer Simulator & Multi-Stage Dive Planner (ZH-L16C)

An open-source Python dive computer simulator and multi-stage dive planner built as the algorithmic foundation for a **DIY dive computer**. Because open-source dive computer firmware and verifiable decompression implementations are scarce—and combining gas-loading physics, mathematics, and physiology from scratch can be intimidating—this project provides a transparent, self-contained **Bühlmann ZH-L16C** engine paired with an interactive desktop GUI to test, visualize, and validate dive profiles before deploying to hardware.<br>
Current install free, webUI version can be found [here](https://dolphin-shar.github.io/Dive-Computer-Multi-Stage-Dive-Simulator-GUI/), note the web version is still under development, only the released version is cross-checked and verified with diving physics equations. 
![UI_overview](image/UI_overview.png)

## Why This Project Exists

- **Algorithm-First for DIY Hardware**: The core decompression class (`FullyCorrectBuhlmann`) is decoupled from the GUI and operates on a **1 Hz sampling loop** (`dt = 1/60 min`). By pairing this module with an ambient pressure and temperature sensor (e.g., MS5837 / Bar30), makers can port the decompression logic directly into an embedded dive computer.
- **Accessible Multi-Stage Planning**: Divers without access to a multi-stop dive computer—or those limited to recreational RDP / eRDP tables—can model complex multi-level dives, custom ascent/descent rates, and staged decompression stops on a desktop.

## Decompression Model & Conservatism

The simulator implements the **Bühlmann ZH-L16C** 16-compartment inert gas model (`T1`–`T16`, half-times from `4.0` to `635.0` minutes) using nitrogen (`f_N2 = 0.79`) and water vapor pressure correction (`p_wv = 0.0627 bar`):

- **1 Hz Real-Time Tissue Integration**: Updates all 16 tissue compartments every second via the Haldane/Schreiner exponential equation from ambient pressure (`p_sensor_bar`).
- **30/70 Gradient Factors (GF Low / GF High)**: Defaults to `GF Low = 30%` and `GF High = 70%` (both adjustable in the UI) with a **piecewise, continuous, linear dynamic GF transition** based on depth:
  - `Depth >= 30 m`: uses `GF Low` (`30%`)
  - `18 m <= Depth < 30 m`: linearly interpolates between `GF Low` and `GF High`
  - `Depth < 18 m`: uses `GF High` (`70%`)
- **Mandatory Safety Stop (RDP Conservatism)**: If calculated **GF-NDL drops to `<= 3 min`** at any point during the dive, the simulator locks in a mandatory `3.0 m` (`180 s`) safety stop, matching PADI RDP table conservatism.
- **3-State Decompression State Machine**: Tracks stop progress as `COUNTING` (within `±2.0 m` of target stop), `PAUSED (Too Deep)`, `STOP CLEAR`, or active violation.

## Key UI Features

### 1. Custom Multi-Stage Dive & Deco Stop Planner
Configure and edit dive profiles on the fly with full control over diving parameters:
- **Global Settings**: `GF Low (%)`, `GF High (%)`, `Temp (°C)`, and simulation `Speed` multiplier (`1x`–`180x`).
- **Segment Editor**: Add (`+ Add`), `Update`, `Delete`, reorder (`▲` / `▼`), or restore the 45 m multi-stop `Preset`.
- **Three Segment Modes**:
  - `RAMP_TO_DEPTH`: Ascend or descend to a target depth (`m`) at a specified vertical rate (`m/min`).
  - `HOLD_TIME`: Maintain a target depth (`m`) for a fixed duration (`min`).
  - `HOLD_UNTIL_CLEAR`: Hold at a deco/safety stop until the ceiling and stop timer clear (with a safety timeout in `min`).
- **Playback Controls**: `▶ Start` / `⏸ Pause` / `▶ Resume`, `+1s Step` for frame-by-frame inspection, and `↺ Reset`.

### 2. Real-Time 16-Compartment `ppN2` & Profile Visualization
- **16-Compartment Bar Chart (`T1`–`T16`)**: Displays live tissue N2 tension (`bar`) against the dynamic allowable GF limit curve. Bars automatically shift color from **blue** (`< 85%` of limit) to **amber** (`85%–100%`) to **red** (`>= 100%` limit).
- **Live Depth & Ceiling Profile**: Plots diver depth (`m`) against the calculated decompression ceiling (`m`) over elapsed runtime, with red `X` markers and an on-chart warning badge whenever a violation occurs.

### 3. Live Dive Computer HUD & Violation Warnings
![ui_violation_live](image/ui_violation_live.png)
The HUD displays real-time `DEPTH`, `GF-NDL`, `CEILING`, `TARGET STOP`, `STOP TIMER`, `ACTIVE GF`, `P_AMB`, `TEMP`, and `DECO / SAFETY STATUS`. Both the live simulation UI and the output diagram actively detect and warn on three critical errors:
- **Ascent Too Fast**: Ascending faster than `10.0 m/min`.
- **Ceiling Breach**: Shooting shallower than the calculated Bühlmann decompression ceiling.
- **Deco Stop Violation**: Ascending more than `2.0 m` shallower than the active target deco/safety stop before it clears.

During a violation, the HUD border, offending metric cards, and status banner highlight in **red** (and remain flagged in **amber** for the remainder of the dive once past violations are recorded).

### 4. Buddy Dive Plan & Output Diagram Export (`📋 Buddy Plan`)
![buddy_plan_modal](image/buddy_plan_modal.png)
![buddy_dive_plan_warning](image/buddy_dive_plan_warning.png)
- Simulates the full multi-stage plan from surface to surface and opens a summary modal with a **depth/ceiling profile diagram** and **step-by-step runtime schedule**.
- Automatically highlights unsafe plans with a **red violation warning banner**, **shaded ceiling-breach zones**, **red `X` markers**, and per-segment violation flags.
- Export the plan via **Copy Text Plan** or **Save Diagram + Schedule** (`.png` + `_schedule.txt`).

## Prerequisites & Running the App

### Requirements
- **Python 3.8+** (tested on Python 3.10)
- **Tkinter** (included with standard Python installers on Windows and macOS; on Debian/Ubuntu Linux, install via `sudo apt-get install python3-tk`)
- **Matplotlib** (`TkAgg` backend), developed and tested using 3.10.8

### Installation & Launch (VS Code / Terminal)

1. Install `matplotlib` in your Python environment:
   ```bash
   pip install matplotlib
   ```
2. Open the project folder in **VS Code** (or your preferred IDE) and select the Python interpreter where `matplotlib` is installed.
3. Run the simulator (choose the version you want):

   * **With full GUI & output diagram violation warnings:**
     ```bash
     python dive_planner_output_warning.py
     ```
   * **Standard version (without the violation warning reminder):**
     ```bash
     python dive_planner_output.py
     ```

## Using the Deco Module in Your Own DIY Project

The `FullyCorrectBuhlmann` class has no GUI dependencies and can be copied directly into sensor-driven scripts or embedded Python ports:

```python
from buhlmann import FullyCorrectBuhlmann

deco = FullyCorrectBuhlmann(gf_low=0.30, gf_high=0.70)

# Call once per second (1 Hz) with ambient pressure in bar and water temp in °C
packet = deco.process_diyve_packet(p_sensor_bar=2.513, temperature_c=18.0)
print(packet["depth_m"], packet["ndl_min"], packet["ceiling_m"], packet["timer_status"])
```

## Development Transparency & AI Disclosure

Part of this codebase—specifically the Tkinter/Matplotlib GUI layout, interactive tooling, and final code consolidation—was developed with AI assistance. Prior to GUI consolidation, the core Bühlmann ZH-L16C decompression module (preserved in `archive/final_version.py`) was manually verified against the underlying decompression equations and tested across multiple dive scenarios.

## Disclaimer

This software is intended for **educational, research, and DIY prototyping purposes only**. It is **not** a certified life-support device. Never rely on uncertified DIY software or hardware as your primary decompression computer during real dives without redundant, certified diving instruments and proper training.
