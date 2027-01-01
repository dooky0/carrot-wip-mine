"""Wide USB driving HUD. The existing renderer owns all inputs and non-driving screens."""
from pathlib import Path
from dataclasses import replace
import time

import cluster_renderer as cr
import usb_path
from cluster_renderer import rl, rl_color

WHITE = (247, 245, 242)
GREEN = (82, 242, 154)
GOLD = (245, 200, 76)
GAP_TARGET = (255, 229, 92)
DANGER = (240, 56, 78)
HORIZON_DROP = 50           # design px (canvas 1920x480)
LEAD_FONT_SIZE = 37         # original lead text size
METRIC_GAP = 2
DIGIT_HEIGHT = .73          # visible digit height / font size
BARRIER_LIFT_M = .2         # gap between the road and the barrier
BSD_FLASH_HZ = 2.0
BSD_GLOW_WIDTH = 48
BARRIER_HEIGHT_M = .65
CHEVRON_SPACING_M = 3.0
CHEVRON_LENGTH_M = .9
CHEVRON_RANGE_M = (4.0, 90.0)
ENGAGED = (240, 130, 62)
DIM = (154, 148, 138)
MUTED = (170, 182, 198)
LINK_OFF = (126, 123, 118)
LINK_SKY = (131, 214, 255)
ROUTE_MINT = (101, 225, 204)
VEHICLE_NAV_PINK = (255, 137, 213)
TEMP_WARNING = (199, 125, 255)
INK = (6, 10, 14)
FONT_DIR = Path(__file__).parent / "assets/fonts"


<<<<<<< HEAD
def bsd_flash_wanted(state) -> bool:
    """Flash only when the driver is moving towards a side where BSD sees a car."""
    hazard = state.left_signal and state.right_signal
    changing = state.lane_change if state.lane_change_phase in ("preparing", "changing") else None
    return any(blindspot and ((signal and not hazard) or changing == side)
               for side, blindspot, signal in (("left", state.left_blindspot, state.left_signal),
                                              ("right", state.right_blindspot, state.right_signal)))
=======
def _temperature_color(color, normal, warning):
    # Keep each device's own error and unavailable colors.
    return GREEN if color == normal else TEMP_WARNING if color == warning else color
>>>>>>> upstream/carrot-wip


def lead_text_color(vehicle, ego_kph):
    """C4 lead_box::LeadLevel, in metres and seconds."""
    distance = vehicle.longitudinal_m
    if distance is None or distance < 0:
        return WHITE
    relative = getattr(vehicle, "relative_speed_mps", None)
    if relative is None and vehicle.absolute_speed_kph is not None:
        relative = (vehicle.absolute_speed_kph - ego_kph) / 3.6
    ttc = distance / -relative if relative is not None and relative < -0.3 else float("inf")
    if distance < 6.5 or ttc < 3.0:
        return (242, 103, 119)  # C4 mixes danger with 25% primary text.
    return GOLD if distance < 11.0 or ttc < 6.0 else WHITE


