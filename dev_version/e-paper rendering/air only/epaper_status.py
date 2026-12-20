"""Status output driver for Waveshare 2.9" e-Paper V2 (296x128 landscape) using epaper2in9_v2."""

import framebuf
from epaper2in9_v2 import EPD_2in9


BLACK = 0
WHITE = 1


class EpaperStatus:
    """Renders dive computer telemetry and ZH-L16C status onto a 2.9" V2 (296x128) e-paper."""

    def __init__(self, epd=None):
        self.epd = epd if epd is not None else EPD_2in9()
        self.epd_w = self.epd.width   # 128
        self.epd_h = self.epd.height  # 296

        # Logical landscape canvas: 296 x 128
        self.width = self.epd_h   # 296
        self.height = self.epd_w  # 128

        self._buf_land = bytearray((self.width * self.height) // 8)
        self.fb = framebuf.FrameBuffer(
            self._buf_land, self.width, self.height, framebuf.MONO_HLSB
        )

        # 8x8 scratch buffer for scaled text rendering
        self._glyph_buf = bytearray(8)
        self._glyph_fb = framebuf.FrameBuffer(self._glyph_buf, 8, 8, framebuf.MONO_HLSB)

        self.epd.init()
        self.clear()

    def clear(self):
        self.fb.fill(WHITE)
        self.epd.Clear(0xFF)

    def _draw_scaled_text(self, text, x, y, scale=2, color=BLACK):
        """Draw 8x8 framebuf font scaled by an integer factor (e.g. 2x or 3x)."""
        bg = WHITE if color == BLACK else BLACK
        cx = x
        for ch in text:
            self._glyph_fb.fill(bg)
            self._glyph_fb.text(ch, 0, 0, color)
            for gy in range(8):
                for gx in range(8):
                    if self._glyph_fb.pixel(gx, gy) == color:
                        self.fb.fill_rect(
                            cx + gx * scale, y + gy * scale, scale, scale, color
                        )
            cx += 8 * scale

    def _flush_landscape(self):
        """Rotate 296x128 landscape framebuffer 90 deg CW into 128x296 EPD_2in9 buffer."""
        epd_fb = self.epd.fb
        epd_fb.fill(WHITE)
        fb = self.fb
        h_minus_1 = self.height - 1
        for ly in range(self.height):
            px = h_minus_1 - ly
            for lx in range(self.width):
                if fb.pixel(lx, ly) == BLACK:
                    epd_fb.pixel(px, lx, BLACK)

        self.epd.display()

    def render_status(
        self,
        depth_m,
        dive_sec,
        ndl_min,
        stop_m,
        pressure_mbar,
        leading_comp,
        loads,
        max_depth_m=0.0,
        ceil_m=0.0,
        gas_label="AIR 21%",
        gf_label="GF 30/85",
    ):
        fb = self.fb
        fb.fill(WHITE)

        # 1. Top status bar (y: 0..17)
        fb.fill_rect(0, 0, self.width, 18, BLACK)
        fb.text("ZH-L16C", 4, 5, WHITE)
        fb.text(gas_label[:10], 112, 5, WHITE)
        fb.text(gf_label[:10], 212, 5, WHITE)

        # Vertical divider between Depth (left) and NDL/Deco (right)
        fb.vline(156, 18, 72, BLACK)

        # 2. Left primary pane: DEPTH (3x) + TIME / MAX
        fb.text("DEPTH (m)", 6, 22, BLACK)
        self._draw_scaled_text("{:4.1f}".format(depth_m), 6, 34, scale=3, color=BLACK)

        mins = dive_sec // 60
        secs = dive_sec % 60
        fb.text("TIME {:02d}:{:02d}".format(mins, secs), 6, 66, BLACK)
        fb.text("MAX {:4.1f}m".format(max_depth_m), 6, 78, BLACK)

        # 3. Right primary pane: DECO STOP (inverted) or NDL (3x)
        if stop_m > 0:
            fb.fill_rect(157, 18, 139, 54, BLACK)
            fb.text("DECO STOP", 164, 22, WHITE)
            self._draw_scaled_text("{:2d}m".format(stop_m), 174, 36, scale=3, color=WHITE)
            fb.text("CEIL {:4.1f}m".format(ceil_m), 164, 76, BLACK)
        else:
            fb.text("NDL (min)", 164, 22, BLACK)
            ndl_str = "99+" if ndl_min >= 99 else "{:2d}".format(ndl_min)
            self._draw_scaled_text(ndl_str, 174, 34, scale=3, color=BLACK)
            fb.text("NO DECO", 164, 76, BLACK)

        # 4. Bottom strip (y: 90..127): Pressure/Lead telemetry + 16-compartment graph
        fb.hline(0, 90, self.width, BLACK)
        fb.vline(106, 90, 38, BLACK)

        fb.text("P:{:5.0f}mb".format(pressure_mbar), 4, 98, BLACK)
        fb.text("LEAD:T{:02d}".format(leading_comp), 4, 112, BLACK)

        # 16-compartment tissue loading bar graph (x: 112..291, y: 102..125)
        fb.text("TISSUE LOAD 1-16", 112, 93, BLACK)
        bar_x0 = 112
        bar_y_base = 125
        bar_max_h = 22
        bar_w = 9
        gap = 2

        for i in range(min(16, len(loads))):
            ratio = min(1.2, max(0.0, loads[i]))
            h = int((ratio / 1.2) * bar_max_h)
            x = bar_x0 + i * (bar_w + gap)
            fb.rect(x, bar_y_base - bar_max_h, bar_w, bar_max_h, BLACK)
            if h > 0:
                fb.fill_rect(x, bar_y_base - h, bar_w, h, BLACK)

        # 100% M-value reference tick on left of bar graph
        m_y = bar_y_base - int((1.0 / 1.2) * bar_max_h)
        fb.hline(bar_x0 - 3, m_y, 3, BLACK)

        self._flush_landscape()

    def sleep(self):
        self.epd.sleep()