def renderer_for(base, *, live=False):
    class DriveRenderer(base):
        _ego_kph = 0.
        _faces = None
        _chevron_phase = 0.
        _chevron_time = None

        def _camera_overlay_projection(self, state):
            projection = super()._camera_overlay_projection(state)
            if projection is None or not self._usb_drive:
                return projection
            # Screen position of the point straight ahead at infinity.
            row_x, row_y, row_z = projection.view_from_road
            if row_z[0] <= 1e-3:
                return projection
            cam_x = projection.focal_length * row_x[0] / row_z[0] + projection.camera_width * .5
            cam_y = projection.focal_length * row_y[0] / row_z[0] + projection.camera_height * .5
            dest = projection.dest
            scale_y = self.height / cr.DESIGN_HEIGHT
            vx = projection.video_tx + projection.zoom * cam_x
            vy = projection.video_ty + projection.zoom * cam_y + HORIZON_DROP * scale_y
            # Zoom in only if moving down would otherwise uncover the top edge.
            zoom = max(projection.zoom, (vy - dest.y) / max(cam_y, 1.))
            width, height = projection.camera_width * zoom, projection.camera_height * zoom
            tx = min(dest.x, max(dest.x + dest.width - width, vx - zoom * cam_x))
            ty = vy - zoom * cam_y
            return replace(projection, zoom=zoom, video_tx=tx, video_ty=ty,
                           video_dest=rl.Rectangle(tx, ty, width, height))

        def _draw_camera_projected_overlay(self, scene, state, projection=None):
            if projection is None:
                projection = self._camera_overlay_projection(state)
            if (not self._usb_drive or projection is None
                    or not (state.left_blindspot or state.right_blindspot) or len(scene.planned_path) < 2):
                return super()._draw_camera_projected_overlay(scene, state, projection)
            # Road first, then the barrier, then vehicles and their text on top.
            super()._draw_camera_projected_overlay(replace(scene, radar_points=(), vehicles=()), state, projection)
            self._draw_bsd_barriers(scene, state, projection)
            super()._draw_camera_projected_overlay(
                replace(scene, road_edges=(), highlight_lanes=(), lane_markings=(), planned_path=()), state, projection)

        def _draw_bsd_barriers(self, scene, state, projection):
            now = time.monotonic()
            elapsed = 0. if self._chevron_time is None else min(now - self._chevron_time, .2)
            self._chevron_time = now
            flow_mps = min(14., max(4., state.speed_kph / 3.6))
            self._chevron_phase = (self._chevron_phase + elapsed * flow_mps) % CHEVRON_SPACING_M
            dest = projection.dest
            rl.begin_scissor_mode(int(dest.x), int(dest.y), int(dest.width), int(dest.height))
            try:
                for active, rail in ((state.left_blindspot, scene.planned_path[-2]),
                                     (state.right_blindspot, scene.planned_path[-1])):
                    if active:
                        self._draw_barrier(rail, scene.scene_shift_x_m + rail.x_offset_m, projection)
            finally:
                rl.end_scissor_mode()

        def _draw_barrier(self, rail, shift, projection):
            base = [cr.Vec3((a.x + b.x) * .5, (a.y + b.y) * .5, a.z) for a, b in zip(rail.left, rail.right)]

            # Keep points below the screen edge, or the nearest wall piece leaves a hole.
            # The caller's scissor still clips the drawing to the camera view.
            unclipped = replace(projection, dest=rl.Rectangle(-4000, -4000, 12000, 12000))

            def screen(point, lift):
                xy = self._camera_overlay_screen_xy(cr.Vec3(point.x, point.y, point.z + BARRIER_LIFT_M + lift), unclipped, shift)
                return None if xy is None else rl.Vector2(*xy)

            def quad(a, b, c, d, color):
                for p, q, r in ((a, b, c), (a, c, d), (a, c, b), (a, d, c)):  # either winding
                    rl.draw_triangle(p, q, r, color)

            # Translucent wall that fades upwards, with a bright top edge.
            bands = 5
            for p0, p1 in zip(base, base[1:]):
                for i in range(bands):
                    lo, hi = BARRIER_HEIGHT_M * i / bands, BARRIER_HEIGHT_M * (i + 1) / bands
                    corners = (screen(p0, lo), screen(p1, lo), screen(p1, hi), screen(p0, hi))
                    if all(c is not None for c in corners):
                        quad(*corners, rl_color(DANGER, 55 - i * 9))
                top0, top1 = screen(p0, BARRIER_HEIGHT_M), screen(p1, BARRIER_HEIGHT_M)
                if top0 is not None and top1 is not None:
                    rl.draw_line_ex(top0, top1, 3., rl_color((255, 150, 150), 150))

            def at(forward):
                for p0, p1 in zip(base, base[1:]):
                    if p0.y <= forward <= p1.y and p1.y > p0.y:
                        t = (forward - p0.y) / (p1.y - p0.y)
                        return cr.Vec3(p0.x + (p1.x - p0.x) * t, forward, p0.z)
                return None

            # Chevrons on the wall, pointing and flowing in the driving direction.
            forward = base[0].y + CHEVRON_RANGE_M[0] + self._chevron_phase
            end = base[0].y + CHEVRON_RANGE_M[1]
            while forward < end:
                tail, tip = at(forward), at(forward + CHEVRON_LENGTH_M)
                if tail is not None and tip is not None:
                    upper = screen(tail, BARRIER_HEIGHT_M * .9)
                    middle = screen(tip, BARRIER_HEIGHT_M * .5)
                    lower = screen(tail, BARRIER_HEIGHT_M * .1)
                    if upper is not None and middle is not None and lower is not None:
                        thick = max(2., min(14., abs(lower.y - upper.y) * .13))
                        for a, b in ((upper, middle), (middle, lower)):
                            rl.draw_line_ex(a, b, thick, rl_color(WHITE, 225))
                        rl.draw_circle_v(middle, thick * .5, rl_color(WHITE, 225))
                forward += CHEVRON_SPACING_M

        def open(self, *args, **kwargs):
            result = super().open(*args, **kwargs)
            if self._faces is not None:
                return result
            self._faces = {}
            for weight, size in ((800, 64), (900, 160)):
                file = FONT_DIR / f"CarrotHUD{weight}.ttf"
                if not file.is_file():
                    break
                codes = list(range(32, 127)) + [176, 178, 183]
                if weight == 800:
                    codes.extend(sorted(set(map(ord, "시간주행거리평균속도최고자동가감급코너시스템월화수목금토일온메모리저장공간분초장치각조향정지출발상태대기정보요약제어디바이스설"))))
                    self._glyphs = frozenset(codes)
                buf = rl.ffi.new("int[]", codes)
                face = rl.load_font_ex(str(file), size, rl.ffi.cast("int *", buf), len(codes))
                if not face.texture.id or face.baseSize != size:
                    break
                rl.set_texture_filter(face.texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
                self._faces[weight] = face
            return result

        def _close_resources(self):
            if self._faces:
                for face in self._faces.values():
                    rl.unload_font(face)
            self._faces = None
            super()._close_resources()

        def _modern(self, state):
            return (self._faces and len(self._faces) == 2 and state.onroad and state.gear_text in ("D", *"12345678")
                    and self.screen_mode in (cr.CLUSTER_SCREEN_MODE_DEFAULT, cr.CLUSTER_SCREEN_MODE_TRIP_REPORT,
                                             cr.CLUSTER_SCREEN_MODE_DEBUG_SYSTEM,
                                             cr.CLUSTER_SCREEN_MODE_NAV_MODEL))

        def _font_for_text(self, text):
            if self._usb_drive and all(ord(c) in self._glyphs for c in text):
                return self._faces[800]
            return super()._font_for_text(text)

        def render(self, state, signal_lights=None):
            self._usb_drive = bool(self._modern(state))
            self._ego_kph = state.speed_kph
            if self._usb_drive:
                if getattr(self, "_path_tint", None) is None:
                    self._path_tint = usb_path.PathTint()
                self._path_tint.update(state, time.monotonic())
            else:
                self._path_tint = None
            try:
                super().render(state, signal_lights)
            finally:
                self._usb_drive = False

        def _draw_planned_path(self, scene, state, projection=None):
            if not self._usb_drive:
                return super()._draw_planned_path(scene, state, projection)
            def project(point):
                # Keep the first off-screen row. Scissoring trims the quad at the
                # panel edge even when the model samples are several metres apart.
                return self._camera_overlay_screen_xy(point, projection, scene.scene_shift_x_m,
                                                      clip_margin=2 * projection.dest.height)
            bottom = projection.dest.y + projection.dest.height if projection else None
            usb_path.draw_path(scene.planned_path, state, self._path_tint, project if projection else None, bottom)

        def _draw_turn_signal(self, *args, **kwargs):
            if not self._usb_drive:
                return super()._draw_turn_signal(*args, **kwargs)

        def _highlight_lane_lit(self, state, signal_lights):
            return False if self._usb_drive else super()._highlight_lane_lit(state, signal_lights)

        def _draw_side_warnings(self, state):
<<<<<<< HEAD
            # Flashing red glow while signalling or changing lanes towards a BSD car.
            if not bsd_flash_wanted(state):
                return
            width, height, glow = int(cr.NAVI_LIVE_PANEL_X), int(cr.DESIGN_HEIGHT), BSD_GLOW_WIDTH
            lit = (time.monotonic() * BSD_FLASH_HZ) % 1. < .5
            bright, clear = rl_color(DANGER, 210 if lit else 45), rl_color(DANGER, 0)
            rl.draw_rectangle_gradient_h(0, 0, glow, height, bright, clear)
            rl.draw_rectangle_gradient_h(width - glow, 0, glow, height, clear, bright)
            rl.draw_rectangle_gradient_v(0, 0, width, glow, bright, clear)
            rl.draw_rectangle_gradient_v(0, height - glow, width, glow, clear, bright)
=======
            # Both hazard lights share a phase. A blind spot wins only on its own side.
            width = cr.NAVI_LIVE_PANEL_X
            phase = (time.monotonic() * 1.5 % 1.) / .65
            for i, (spot, signal) in enumerate(((state.left_blindspot, state.left_signal),
                                                (state.right_blindspot, state.right_signal))):
                x = width if i else 0
                if spot:
                    color = DANGER if state.blindspot_confirmed[i] else GOLD
                    usb_path.side_light(x, cr.DESIGN_HEIGHT, color)
                elif signal and phase < 1.:
                    usb_path.side_light(x, cr.DESIGN_HEIGHT, usb_path.BLINK, phase)
>>>>>>> upstream/carrot-wip

        def _draw_signal_lamp(self, state):
            from openpilot.selfdrive.carrot.signal_display import display_requested, signal_display_status
            center = rl.Vector2(1010, 60)
            if display_requested():
                color, held, _ = signal_display_status()
                rgb = ((160, 165, 170), (255, 75, 75), (60, 255, 120), (255, 185, 40))[color]
                rl.draw_ring(center, 31, 35, 0, 360, 64, rl_color(INK))
                rl.draw_ring(center, 32, 35, 0, 360, 64, rl_color(rgb, 140 if held else 255))
            if state in (1, 2):
                rl.draw_circle_v(center, 27, rl_color(DANGER if state == 1 else (66, 194, 133)))

        def _type(self, value, x, y, size, color=WHITE, *, align=.0, heavy=False, shadow=True, room=0):
            text = str(value)
            face = self._faces[900 if heavy else 800]
            spacing = -size * .025
            extent = rl.measure_text_ex(face, text, size, spacing)
            if room and extent.x > room:
                size *= room / extent.x
                spacing = -size * .025
                extent = rl.measure_text_ex(face, text, size, spacing)
            x, y = round(x - extent.x * align), round(y - extent.y * .5)
            if shadow:
                for dx, dy in ((-1, -1), (1, -1), (-1, 2), (1, 2)):
                    rl.draw_text_ex(face, text, rl.Vector2(x + dx, y + dy), size, spacing, rl_color(INK, 210))
            rl.draw_text_ex(face, text, rl.Vector2(x, y), size, spacing, rl_color(color))
            return x + extent.x, y + extent.y * .8

        def _draw_cruise_gap(self, state):
            if not state.cruise_gap:
                return
            engaged = state.cruise_display_state == "engaged"
            color = WHITE if state.driver_override else ENGAGED if engaged else DIM
            target = state.longitudinal_desired_distance_m
            if engaged and target is not None and 0 < target <= 250:
                self._type(cr.format_radar_distance(target, self.is_metric), 322, 414, 34, GAP_TARGET, align=.5, room=111)
            for i in range(4):
                self._rounded_rect(266 + i * 29, 436, 24, 14, 5, color if i < state.cruise_gap else (82, 85, 87))

        def _draw_speed_block(self, state, *, tpms_offset_x=0.0):
            if not self._usb_drive:
                return super()._draw_speed_block(state, tpms_offset_x=tpms_offset_x)
            self._draw_side_warnings(state)
            draw = self._type
            speed = state.display_speed_kph if state.display_speed_kph is not None else state.speed_kph
            value = round(cr.display_speed(cr.clamp(speed, 0., cr.MAX_SPEED_KPH), self.is_metric))
            cruise = self._cruise_set_visible(state)
            override_visible = cruise and state.cruise_override_kph is not None
            engaged = state.cruise_display_state == "engaged"
            set_color = WHITE if state.driver_override else GREEN if engaged else DIM
            draw(self._cruise_set_speed_text(state), 17, 219, 77, set_color if cruise else DIM,
                 heavy=True, room=116 if override_visible else 196)
            if override_visible:
                target = round(cr.display_speed(state.cruise_override_kph, self.is_metric))
                reason = state.cruise_override_label or ""
                tint = GOLD if state.cruise_override_color_mode in (0, 2) else (230, 226, 218)
                draw(target, 181, 225, 50, tint, heavy=True, align=.5, room=81)
                if reason.isascii():
                    draw(reason, 181, 185, 25, tint, align=.5, room=98)
                else:
                    self._draw_text_with_stroke(self._ellipsize_text(reason, 23, 98), 181, 185, 23, tint, INK, 2, anchor="center")
            right, baseline = draw(value, 110, 328, 202, align=.5, heavy=True, room=211)
            draw(cr.speed_unit(self.is_metric), right + 6, baseline - 10, 25)
            draw(state.gear_text, 34, 435, 46, heavy=True)
            mode = state.carrot_cruise_label
            color = state.carrot_cruise_color
            if color is None:
                mode = self._text(cr.SPEED_DRIVING_MODE_STYLES[state.driving_mode][0]) if state.driving_mode in cr.SPEED_DRIVING_MODE_STYLES else ""
            elif color == (0, 255, 0, 230):
                color = GREEN
            if mode.isascii():
                draw(mode, 81, 435, 43, color or WHITE, heavy=True, room=169)
            else:
                self._draw_text_with_stroke(self._ellipsize_text(mode, 30, 163),81,435,30,state.carrot_cruise_color or WHITE,INK,2)
            self._draw_cruise_gap(state)
            self._draw_speed_sign(state)
            if state.turn_guide is not None:
                self._draw_turn_guide(*state.turn_guide)
            self._draw_signal_lamp(state.traffic_state)
            self._draw_ev_mode_indicator(state, center_x=right + 37, center_y=baseline - 45)
            rl.rl_push_matrix()
            rl.rl_translatef(tpms_offset_x, 0., 0.)
            self._draw_tpms_status(state)
            rl.rl_pop_matrix()
            badge_y = 187 if state.speed_camera else 144
            curve = state.vehicle_navi_curve_speed_kph
            if curve is not None and 0 < curve < 250:
                draw(f"{'RAMP' if state.vehicle_navi_curve_is_ramp else 'CURVE'} {cr.display_speed(curve,self.is_metric):.0f}",
                     900, badge_y, 28, cr.VEHICLE_NAVI, align=1.)
            if state.vehicle_navi_junction_badge:
                self._draw_text_with_stroke(state.vehicle_navi_junction_badge, 850, badge_y + 37, 25, cr.VEHICLE_NAVI,
                                            INK, 2, anchor="center")

        def _draw_turn_guide(self, turn, distance):
            # Below the traffic light, above TPMS. Mirror the same geometry for left and right.
            x, y = 1008, 208
            side = -1 if turn in (1, 3) else 1

            def point(dx, dy):
                return rl.Vector2(x + side * dx, y + dy)

            def symbol(width, pad, color):
                ink = rl_color(color)

                def line(a, b):
                    self._draw_navi_round_line(point(*a), point(*b), width, color)

                def arc(cx, cy, radius, start, end):
                    rl.draw_ring(point(cx, cy), radius - width / 2, radius + width / 2, start, end, 24, ink)

                def head(a, b, c):
                    if side < 0:
                        b, c = c, b
                    rl.draw_triangle(point(*a), point(*b), point(*c), ink)

                if turn in (1, 2):  # turn
                    line((-22, 29), (-22, 1))
                    arc(-4, 1, 18, 180 if side > 0 else 270, 270 if side > 0 else 360)
                    line((-4, -17), (14, -17))
                    head((44 + pad, -17), (10 - pad, -46 - pad), (10 - pad, 12 + pad))
                elif turn in (3, 4):  # fork or exit
                    line((-23, 30), (-23, 8))
                    line((-23, 8), (13, -21))
                    head((39 + pad, -43 - pad), (-9 - pad, -37 - pad), (34 + pad, 5 + pad))
                elif turn == 5:  # roundabout, no exit number in carrotMan
                    arc(0, -5, 24, 0, 360)
                    for dx, dy in ((0, 1), (-1, 0), (0, -1), (1, 0)):
                        line((24 * dx, -5 + 24 * dy), (36 * dx, -5 + 36 * dy))
                elif turn == 7:  # U-turn
                    line((23, 32), (23, -10))
                    arc(0, -10, 23, 180, 360)
                    line((-23, -10), (-23, 6))
                    head((-23, 38 + pad), (1 + pad, 4 - pad), (-47 - pad, 4 - pad))
                elif turn == 8:  # destination
                    line((-24, 32), (-24, -37))
                    head((35 + pad, -19), (-24 - pad, -44 - pad), (-24 - pad, 6 + pad))

            if turn == 6:
                self._type("TG", x, y, 64, WHITE, align=.5, heavy=True)
            else:
                symbol(21, 4, INK)
                symbol(15, 0, WHITE)
            self._type(self._format_navi_distance(distance), x, 288, 46, WHITE, align=.5, room=165)

        def _draw_speed_sign(self, state):
            cx, cy = 860, 61
            dark = (17, 21, 26)
            limit, distance = state.speed_camera or (state.speed_limit_kph, None)
            if limit:
                if distance:
                    rings = ((48, dark), (46, WHITE), (43, (224, 47, 52)), (34, WHITE))
                else:
                    rings = ((40, (177, 187, 197)), (37, (30, 34, 39)))
                for radius, color in rings:
                    rl.draw_circle(cx, cy, radius, rl_color(color))
                self._type(round(cr.display_speed(limit, self.is_metric)), cx, cy + 1,
                           49 if distance else 42, INK if distance else WHITE,
                           heavy=True, align=.5, shadow=False, room=59)
            if not distance:
                return

            # Old senders may provide only the distance. Keep the icon, never show a guessed limit.
            y = 136 if limit else cy
            self._rounded_rect(cx - 70, y - 22, 140, 45, 41, dark)
            x = cx - 43
            color = DANGER if distance <= 100 else GOLD
            self._rounded_rect(x - 14, y - 9, 28, 20, 8, color)
            self._rounded_rect(x - 8, y - 13, 13, 7, 4, color)
            rl.draw_circle(x, y + 1, 7, rl_color(dark))
            rl.draw_circle(x, y + 1, 4, rl_color(color))
            self._type(cr.format_navi_distance(distance, self.is_metric), cx + 16, y + 1, 34,
                       align=.5, shadow=False, room=83)

        def _draw_accel_block(self, state):
            if not self._usb_drive:
                super()._draw_accel_block(state)

        def _draw_steering_output_block(self, state):
            if not self._usb_drive:
                super()._draw_steering_output_block(state)

        def _draw_drive_status(self, state):
            if not self._usb_drive:
                return super()._draw_drive_status(state)
            self._draw_lfa_status_icon(state, 100)
            if state.center_clock_text:
                self._type(state.center_clock_text[:5], 121, 54, 59, heavy=True)
                date = (time.strftime("%m-%d") + "(" + "월화수목금토일"[time.localtime().tm_wday] + ")"
                        if self.language == cr.CLUSTER_LANGUAGE_KO else time.strftime("%m-%d %a"))
                self._type(date, 123, 100, 32)
            self._draw_links(state)
            if state.cpu_temp_c is not None:
                color = self._trip_temp_color(state.cpu_temp_c if state.cpu_temp_current else None, LINK_OFF)
                color = _temperature_color(color, cr.GREEN, cr.AMBER)
                self._type(f"CPU {state.cpu_temp_c:.0f}°", 299, 84, 26, color, room=104)
            if hasattr(self, "host_health"):
                from hud_health import NORMAL, WARNING, temperature_label
                temp, color = temperature_label(self.host_health)
                color = _temperature_color(color, NORMAL, WARNING)
                rl.draw_circle(410, 81, 5, rl_color(color))
                self._type("jetSON " + temp, 423, 84, 26, color, room=168)
                self.host_badge_drawn = True
            elif state.egpu_active or state.external_compute_label:
                self._type("eGPU" if state.egpu_active else state.external_compute_label, 415, 84, 26, GREEN)
            if not (state.alert and state.alert.size):
                self._draw_eyes(self._eye_sample())

        def _draw_links(self, state):
            nav = cr.navigation_status_presentation(state.vehicle_navi_available,
                    state.external_nav_active or bool(state.navi_dashboard and state.navi_dashboard.connected))
            # Keep the four C3 indicators in fixed slots, even when inactive.
            self._type("GPS", 326, 41, 31, LINK_SKY if state.gps_fix else LINK_OFF, align=.5)
            label, mode = nav or ("NAVI", None)
            nav_color = LINK_OFF if not nav else VEHICLE_NAV_PINK if mode == 3 else cr.AMBER
            self._type(label, 414, 41, 31, nav_color, align=.5)
            self._type("ROUTE", 522, 41, 31, ROUTE_MINT if state.external_route_active else LINK_OFF, align=.5)
            self._type("APM" if state.active_carrot == 1 else "APN", 623, 41, 31,
                       ROUTE_MINT if state.active_carrot > 0 else LINK_OFF, align=.5)
            kind = state.network_type
            network_color = LINK_OFF if kind in ("OFF", "?") else LINK_SKY
            self._type(kind, 733, 39, 29, network_color, align=.5)
            if kind in ("Wi-Fi", "2G", "3G", "4G", "5G"):
                for i in range(5):
                    rl.draw_circle(701 + 16 * i, 67, 5, rl_color(network_color if i < state.network_strength else LINK_OFF))

        _eye_source = None

        def _eye_sample(self):
            if not live:
                return None
            if hasattr(self, "host_health"):
                from hud_protocol import read_snapshot
                snapshot = read_snapshot()
                if snapshot:
                    received, data = snapshot
                    eyes = data.get("dm_eyes")
                    if eyes and 0 <= time.monotonic() - received < eyes[0]:
                        return eyes
                return None
            if self._eye_source is None:
                from usb_dm import EyeSource
                self._eye_source = EyeSource()
            return self._eye_source.sample()

        def _draw_eyes(self, sample):
            if not sample:
                return
            _, label, x, y, left, right = sample
            cx, cy = 941, cr.TPMS_STATUS_VALUE_CENTER_Y - 13
            pearl, unknown = (244, 237, 223), (145, 145, 153)
            warning = label in ("DM ALERT", "DM LIMIT")
            color = (255, 151, 105) if warning else pearl if label == "DM FACE" else unknown
            if label == "DM HANDS":
                color = (160, 204, 229)
                rl.draw_ring(rl.Vector2(cx, cy), 21, 24, 0, 360, 32, rl_color(color))
                for dx, dy in ((-21,-5), (21,-5), (0,21)):
                    rl.draw_line_ex(rl.Vector2(cx,cy), rl.Vector2(cx+dx,cy+dy), 3, rl_color(color))
            else:
                # Match the original pearl eyes. An unknown eyelid has no pupil.
                for ex, openness in ((cx - 25, left), (cx + 25, right)):
                    h = 22 * (openness if openness is not None else 1)
                    eye = color if warning or openness is not None else unknown
                    rl.draw_ellipse(ex, int(cy), 20, h + 2, rl_color(INK))
                    rl.draw_ellipse(ex, int(cy), 18, h, rl_color(eye))
                    if openness is not None and openness > .22:
                        px, py = round(ex + x * 5), round(cy + y * h * .14)
                        radius = min(10, h * .55)
                        rl.draw_circle(px, py, radius, rl_color((42, 36, 32)))
                        rl.draw_circle_v(rl.Vector2(px+radius*.28, py-radius*.32), radius*.28, rl_color(WHITE))
            self._type(label, cx, cy + 37, 21, color, align=.5)

        def _camera_vehicle_metric(self, vehicle, radar_info_mode, marker, ring_base, lead_one, lead_two):
            if not self._usb_drive:
                return super()._camera_vehicle_metric(vehicle, radar_info_mode, marker, ring_base, lead_one, lead_two)
            lead = cr.vehicle_has_lead_one_metrics(vehicle) and not vehicle.cut_in
            stopped = cr.camera_overlay_vehicle_is_stopped(vehicle)
            texts = []
            if vehicle.label and (vehicle.primary or vehicle.cut_in):
                name = vehicle.label.upper()
                if not (name.startswith(("L1", "L2")) or "CUT-IN" in name):
                    texts.append(vehicle.label)
            if (stopped or cr.radar_info_shows_distance(radar_info_mode)) and vehicle.longitudinal_m is not None:
                texts.append(cr.format_radar_distance(vehicle.longitudinal_m, self.is_metric))
            if not stopped and cr.radar_info_shows_speed(radar_info_mode) and vehicle.absolute_speed_kph is not None:
                speed = cr.display_speed(vehicle.absolute_speed_kph, self.is_metric)
                texts.append(f"{speed:.0f} {cr.speed_unit(self.is_metric)}")
            if not texts:
                return None
            size = LEAD_FONT_SIZE if lead else 17 if vehicle.primary or vehicle.cut_in else 15
            half, step = size * DIGIT_HEIGHT * .5, size * DIGIT_HEIGHT + METRIC_GAP
            if lead:  # directly above the lead vehicle
                first = marker.y - METRIC_GAP - half - step * (len(texts) - 1)
            else:  # directly below every other track
                first = marker.y + marker.height + METRIC_GAP + half
            x = marker.x + marker.width * .5
            lines = tuple(cr.VehicleMetricLine(text, x, first + i * step, size) for i, text in enumerate(texts))
            color = lead_text_color(vehicle, self._ego_kph) if lead else (*ring_base[:3], 240)
            return cr.VehicleMetricLabel(vehicle, lines, color, 1.5)

        def _draw_camera_overlay_radar_point(self, point, projection, scene_shift_x_m, radar_info_mode):
            if not self._usb_drive:
                return super()._draw_camera_overlay_radar_point(point, projection, scene_shift_x_m, radar_info_mode)
            center = cr.Vec3(point.center.x, point.center.y + cr.RADAR_TO_CAMERA_M, point.center.z)
            screen = self._camera_overlay_screen_xy(center, projection, scene_shift_x_m)
            if screen is None:
                return
            radius = max(2.5, min(5.0, 40.0 / max(6.0, abs(point.longitudinal_m))))
            rl.draw_rectangle_rec(rl.Rectangle(screen[0] - radius, screen[1] - radius, radius * 2, radius * 2),
                                  rl_color(point.color, 225))
            if not cr.radar_info_shows_radar_points(radar_info_mode):
                return
            texts = []
            if cr.radar_info_shows_distance(radar_info_mode):
                texts.append(cr.format_radar_distance(point.longitudinal_m, self.is_metric))
            if point.absolute_speed_kph is not None:
                speed = cr.display_speed(point.absolute_speed_kph, self.is_metric)
                texts.append(f"{speed:.0f} {cr.speed_unit(self.is_metric)}")
            size = 15
            first = screen[1] + radius + METRIC_GAP + size * DIGIT_HEIGHT * .5
            for i, text in enumerate(texts):
                self._draw_world_label_text(text, screen[0], first + i * (size * DIGIT_HEIGHT + METRIC_GAP),
                                            size, (*cr.WHITE[:3], 220), anchor="center")

        def _draw_vehicle_metric_labels(self, labels, bounds=None):
            if self._usb_drive and bounds is None:
                labels = [replace(label, color=lead_text_color(label.vehicle, self._ego_kph))
                          if cr.vehicle_has_lead_one_metrics(label.vehicle) and not label.vehicle.cut_in else label
                          for label in labels]
            return super()._draw_vehicle_metric_labels(labels, bounds)

        def _draw_center_clock(self, state, **kwargs):
            if not self._usb_drive:
                return super()._draw_center_clock(state, **kwargs)

        def _draw_git_status(self, status, network_address=None, actual_fps=None):
            if not self._usb_drive:
                return super()._draw_git_status(status, network_address, actual_fps)
            if network_address:
                self._type(network_address, 862, 444, 23, align=1., room=170)
            if actual_fps:
                self._type(f"{actual_fps:.1f} Hz", 862, 413, 22, align=1.)

        def _draw_trip_report_panel_contents(self, state):
            if not self._modern(state):
                return super()._draw_trip_report_panel_contents(state)
            report = state.trip_report or cr.TripReportState()
            x = self._information_panel_x(cr.TRIP_REPORT_PANEL_X)
            ko = self.language == cr.CLUSTER_LANGUAGE_KO
            def text(value, dx, y, size, color=WHITE, **kw):
                self._type(value, x + dx, y, size, color, shadow=False, **kw)
            rl.draw_rectangle(int(x), 0, 796, 480, rl_color((14, 18, 24)))
            rl.draw_rectangle(int(x+485), 25, 2, 430, rl_color((52, 61, 72)))
            text("주행 요약" if ko else "DRIVE", 33, 49, 33)
            text(self._trip_format_time(report.duration_s), 451, 49, 43, GOLD, heavy=True, align=1., room=245)
            unit = cr.speed_unit(self.is_metric)
            metrics = (
                ("거리", "Distance", self._format_navi_distance(report.distance_m)),
                ("평균속도", "Average", f"{cr.display_speed(report.average_speed_kph, self.is_metric):.1f} {unit}"),
                ("자동주행", "Assisted", f"{report.auto_ratio_percent:.0f}%"),
                ("최고속도", "Maximum", f"{cr.display_speed(report.max_speed_kph, self.is_metric):.1f} {unit}"),
                ("최대가속", "Max accel", f"{report.max_accel_mps2:+.2f} m/s²"),
                ("최대감속", "Max decel", f"{report.max_decel_mps2:+.2f} m/s²"),
            )
            for i, (kr, en, value) in enumerate(metrics):
                left, top = 33 + i % 2 * 218, 114 + i // 2 * 99
                text(kr if ko else en, left, top, 24, MUTED)
                text(value, left, top+43, 42, heavy=True, room=199)
            for i, (label, count) in enumerate(zip(("급가속", "급감속", "급코너") if ko else ("Accel", "Brake", "Corner"),
                    (report.hard_accel_count, report.hard_brake_count, report.hard_corner_count))):
                text(label, 33 + i * 150, 430, 24, MUTED)
                text(count, 145 + i * 150, 430, 33, GOLD if count else WHITE, align=1.)
            old = self._usb_drive
            self._usb_drive = True
            try:
                self._draw_system_health_card(state, self._system_stats.sample(), x+497, 9, 284, 459,
                                              panel_bg=(14,18,24), panel_outline=(35,43,54), text_color=WHITE,
                                              muted_color=MUTED, target_fill=(14,18,24))
            finally:
                self._usb_drive = old

    return DriveRenderer
