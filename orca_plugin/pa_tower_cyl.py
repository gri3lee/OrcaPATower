# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Cylindrical PA Tower"
# description = "Generates G-code of a cylindrical pressure advance tower: one band per PA value, seams on a spiral, values printed on the skirt opposite each seam."
# author = "SWRoslynMCP"
# version = "0.5.6"
# ///
"""Cylindrical PA tower for OrcaSlicer 2.5 (Script plugin).

The tower is a thin cylinder (2 wall loops by default) standing on a round skirt (solid base disk).
Every PA value gets its own band of height band_height; the seam of each band is turned by 360/N degrees,
so the seams climb the tower on a spiral. The value of each band is printed radially on the skirt, right
under its seam, and the acceleration / speed are printed on a tab in front of the skirt.
Tower height = N bands * band_height, N = (PA end - PA start) / PA step + 1.

The plugin reads the selected printer / filament / process presets (read only), shows a dialog with the
calibration parameters and writes a ready .gcode file (Documents/OrcaPA). The same file runs without
OrcaSlicer for testing:  python pa_tower_cyl.py --test out.gcode [out.svg]
"""
import datetime
import math
import os
import re
import sys

try:
    import orca  # embedded module, present only inside OrcaSlicer
except ImportError:
    orca = None

PLUGIN_NAME = "Cylindrical PA Tower"
PLUGIN_VERSION = "0.5.6"
OUT_DIR = os.path.join(os.path.expanduser("~"), "Documents", "OrcaPA")

# defaults per extruder type: (PA start, PA end, PA step)
EXTRUDER_DEFAULTS = {"direct": (0.0, 0.06, 0.002), "bowden": (0.0, 0.6, 0.02)}

DEFAULT_PARAMS = {
    "extruder": "direct",
    "pa_start": 0.0,
    "pa_end": 0.06,
    "pa_step": 0.002,
    "print_values": True,
    "accel": 2500.0,       # mm/s2 for the tower walls
    "speed": 160.0,        # mm/s for the tower walls
    "diameter": 0.0,       # outer diameter of the tower, mm; 0 = auto from speed / acceleration
    "band_height": 5.0,    # height of one PA band (one seam), mm
    "wall_loops": 2,
    "skirt_diameter": 0.0,  # 0 = auto: tower + room for the PA labels
    "layer_height": 0.2,
    "base_layers": 1,      # solid skirt layers (one is enough; digits stand on it)
    "text_layers": 2,      # raised digits on top of the skirt
    "text_height": 3.0,    # digit height (tangential), mm
    "start_angle": -90.0,  # seam of the first band: -90 = front of the bed
    "purge_line": False,   # own purge line; off by default: Klipper START_PRINT macros purge themselves
                           # (LINE_PURGE) once the objects are defined before START_PRINT
    "open_after": True,    # hand the G-code to OrcaSlicer (needs Preferences > single instance)
    "send_to_printer": False,  # upload to the printer host of the printer preset (Moonraker), after a confirmation
    "start_print": False,      # ... and start printing it
}

# config keys read from the presets
CONFIG_KEYS = [
    "gcode_flavor", "nozzle_diameter", "line_width", "outer_wall_line_width", "inner_wall_line_width",
    "initial_layer_line_width", "initial_layer_print_height", "filament_diameter", "filament_flow_ratio",
    "nozzle_temperature", "nozzle_temperature_initial_layer", "curr_bed_type",
    "hot_plate_temp", "hot_plate_temp_initial_layer", "cool_plate_temp", "cool_plate_temp_initial_layer",
    "eng_plate_temp", "eng_plate_temp_initial_layer", "textured_plate_temp", "textured_plate_temp_initial_layer",
    "supertack_plate_temp", "supertack_plate_temp_initial_layer",
    "textured_cool_plate_temp", "textured_cool_plate_temp_initial_layer",
    "printable_area", "printable_height", "retraction_length", "retraction_speed", "deretraction_speed",
    "travel_speed", "initial_layer_speed", "initial_layer_acceleration", "fan_max_speed",
    "close_fan_the_first_x_layers", "seam_gap", "filament_max_volumetric_speed", "filament_type",
    "machine_start_gcode", "machine_end_gcode", "filament_start_gcode", "filament_end_gcode",
    "host_type", "print_host", "printhost_apikey",
    "z_offset", "z_hop", "retract_lift_above", "retract_lift_below", "retraction_minimum_travel", "auxiliary_fan",
    "additional_cooling_fan_speed", "exclude_object", "gcode_label_objects", "before_layer_change_gcode",
    "layer_change_gcode", "filament_density",
    "layer_height", "wall_sequence", "wall_direction", "wipe", "wipe_distance", "retract_before_wipe", "wipe_speed",
    "role_based_wipe_speed", "wipe_on_loops", "default_jerk", "outer_wall_jerk", "outer_wall_flow_ratio",
    "inner_wall_jerk", "inner_wall_flow_ratio", "initial_layer_infill_speed", "initial_layer_jerk",
    "first_layer_flow_ratio", "bottom_solid_infill_flow_ratio", "internal_solid_infill_line_width",
    "internal_solid_infill_speed", "internal_solid_infill_acceleration", "infill_jerk",
    "internal_solid_infill_flow_ratio", "top_surface_line_width", "top_surface_speed", "top_surface_acceleration",
    "top_surface_jerk", "top_solid_infill_flow_ratio", "travel_acceleration", "travel_jerk",
    "initial_layer_travel_speed", "initial_layer_travel_acceleration", "initial_layer_travel_jerk",
    "print_flow_ratio", "accel_to_decel_enable", "accel_to_decel_factor", "min_layer_height",
    "filament_max_external_volumetric_speed",
    "printer_model", "pressure_advance", "inner_wall_speed", "inner_wall_acceleration", "default_acceleration",
    # only copied into the CONFIG_BLOCK at the end of the file (OrcaSlicer's G-code viewer reads them)
    "machine_max_acceleration_x", "machine_max_acceleration_y", "machine_max_acceleration_z",
    "machine_max_acceleration_e", "machine_max_acceleration_extruding", "machine_max_acceleration_retracting",
    "machine_max_acceleration_travel", "machine_max_speed_x", "machine_max_speed_y", "machine_max_speed_z",
    "machine_max_speed_e", "machine_max_jerk_x", "machine_max_jerk_y", "machine_max_jerk_z", "machine_max_jerk_e",
    "machine_min_extruding_rate", "machine_min_travel_rate", "printer_settings_id", "filament_settings_id",
    "filament_colour", "default_filament_colour",
]

# values used when a key is missing (also the offline test printer: Creality K1C, PLA)
FALLBACK_CONFIG = {
    "gcode_flavor": "klipper", "nozzle_diameter": "0.4", "line_width": "0.42", "outer_wall_line_width": "0.42",
    "inner_wall_line_width": "0.45", "initial_layer_line_width": "0.5", "initial_layer_print_height": "0.2",
    "filament_diameter": "1.75", "filament_flow_ratio": "1", "nozzle_temperature": "206",
    "nozzle_temperature_initial_layer": "208", "curr_bed_type": "High Temp Plate",
    "hot_plate_temp": "55", "hot_plate_temp_initial_layer": "55",
    "printable_area": "0x0,220x0,220x220,0x220", "printable_height": "250",
    "retraction_length": "0.8", "retraction_speed": "40", "deretraction_speed": "40", "travel_speed": "500",
    "initial_layer_speed": "60", "initial_layer_acceleration": "1000", "fan_max_speed": "100",
    "close_fan_the_first_x_layers": "1", "seam_gap": "10%", "filament_max_volumetric_speed": "12",
    "filament_type": "PLA", "printer_model": "Creality K1C", "pressure_advance": "0.026",
    "machine_start_gcode": "M140 S0\\nM104 S0\\nSTART_PRINT EXTRUDER_TEMP=[nozzle_temperature_initial_layer] "
                           "BED_TEMP=[bed_temperature_initial_layer_single]\\n",
    "machine_end_gcode": "END_PRINT", "filament_start_gcode": "\"; Filament gcode\\n\"", "filament_end_gcode": "",
}

BED_TEMP_KEYS = {
    "Cool Plate": "cool_plate_temp", "Engineering Plate": "eng_plate_temp", "High Temp Plate": "hot_plate_temp",
    "Smooth PEI Plate": "hot_plate_temp", "Textured PEI Plate": "textured_plate_temp",
    "SuperTack Plate": "supertack_plate_temp", "Textured Cool Plate": "textured_cool_plate_temp",
}


# ------------------------------------------------------------------------------------------------
# config helpers
# ------------------------------------------------------------------------------------------------
def unescape(s: str) -> str:
    """Orca serializes strings C-style (\\n, \\", \\\\) and string vectors with quotes."""
    if s is None:
        return ""
    s = str(s)
    if len(s) >= 2 and s[0] == '"' and s.endswith('"') and not s.endswith('\\"'):
        s = s[1:-1]
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "", '"': '"', "\\": "\\"}.get(n, "\\" + n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def first(v) -> str:
    """First value of a vector option ('208,208' -> '208'); plain values unchanged."""
    s = "" if v is None else str(v)
    if "," in s and "x" not in s:
        s = s.split(",")[0]
    return s.strip()


class Cfg:
    def __init__(self, raw: dict):
        self.raw = dict(FALLBACK_CONFIG)
        self.raw.update({k: v for k, v in raw.items() if v not in (None, "")})
        self.missing = [k for k in CONFIG_KEYS if k not in raw or raw.get(k) in (None, "")]

    def s(self, key, default=""):
        return first(self.raw.get(key, default))

    def f(self, key, default=0.0):
        v = self.s(key)
        try:
            return float(v.rstrip("%"))
        except ValueError:
            return float(default)

    def width(self, key):
        """Line width: absolute mm or % of the nozzle; 0 -> line_width."""
        v = self.s(key) or self.s("line_width")
        nozzle = self.f("nozzle_diameter", 0.4)
        try:
            w = nozzle * float(v[:-1]) / 100 if v.endswith("%") else float(v)
        except ValueError:
            w = 0.0
        if w <= 0:
            w = nozzle * 1.125   # OrcaSlicer's default for a 0 width (Flow::auto_extrusion_width)
        return w

    def text(self, key):
        return unescape(self.raw.get(key, ""))

    def bed_temp(self, initial: bool):
        base = BED_TEMP_KEYS.get(self.s("curr_bed_type"), "hot_plate_temp")
        key = base + ("_initial_layer" if initial else "")
        t = self.f(key, -1)
        if t <= 0 and base != "hot_plate_temp":
            t = self.f("hot_plate_temp" + ("_initial_layer" if initial else ""), 60)
        return t

    def bed_area(self):
        pts = []
        for p in self.raw.get("printable_area", "0x0,220x0,220x220,0x220").split(","):
            if "x" in p:
                a, b = p.split("x")
                pts.append((float(a), float(b)))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)


SENSITIVE_KEY = re.compile(r"apikey|api_key|password|token|secret|user|cafile|print_host|printhost|access_code|serial")


def orca_version() -> str:
    try:
        return str(orca.host.app_info().get("version") or "2.5.2")
    except Exception:
        return "2.5.2"


def read_host_config() -> dict:
    """Resolved values of the selected presets (UI thread only)."""
    bundle = orca.host.preset_bundle()
    out = {}
    keys = list(CONFIG_KEYS)
    try:  # all keys: OrcaSlicer reads the CONFIG_BLOCK of a G-code file only when it holds enough of them
        keys += [k for k in bundle.full_config_keys() if k not in CONFIG_KEYS]
    except Exception:
        pass
    for k in keys:
        try:
            v = bundle.full_config_value(k)
        except Exception:
            v = None
        if v is not None:
            out[k] = str(v)
    return out


# ------------------------------------------------------------------------------------------------
# stroke font (7-segment style): cell x 0..1 (reading direction), y 0..2 (up); polylines
# ------------------------------------------------------------------------------------------------
GLYPHS = {
    "0": [[(0, 0), (1, 0), (1, 2), (0, 2), (0, 0)]],
    "1": [[(0.5, 0), (0.5, 2), (0.2, 1.7)]],
    "2": [[(0, 2), (1, 2), (1, 1), (0, 1), (0, 0), (1, 0)]],
    "3": [[(0, 2), (1, 2), (1, 0), (0, 0)], [(0, 1), (1, 1)]],
    "4": [[(0, 2), (0, 1), (1, 1)], [(1, 2), (1, 0)]],
    "5": [[(1, 2), (0, 2), (0, 1), (1, 1), (1, 0), (0, 0)]],
    "6": [[(1, 2), (0, 2), (0, 0), (1, 0), (1, 1), (0, 1)]],
    "7": [[(0, 2), (1, 2), (1, 0)]],
    "8": [[(0, 0), (1, 0), (1, 2), (0, 2), (0, 0)], [(0, 1), (1, 1)]],
    "9": [[(0, 0), (1, 0), (1, 2), (0, 2), (0, 1), (1, 1)]],
    ".": [[(0.1, 0), (0.1, 0.35)]],
    "-": [[(0, 1), (1, 1)]],
    "V": [[(0, 2), (0.5, 0), (1, 2)]],
    "Q": [[(1, 0), (0, 0), (0, 2), (1, 2), (1, 0)], [(0.6, 0.5), (1.1, -0.2)]],
    "A": [[(0, 0), (0.5, 2), (1, 0)], [(0.25, 1), (0.75, 1)]],
    " ": [],
}
GLYPH_ADV = {".": 0.45, " ": 1.0}  # advance in cell widths (others 1.0 + gap)


def text_strokes(text, height, gap_ratio=0.6):
    """Polylines of `text` in a local frame: x along the reading direction from 0, y from -h/2 to h/2."""
    u = height / 2.0          # one glyph unit; a glyph is 1 unit wide, 2 units high
    gap = u * gap_ratio
    x0, polys = 0.0, []
    for ch in text:
        for poly in GLYPHS.get(ch, []):
            polys.append([(x0 + px * u, py * u - height / 2) for px, py in poly])
        adv = GLYPH_ADV.get(ch)
        x0 += (adv * u) if adv is not None else (u + gap)
    return polys, max(0.0, x0 - gap)


# ------------------------------------------------------------------------------------------------
# G-code writer
# ------------------------------------------------------------------------------------------------
class Role:
    """Print settings of one extrusion role, taken from the presets (only the outer wall gets the tested values)."""

    def __init__(self, name, width, speed, accel, jerk, flow=1.0):
        self.name, self.width, self.speed, self.accel, self.jerk, self.flow = name, width, speed, accel, jerk, flow


def motion_cmd(flavor, accel, jerk, cfg):
    """Acceleration (+ jerk / square corner velocity) command as OrcaSlicer writes it for the firmware."""
    if flavor == "klipper":
        s = f"SET_VELOCITY_LIMIT ACCEL={accel:.0f}"
        if cfg.s("accel_to_decel_enable") == "1":
            fac = cfg.s("accel_to_decel_factor") or "50%"
            ratio = float(fac[:-1]) / 100 if fac.endswith("%") else float(fac)
            s += f" ACCEL_TO_DECEL={accel * ratio:.0f}"
        if jerk > 0:
            s += f" SQUARE_CORNER_VELOCITY={jerk:g}"
        return [s]
    if flavor == "reprapfirmware":
        out = [f"M204 P{accel:.0f} T{accel:.0f}"]
        if jerk > 0:
            out.append(f"M566 X{jerk * 60:.0f} Y{jerk * 60:.0f}")
        return out
    out = [f"M204 S{accel:.0f}"]
    if jerk > 0:
        out.append(f"M205 X{jerk:g} Y{jerk:g}")
    return out


class Writer:
    def __init__(self, cfg: Cfg, flavor="marlin"):
        self.cfg = cfg
        self.flavor = flavor
        self.out = []
        self.x = self.y = None
        self.z = 0.0
        self.retracted = False
        fd = cfg.f("filament_diameter", 1.75)
        self.fil_area = math.pi * fd * fd / 4
        # global flow: filament flow ratio x process flow ratio; every role adds its own ratio
        self.flow = (cfg.f("filament_flow_ratio", 1.0) or 1.0) * (cfg.f("print_flow_ratio", 1.0) or 1.0)
        self.retr_len = cfg.f("retraction_length", 0.8)
        self.retr_f = cfg.f("retraction_speed", 40) * 60
        self.deretr_f = (cfg.f("deretraction_speed", 0) or cfg.f("retraction_speed", 40)) * 60
        self.travel_speed = cfg.f("travel_speed", 200)
        self.travel_f = self.travel_speed * 60
        self.e_total = 0.0
        self.feature = None
        self.role = None
        self.z_offset = cfg.f("z_offset", 0.0)
        self.z_hop = cfg.f("z_hop", 0.0)
        self.hop_above = cfg.f("retract_lift_above", 0.0)
        self.hop_below = cfg.f("retract_lift_below", 0.0)
        self.min_travel = cfg.f("retraction_minimum_travel", 1.0)
        self.z_f = min(self.travel_f, (cfg.f("machine_max_speed_z", 0) or 10) * 60)
        self.wipe = cfg.s("wipe") == "1"
        self.wipe_dist = cfg.f("wipe_distance", 0.0)
        rbw = cfg.s("retract_before_wipe") or "100%"
        self.before_wipe = float(rbw[:-1]) / 100 if rbw.endswith("%") else 1.0
        self.wipe_speed_pct = cfg.s("wipe_speed") or "80%"
        self.role_wipe = cfg.s("role_based_wipe_speed") == "1"
        self.travel_motion = (0.0, 0.0)  # (accel, jerk) for travels, set by generate()
        self.motion = None               # what the firmware has now
        self.hist = []                   # points of the current continuous extrusion (for wipe)
        self.time_s = 0.0          # rough print time: path length / feed rate (no acceleration)
        self.layer_time = []       # time_s at the start of every layer

    def emit(self, s):
        self.out.append(s)

    def comment(self, s):
        self.out.append("; " + s)

    def set_motion(self, accel, jerk):
        if accel > 0 and self.motion != (accel, jerk):
            prev_jerk = self.motion[1] if self.motion else None
            for line in motion_cmd(self.flavor, accel, jerk if jerk != prev_jerk else 0, self.cfg):
                self.emit(line)
            self.motion = (accel, jerk)

    def use_role(self, role, h):
        self.role = role
        self.set_feature(role.name, role.width, h)

    def set_feature(self, name, width, height):
        if self.feature != (name, round(width, 3), round(height, 3)):
            self.feature = (name, round(width, 3), round(height, 3))
            self.out.append(f";TYPE:{name}")
            self.out.append(f";WIDTH:{width:.3f}")
            self.out.append(f";HEIGHT:{height:.3f}")

    def e_for(self, length, w, h, role_flow=1.0):
        area = (w - h) * h + math.pi * (h / 2) ** 2   # Orca's flat oval cross section
        return length * area * self.flow * role_flow / self.fil_area

    def zcmd(self, z):
        return f"G1 Z{z + self.z_offset:.3f} F{self.z_f:.0f}"

    def _wipe_speed(self):
        if self.role_wipe and self.role is not None:
            return self.role.speed
        v = self.wipe_speed_pct
        return self.travel_speed * float(v[:-1]) / 100 if v.endswith("%") else float(v or self.travel_speed)

    def retract(self):
        """Retract like OrcaSlicer: with wipe on, retract_before_wipe of the length at once, the rest while the
        nozzle moves back along the path it has just printed (wipe_distance)."""
        if self.retracted or self.retr_len <= 0:
            return
        if self.wipe and self.wipe_dist > 0 and len(self.hist) >= 2:
            first_part = self.retr_len * self.before_wipe
            rest = self.retr_len - first_part
            if first_part > 0:
                self.emit(f"G1 E-{first_part:.3f} F{self.retr_f:.0f}")
                self.time_s += first_part / (self.retr_f / 60)
            path, left = [], self.wipe_dist
            pts = list(reversed(self.hist))
            for a, b in zip(pts, pts[1:]):
                seg = math.hypot(b[0] - a[0], b[1] - a[1])
                if seg <= 1e-9:
                    continue
                if seg >= left:
                    t = left / seg
                    path.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, left))
                    left = 0
                    break
                path.append((b[0], b[1], seg))
                left -= seg
            done = self.wipe_dist - left
            vf = self._wipe_speed() * 60
            self.emit(";WIPE_START")
            for x, y, seg in path:
                e = rest * seg / done if done > 0 else 0
                self.emit(f"G1 X{x:.3f} Y{y:.3f} E-{e:.5f} F{vf:.0f}")
                self.time_s += seg / (vf / 60)
                self.x, self.y = x, y
            self.emit(";WIPE_END")
            if done <= 0 and rest > 0:
                self.emit(f"G1 E-{rest:.3f} F{self.retr_f:.0f}")
        else:
            self.emit(f"G1 E-{self.retr_len:.3f} F{self.retr_f:.0f}")
            self.time_s += self.retr_len / (self.retr_f / 60)
        self.hist = []
        self.retracted = True

    def unretract(self):
        if self.retracted:
            self.emit(f"G1 E{self.retr_len:.3f} F{self.deretr_f:.0f}")
            self.time_s += self.retr_len / (self.deretr_f / 60)
            self.retracted = False

    def travel(self, x, y, retract_over=1.5):
        if self.x is not None and math.hypot(x - self.x, y - self.y) < 1e-4:
            return
        d = 50.0 if self.x is None else math.hypot(x - self.x, y - self.y)
        far = self.x is None or d > max(retract_over, self.min_travel)
        hop = 0.0
        if far:
            self.retract()
            if (self.z_hop > 0 and self.z >= self.hop_above
                    and (self.hop_below <= 0 or self.z <= self.hop_below)):
                hop = self.z_hop   # lift over the printed digits / walls, like OrcaSlicer's z hop
        self.set_motion(*self.travel_motion)
        if hop:
            self.emit(self.zcmd(self.z + hop))
        self.emit(f"G1 X{x:.3f} Y{y:.3f} F{self.travel_f:.0f}")
        if hop:
            self.emit(self.zcmd(self.z))
        self.time_s += d / (self.travel_f / 60) + (2 * hop / (self.z_f / 60) if hop else 0)
        self.x, self.y = x, y
        self.hist = [(x, y)]

    def extrude_to(self, x, y, h, speed=None):
        """Extrude to (x, y) with the current role (width, flow, speed, accel, jerk); speed overrides the role's."""
        role = self.role
        self.set_motion(role.accel, role.jerk)
        self.unretract()
        d = math.hypot(x - self.x, y - self.y)
        if d < 1e-4:
            return
        f = speed or role.speed
        e = self.e_for(d, role.width, h, role.flow)
        self.e_total += e
        self.time_s += d / f
        self.emit(f"G1 X{x:.3f} Y{y:.3f} E{e:.5f} F{f * 60:.0f}")
        self.x, self.y = x, y
        if not self.hist:
            self.hist = [(x, y)]
        self.hist.append((x, y))
        if len(self.hist) > 400:
            self.hist = self.hist[-200:]

    def polyline(self, pts, h, retract_over=1.5):
        self.travel(*pts[0], retract_over=retract_over)
        for p in pts[1:]:
            self.extrude_to(p[0], p[1], h)

    def move_inward(self, x, y):
        """OrcaSlicer's wipe_on_loops: a small move into the part before leaving a closed loop."""
        self.set_motion(*self.travel_motion)
        d = math.hypot(x - self.x, y - self.y)
        self.emit(f"G1 X{x:.3f} Y{y:.3f} F{self.travel_f:.0f} ; move inwards before leaving the loop")
        self.time_s += d / (self.travel_f / 60)
        self.x, self.y = x, y

    def layer(self, index, z, h, before="", after=""):
        self.layer_time.append(self.time_s)
        self.emit(f"@@PROGRESS {index}")   # replaced by M73 P.. R.. once the total time is known
        self.emit(";LAYER_CHANGE")
        self.emit(f";Z:{z:.3f}")
        self.emit(f";HEIGHT:{h:.3f}")
        if before:
            self.emit(before)
        self.retract()
        self.emit(self.zcmd(z))
        self.time_s += abs(z - self.z) / (self.z_f / 60)
        self.z = z
        self.feature = None
        if after:
            self.emit(after)

    def finish_progress(self):
        """M73 P<percent> R<minutes left> at every layer change (Klipper / Marlin progress on the screen)."""
        total = max(self.time_s, 1e-6)
        for i, line in enumerate(self.out):
            if line.startswith("@@PROGRESS "):
                t = self.layer_time[int(line.split()[1])]
                self.out[i] = f"M73 P{int(100 * t / total)} R{int(round((total - t) / 60))}"


# ------------------------------------------------------------------------------------------------
# placeholders of start / end G-code
# ------------------------------------------------------------------------------------------------
def fill_placeholders(text, values: dict, warnings: list, where: str):
    def val(name, idx):
        if name not in values:
            return None
        v = values[name]
        if isinstance(v, (list, tuple)):
            v = v[int(idx)] if idx is not None and int(idx) < len(v) else v[0]
        elif isinstance(v, str) and idx is not None and "," in v:
            parts = v.split(",")
            v = parts[int(idx)] if int(idx) < len(parts) else parts[0]
        elif isinstance(v, str):
            v = first(v)
        if isinstance(v, float):
            v = f"{v:.3f}".rstrip("0").rstrip(".")
        return str(v)

    def sub(m):
        name, idx = m.group(1), m.group(2)
        v = val(name, idx)
        if v is None:
            warnings.append(f"{where}: unknown placeholder {m.group(0)}")
            return m.group(0)
        return v

    text = re.sub(r"\[([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?\]", sub, text)
    text = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?\}", sub, text)
    if re.search(r"\{[^}]*\b(if|else|endif)\b", text):
        warnings.append(f"{where}: conditional blocks {{if}} are not evaluated, check the result")
    return text


# ------------------------------------------------------------------------------------------------
# the tower
# ------------------------------------------------------------------------------------------------
def pa_values(p):
    start, end, step = float(p["pa_start"]), float(p["pa_end"]), float(p["pa_step"])
    if step <= 0:
        raise ValueError("Крок PA має бути більшим за 0")
    if end < start:
        raise ValueError("Кінцеве PA менше за початкове")
    n = int(math.floor((end - start) / step + 1e-9)) + 1
    s = f"{step:.6f}".rstrip("0")
    dec = len(s.split(".")[1]) if "." in s else 0
    dec = max(dec, len(f"{start:.6f}".rstrip("0").split(".")[1]) if "." in f"{start:.6f}".rstrip("0") else 0)
    return [round(start + i * step, 6) for i in range(n)], dec


def accel_cmd(flavor, a):
    if flavor == "klipper":
        return f"SET_VELOCITY_LIMIT ACCEL={a:.0f}"
    if flavor == "reprapfirmware":
        return f"M204 P{a:.0f} T{a:.0f}"
    return f"M204 S{a:.0f}"


def pa_cmd(flavor, v):
    if flavor == "klipper":
        return f"SET_PRESSURE_ADVANCE ADVANCE={v:.4f}"
    if flavor == "reprapfirmware":
        return f"M572 D0 S{v:.4f}"
    return f"M900 K{v:.4f}"


def circle_pts(cx, cy, r, a0_deg, gap_mm=0.0, seg_len=0.5):
    """Closed CCW loop of radius r starting at angle a0, stopping gap_mm short of the start."""
    n = max(72, int(math.ceil(2 * math.pi * r / seg_len)))
    sweep = 2 * math.pi - (gap_mm / r if r > 0 else 0)
    a0 = math.radians(a0_deg)
    return [(cx + r * math.cos(a0 + sweep * i / n), cy + r * math.sin(a0 + sweep * i / n)) for i in range(n + 1)]


MIN_DIAMETER = 30.0
CENTRIPETAL_MARGIN = 1.25   # r >= margin * v^2 / a: the head keeps the set speed on the circle
STABILITY_RATIO = 4.0      # auto diameter >= tower height / 4
CRUISE_SHARE = 0.5          # at least half of the loop at constant speed


def auto_diameter(speed, accel):
    """Smallest tower diameter for speed v and acceleration a, rounded up to 5 mm.
    - centripetal: on a circle of radius r the head holds v only while v^2 / r <= a;
    - straight budget: accelerating after the seam + braking before it take v^2 / a of the loop,
      the rest (CRUISE_SHARE) is printed at constant speed."""
    v, a = float(speed), float(accel)
    if v <= 0 or a <= 0:
        raise ValueError("Швидкість і прискорення мають бути більшими за 0")
    d_centripetal = 2 * CENTRIPETAL_MARGIN * v * v / a
    d_ramp = (v * v / a) / (1 - CRUISE_SHARE) / math.pi
    d = max(MIN_DIAMETER, d_centripetal, d_ramp)
    return math.ceil(d / 5.0 - 1e-9) * 5.0


def line_area(w, h):
    """Cross section of an extruded line as OrcaSlicer counts it (flat oval), mm2."""
    return (w - h) * h + math.pi * (h / 2) ** 2


def outer_flow_cap(cfg):
    """Max volumetric flow for the outer wall: filament_max_volumetric_speed, or the lower
    filament_max_external_volumetric_speed when it is set (OrcaSlicer applies it to outer walls)."""
    caps = [v for v in (cfg.f("filament_max_volumetric_speed", 0), cfg.f("filament_max_external_volumetric_speed", 0))
            if v > 0]
    return min(caps) if caps else 0.0


def flow_of(speed, w, h):
    """Volumetric flow of a line, mm3/s."""
    return speed * line_area(w, h)


def apply_limits(cfg, speed, accel, w, lh, volumetric=True, max_vol=None):
    """Clamp the wall speed / acceleration to the presets, as OrcaSlicer's own calibrations do:
    speed <= filament max volumetric speed / line cross section, <= machine max speed X/Y;
    acceleration <= machine max acceleration (extruding, X, Y). Returns (speed, accel, notes)."""
    notes = []
    if max_vol is None:
        max_vol = cfg.f("filament_max_volumetric_speed", 0)
    caps = []
    if max_vol > 0 and volumetric:
        caps.append((max_vol / line_area(w, lh), f"макс. об'ємна витрата філаменту {max_vol:g} мм³/с"))
    for k in ("machine_max_speed_x", "machine_max_speed_y"):
        v = cfg.f(k, 0)
        if v > 0:
            caps.append((v, f"{k} = {v:g} мм/с"))
    if caps:
        cap, why = min(caps)
        if speed > cap + 1e-6:
            notes.append(f"Швидкість обмежено {speed:g} → {cap:.1f} мм/с ({why})")
            speed = round(cap, 1)
    acaps = [(cfg.f(k, 0), k) for k in ("machine_max_acceleration_extruding", "machine_max_acceleration_x",
                                         "machine_max_acceleration_y")]
    acaps = [c for c in acaps if c[0] > 0]
    if acaps:
        cap, why = min(acaps)
        if accel > cap + 1e-6:
            notes.append(f"Прискорення обмежено {accel:g} → {cap:g} мм/с² ({why})")
            accel = cap
    return speed, accel, notes


def generate(params: dict, raw_cfg: dict):
    """Returns (gcode_text, info dict). Raises ValueError on bad input."""
    p = dict(DEFAULT_PARAMS)
    p.update(params or {})
    cfg = Cfg(raw_cfg or {})
    warnings = []
    flavor = cfg.s("gcode_flavor").lower() or "marlin"

    values, dec = pa_values(p)
    n = len(values)
    nozzle = cfg.f("nozzle_diameter", 0.4)
    w = cfg.width("outer_wall_line_width")
    lh = float(p["layer_height"]) or cfg.f("layer_height", 0.2)
    h0 = cfg.f("initial_layer_print_height", lh) or lh
    # tested values: speed and acceleration of the OUTER wall. Nothing is adapted to the flow: speed, layer
    # height and line width stay as set, the extrusion (E per mm, so the flow) is computed for them.
    # Only the printer's own limits (max speed / acceleration) clamp, the firmware would do it anyway.
    max_vol = outer_flow_cap(cfg)
    speed, accel, limit_notes = apply_limits(cfg, float(p["speed"]), float(p["accel"]), w, lh, volumetric=False)
    warnings += limit_notes
    q_outer = flow_of(speed, w, lh)

    # everything else comes from the selected presets, role by role, as OrcaSlicer would print it
    def pct_of(key, base):
        v = cfg.s(key)
        try:
            return base * float(v[:-1]) / 100 if v.endswith("%") else (float(v) if v else 0.0)
        except ValueError:
            return 0.0

    acc_default = cfg.f("default_acceleration", 0) or accel
    jerk_default = cfg.f("default_jerk", 0)

    def make_role(name, wkey, skey, akey, jkey, fkeys, h, s_fallback):
        rw = cfg.width(wkey)
        rs = pct_of(skey, s_fallback) or s_fallback
        ra = pct_of(akey, acc_default) or acc_default
        rs, ra, _ = apply_limits(cfg, rs, ra, rw, h)
        flow = 1.0
        for k in fkeys:
            flow *= cfg.f(k, 1.0) or 1.0
        return Role(name, rw, rs, ra, pct_of(jkey, jerk_default) or jerk_default, flow)

    r_outer = Role("Outer wall", w, speed, accel, pct_of("outer_wall_jerk", jerk_default) or jerk_default,
                   cfg.f("outer_wall_flow_ratio", 1.0) or 1.0)
    r_inner = make_role("Inner wall", "inner_wall_line_width", "inner_wall_speed", "inner_wall_acceleration",
                        "inner_wall_jerk", ["inner_wall_flow_ratio"], lh, speed)
    first_speed = cfg.f("initial_layer_speed", 30) or 30
    r_first = make_role("Bottom surface", "initial_layer_line_width", "initial_layer_infill_speed",
                        "initial_layer_acceleration", "initial_layer_jerk",
                        ["first_layer_flow_ratio", "bottom_solid_infill_flow_ratio"], h0, first_speed)
    r_solid = make_role("Internal solid infill", "internal_solid_infill_line_width", "internal_solid_infill_speed",
                        "internal_solid_infill_acceleration", "infill_jerk", ["internal_solid_infill_flow_ratio"],
                        lh, 100.0)
    r_text = make_role("Top surface", "top_surface_line_width", "top_surface_speed", "top_surface_acceleration",
                       "top_surface_jerk", ["top_solid_infill_flow_ratio"], lh, 50.0)
    travel_acc = pct_of("travel_acceleration", acc_default) or acc_default
    travel_jerk = pct_of("travel_jerk", jerk_default) or jerk_default
    w0 = r_first.width
    loops = max(1, int(p["wall_loops"]))
    band_h = float(p["band_height"])
    lpb = max(1, int(round(band_h / lh)))
    band_h = lpb * lh
    d_motion = auto_diameter(speed, accel)
    d_stable = math.ceil(n * band_h / STABILITY_RATIO / 5.0 - 1e-9) * 5.0
    D = float(p["diameter"]) or max(d_motion, d_stable)
    if D < d_motion - 1e-6:
        warnings.append(f"Діаметр {D:g} мм менший за розрахунковий {d_motion:g} мм для {speed:g} мм/с і "
                        f"{accel:g} мм/с² — голова не встигне розігнатися до заданої швидкості")
    if D < d_stable - 1e-6:
        warnings.append(f"Вежа висока й тонка (висота більша за {STABILITY_RATIO:g} діаметри) — можуть бути коливання")
    R = D / 2
    base_layers = max(1, int(p["base_layers"]))
    text_layers = max(0, int(p["text_layers"])) if p["print_values"] else 0

    if R - loops * w < 2:
        raise ValueError("Діаметр вежі замалий для такої кількості стінок")

    # layers: base (skirt) layers, then the tower bands; digits ride on the first tower layers
    z_list, h_list = [], []
    z = 0.0
    for i in range(base_layers):
        h = h0 if i == 0 else lh
        z += h
        z_list.append(z), h_list.append(h)
    z_tower0 = z
    for i in range(n * lpb):
        z += lh
        z_list.append(z), h_list.append(lh)
    total_h = z

    max_h = cfg.f("printable_height", 0)
    if max_h and total_h > max_h:
        warnings.append(f"Висота вежі {total_h:.1f} мм більша за висоту друку принтера {max_h:.0f} мм "
                        f"— зменш висоту пояса або діапазон PA")

    step_deg = 360.0 / n
    a0 = float(p["start_angle"])
    seam_gap = cfg.s("seam_gap") or "10%"
    gap_mm = nozzle * float(seam_gap[:-1]) / 100 if seam_gap.endswith("%") else float(seam_gap or 0)

    # text size: fits the arc between two neighbouring seams at the inner text radius
    r_text0 = R + 2.0
    th = min(float(p["text_height"]), 0.75 * 2 * math.pi * r_text0 / n)
    labels = [f"{v:.{dec}f}" for v in values]
    longest = max(text_strokes(s, th)[1] for s in labels)
    Rs = float(p["skirt_diameter"]) / 2 or (r_text0 + longest + 3.0 if p["print_values"] else R + 5.0)
    Rs = math.ceil(Rs - 1e-9)
    if Rs < R + 3:
        raise ValueError("Діаметр юбки має бути щонайменше на 6 мм більшим за діаметр вежі")
    if p["print_values"] and r_text0 + longest > Rs - w0:
        warnings.append("Підписи PA довші за ширину юбки — збільш діаметр юбки")

    x0, y0, x1, y1 = cfg.bed_area()
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    tab_w, tab_h = 36.0, 10.0
    front = cy - Rs - (tab_h if p["print_values"] else 0)
    margin = 8.0 if p["purge_line"] else 2.0   # room for the purge line in front of the part
    if front < y0 + margin:
        cy += y0 + margin - front
    if cx - Rs < x0 or cx + Rs > x1 or cy + Rs > y1:
        raise ValueError("Юбка не вміщається на столі")

    temp0 = cfg.f("nozzle_temperature_initial_layer", 210)
    temp = cfg.f("nozzle_temperature", temp0)
    bed0, bed = cfg.bed_temp(True), cfg.bed_temp(False)
    fan = max(0, min(255, int(round(cfg.f("fan_max_speed", 100) * 2.55))))
    fan_layer = int(cfg.f("close_fan_the_first_x_layers", 1))

    placeholder_values = dict(cfg.raw)
    placeholder_values.update({
        "bed_temperature_initial_layer_single": f"{bed0:g}", "bed_temperature_initial_layer": f"{bed0:g}",
        "bed_temperature": f"{bed:g}", "first_layer_bed_temperature": f"{bed0:g}",
        "first_layer_temperature": f"{temp0:g}", "temperature": f"{temp:g}",
        "initial_extruder": "0", "current_extruder": "0", "initial_tool": "0",
        "total_layer_count": str(len(z_list)), "max_layer_z": f"{total_h:.2f}",
        "first_layer_print_min": [f"{cx - Rs:.3f}", f"{cy - Rs - (tab_h if p['print_values'] else 0):.3f}"],
        "first_layer_print_max": [f"{cx + Rs:.3f}", f"{cy + Rs:.3f}"],
        "first_layer_print_size": [f"{2 * Rs:.3f}", f"{2 * Rs + (tab_h if p['print_values'] else 0):.3f}"],
        "first_layer_center_no_wipe_tower": [f"{cx:.3f}", f"{cy:.3f}"],
        "layer_num": "0", "layer_z": f"{h0:.3f}", "filament_extruder_id": "0",
    })

    g = Writer(cfg, flavor)
    travel_speed = g.travel_speed
    wall_order_outer_first = cfg.s("wall_sequence").lower().startswith("outer")
    loops_ccw = cfg.s("wall_direction").lower() != "cw"
    wipe_on_loops = cfg.s("wipe_on_loops") == "1"

    def layer_travel(li):
        """Travel speed / acceleration / jerk of the layer (the first layer has its own percentages)."""
        if li == 0:
            g.travel_f = (pct_of("initial_layer_travel_speed", travel_speed) or travel_speed) * 60
            g.travel_motion = (pct_of("initial_layer_travel_acceleration", travel_acc) or travel_acc,
                               pct_of("initial_layer_travel_jerk", travel_jerk) or travel_jerk)
        else:
            g.travel_f = travel_speed * 60
            g.travel_motion = (travel_acc, travel_jerk)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    # OrcaSlicer loads the settings of a G-code file (flavor, limits: PA legend and time estimate in the preview)
    # only when the header says it was generated by OrcaSlicer; the plugin runs inside OrcaSlicer and says so too
    g.emit("; HEADER_BLOCK_START")
    g.emit(f"; generated by OrcaSlicer {orca_version()} on {now} ({PLUGIN_NAME} plugin {PLUGIN_VERSION})")
    g.emit(f"; total layer number: {len(z_list)}")
    g.emit(f"; max_z_height: {total_h:.2f}")
    g.emit(f"; filament_diameter: {cfg.f('filament_diameter', 1.75):g}")
    g.emit("; HEADER_BLOCK_END")
    g.emit("")
    g.comment(f"printer: {cfg.s('printer_model')}  flavor: {flavor}  filament: {cfg.s('filament_type')}")
    g.comment(f"PA {values[0]:g} .. {values[-1]:g} step {float(p['pa_step']):g}: {n} bands x {band_h:g} mm "
              f"({lpb} layers of {lh:g} mm), tower D{2 * R:g} x {total_h:.2f} mm, {loops} wall loops")
    g.comment(f"outer wall flow {q_outer:.2f} mm3/s (line {w:g} x {lh:g} mm, filament max {max_vol:g} mm3/s)")
    g.comment(f"walls {speed:g} mm/s, accel {accel:g} mm/s2; seams turn {step_deg:.3f} deg per band "
              f"(CCW from {a0:g} deg, 0 = +X)")
    for i, v in enumerate(values):
        z_from = z_tower0 + i * band_h
        g.comment(f"band {i + 1:2d}: PA {labels[i]}  z {z_from:7.2f} .. {z_from + band_h:7.2f}  "
                  f"seam {(a0 + i * step_deg) % 360:6.1f} deg")
    g.emit("")
    # objects are defined BEFORE the start G-code, as OrcaSlicer does: Klipper START_PRINT macros use them for
    # the adaptive bed mesh and the purge line next to the part (printer.exclude_object.objects)
    label = flavor == "klipper" and cfg.s("exclude_object") != "0" and cfg.s("gcode_label_objects") != "0"
    obj = "pa_tower_cyl"
    if label:
        front_y = cy - Rs - (tab_h if p["print_values"] else 0)
        poly = [(cx + Rs * math.cos(2 * math.pi * k / 16), cy + Rs * math.sin(2 * math.pi * k / 16)) for k in range(16)]
        if p["print_values"]:   # include the tab in front
            poly = [q for q in poly if q[1] >= cy - Rs * 0.5] + [(cx - tab_w / 2, cy - Rs * 0.5), (cx - tab_w / 2, front_y),
                                                                  (cx + tab_w / 2, front_y), (cx + tab_w / 2, cy - Rs * 0.5)]
            poly.sort(key=lambda q: math.atan2(q[1] - cy, q[0] - cx))
        pts = ",".join(f"[{x:.3f},{y:.3f}]" for x, y in poly + poly[:1])
        g.emit(f"EXCLUDE_OBJECT_DEFINE NAME={obj} CENTER={cx:.3f},{cy:.3f} POLYGON=[{pts}]")
    g.emit("; --- machine start G-code ---")
    g.emit(fill_placeholders(cfg.text("machine_start_gcode"), placeholder_values, warnings, "start G-code"))
    fsg = cfg.text("filament_start_gcode").strip()
    if fsg:
        g.emit(fill_placeholders(fsg, placeholder_values, warnings, "filament start G-code"))
    g.emit("; --- PA tower ---")
    g.emit("G90")
    g.emit("G21")
    g.emit("M83")
    g.emit("G92 E0")
    g.emit("M106 S0")
    aux_fan = cfg.s("auxiliary_fan") == "1"
    aux_speed = max(0, min(255, int(round(cfg.f("additional_cooling_fan_speed", 0) * 2.55))))
    if aux_fan:
        g.emit("M106 P2 S0")
    layer_travel(0)
    g.set_motion(r_first.accel, r_first.jerk)
    g.emit(pa_cmd(flavor, values[0]))
    g.emit(g.zcmd(h0 + 0.4))

    def loop_pts(r, start_deg, gap):
        pts = circle_pts(cx, cy, r, start_deg, gap)
        if not loops_ccw:   # wall_direction = cw: mirror the loop about the seam direction
            a = math.radians(start_deg)
            ux, uy = math.cos(a), math.sin(a)
            pts = [(cx + 2 * ((x - cx) * ux + (y - cy) * uy) * ux - (x - cx),
                    cy + 2 * ((x - cx) * ux + (y - cy) * uy) * uy - (y - cy)) for x, y in pts]
        return pts

    def tower_layer(band, h):
        """Inner loops with the process preset's inner wall settings, the outer wall (the one whose seams are
        judged) with the tested speed / acceleration. Wall order and direction from the process preset."""
        seam = a0 + band * step_deg
        loop_list = [(0, R - w / 2)] + [(k, R - w - (k - 0.5) * r_inner.width) for k in range(1, loops)]
        if not wall_order_outer_first:
            loop_list.reverse()
        for k, r in loop_list:
            g.use_role(r_outer if k == 0 else r_inner, h)
            pts = loop_pts(r, seam, gap_mm)
            g.travel(*pts[0], retract_over=w * 1.6)
            for x, y in pts[1:]:
                g.extrude_to(x, y, h)
            if k == 0 and wipe_on_loops:
                # OrcaSlicer: before leaving an outer loop move inwards by a nozzle diameter, 60 deg off the
                # first segment of the loop
                (sx, sy), (nx, ny) = pts[0], pts[1]
                dl = math.hypot(nx - sx, ny - sy) or 1.0
                tx, ty = (nx - sx) / dl, (ny - sy) / dl
                rot = math.radians(60 if loops_ccw else -60)
                ix, iy = tx * math.cos(rot) - ty * math.sin(rot), tx * math.sin(rot) + ty * math.cos(rot)
                g.move_inward(sx + ix * nozzle, sy + iy * nozzle)

    def skirt_layer(li, h):
        role = r_first if li == 0 else r_solid
        g.use_role(role, h)
        lw = role.width
        radii = []
        r = Rs - lw / 2
        while r > lw * 0.75:
            radii.append(r)
            r -= lw
        if li % 2 == 1:
            radii.reverse()
        # concentric rings, each starting where the previous one ended (radial step of one line width):
        # no retraction / wipe / z hop between rings, like OrcaSlicer's concentric solid fill
        for j, r in enumerate(radii):
            pts = circle_pts(cx, cy, r, a0 + 90.0, 0.0)
            g.travel(*pts[0], retract_over=lw * 2.5)
            for x, y in pts[1:]:
                g.extrude_to(x, y, h)
        if p["print_values"]:   # tab in front of the skirt, filled with zig-zag lines along Y
            xs, x = [], -tab_w / 2 + lw / 2
            while x <= tab_w / 2 - lw / 2 + 1e-6:
                xs.append(x)
                x += lw
            for j, xx in enumerate(xs):
                y_edge = cy - math.sqrt(max(0.0, (Rs - lw * 0.5) ** 2 - xx * xx))
                ya, yb = cy - Rs - tab_h + lw / 2, y_edge
                p1, p2 = ((cx + xx, ya), (cx + xx, yb)) if j % 2 == 0 else ((cx + xx, yb), (cx + xx, ya))
                g.travel(*p1, retract_over=lw * 2.5)
                g.extrude_to(p2[0], p2[1], h)

    def text_layer(h):
        g.use_role(r_text, h)
        for i, s in enumerate(labels):
            ang = math.radians(a0 + i * step_deg)
            ux, uy = math.cos(ang), math.sin(ang)
            vx, vy = -uy, ux
            polys, length = text_strokes(s, th)
            flip = ux < -1e-9   # left half: read from the rim towards the tower, so the text is not upside down
            for poly in polys:
                if flip:
                    pts = [(cx + (r_text0 + length - px) * ux - py * vx, cy + (r_text0 + length - px) * uy - py * vy)
                           for px, py in poly]
                else:
                    pts = [(cx + (r_text0 + px) * ux + py * vx, cy + (r_text0 + px) * uy + py * vy) for px, py in poly]
                g.polyline(pts, h)
        tab_text = f"V{speed:g} A{accel:g} Q{q_outer:.1f}"
        tht = min(5.0, tab_h - 3.0)
        polys, length = text_strokes(tab_text, tht)
        if length > tab_w - 2:
            k = (tab_w - 2) / length
            polys, length = text_strokes(tab_text, tht * k)
        tx, ty = cx - length / 2, cy - Rs - tab_h / 2 + 0.5
        for poly in polys:
            g.polyline([(tx + px, ty + py) for px, py in poly], h)

    before_tpl = cfg.text("before_layer_change_gcode").strip()
    after_tpl = cfg.text("layer_change_gcode").strip()

    def layer_tpl(tpl, li, zz, where):
        if not tpl:
            return ""
        vals = dict(placeholder_values, layer_num=str(li), layer_z=f"{zz:.3f}")
        return fill_placeholders(tpl, vals, warnings, where)

    for li, (zz, h) in enumerate(zip(z_list, h_list)):
        g.layer(li, zz, h, layer_tpl(before_tpl, li, zz, "before layer change G-code"),
                layer_tpl(after_tpl, li, zz, "layer change G-code"))
        layer_travel(li)
        if li == 1:
            g.emit(f"M104 S{temp:g}")
            g.emit(f"M140 S{bed:g}")
        if li == fan_layer:
            if fan > 0:
                g.emit(f"M106 S{fan}")
            if aux_fan and aux_speed > 0:
                g.emit(f"M106 P2 S{aux_speed}")
        if li == 0 and p["purge_line"]:
            # purge line: two lines along the front edge with the first layer settings, outside the object
            g.use_role(Role("Skirt", r_first.width, min(r_first.speed, first_speed), r_first.accel, r_first.jerk,
                            r_first.flow), h)
            g.emit("; purge line")
            py = y0 + 3.0
            px0, px1 = x0 + 10.0, min(x0 + 10.0 + 100.0, x1 - 10.0)
            g.travel(px0, py)
            g.extrude_to(px1, py, h)
            g.travel(px1, py + r_first.width, retract_over=10)
            g.extrude_to(px0, py + r_first.width, h)
            g.retract()
        if label:
            g.emit(f"EXCLUDE_OBJECT_START NAME={obj}")
        if li < base_layers:
            skirt_layer(li, h)
        else:
            t = li - base_layers
            band = t // lpb
            if t % lpb == 0:
                g.emit(f"; band {band + 1}/{n}: PA {labels[band]}")
                g.emit(pa_cmd(flavor, values[band]))
            if t < text_layers:
                text_layer(h)
            tower_layer(band, h)
        if label:
            g.retract()
            g.emit(f"EXCLUDE_OBJECT_END NAME={obj}")

    g.retract()
    g.emit(g.zcmd(min(total_h + 10, max_h or total_h + 10)))
    g.emit("M106 S0")
    if aux_fan:
        g.emit("M106 P2 S0")
    g.emit("; --- machine end G-code ---")
    fend = cfg.text("filament_end_gcode").strip()
    if fend:
        g.emit(fill_placeholders(fend, placeholder_values, warnings, "filament end G-code"))
    g.emit(fill_placeholders(cfg.text("machine_end_gcode"), placeholder_values, warnings, "end G-code"))
    filament_mm = g.e_total
    g.finish_progress()
    g.emit("M73 P100 R0")
    density = cfg.f("filament_density", 1.24) or 1.24
    filament_g = filament_mm * g.fil_area * density * 1e-3
    hh, rem = divmod(int(g.time_s), 3600)
    tt = f"{hh}h {rem // 60}m {rem % 60}s" if hh else f"{rem // 60}m {rem % 60}s"
    g.emit(f"; estimated printing time (normal mode) = {tt}")
    g.emit(f"; filament used [g] = {filament_g:.2f}")
    g.emit(f"; total filament used [g] = {filament_g:.2f}")
    g.emit(f"; total layers count = {len(z_list)}")
    # OrcaSlicer's G-code viewer takes the firmware flavor (how SET_PRESSURE_ADVANCE / M900 are read), the machine
    # limits (time estimate) and the filament data from this block, like in a file it sliced itself
    block = {k: v for k, v in cfg.raw.items()
             if "\n" not in str(v) and not SENSITIVE_KEY.search(k) and re.fullmatch(r"[a-z0-9_]+", k)}
    block.update({
        "gcode_flavor": flavor, "layer_height": f"{lh:g}", "initial_layer_print_height": f"{h0:g}",
        "wall_loops": str(loops), "outer_wall_line_width": f"{w:g}", "outer_wall_speed": f"{speed:g}",
        "outer_wall_acceleration": f"{accel:g}",
        "pressure_advance": f"{values[0]:g}", "enable_pressure_advance": "1",
        # what the generated file really does (OrcaSlicer's PA tower sets the same on its object)
        "seam_slope_type": "none", "seam_slope_conditional": "0", "sparse_infill_density": "0%",
        "top_shell_layers": "0", "bottom_shell_layers": "0", "slow_down_layer_time": "0",
        "use_relative_e_distances": "1", "print_settings_id": f"{PLUGIN_NAME} {PLUGIN_VERSION}",
    })
    g.emit("")
    g.emit("; CONFIG_BLOCK_START")
    for k in sorted(block):
        g.emit(f"; {k} = {block[k]}")
    g.emit("; CONFIG_BLOCK_END")

    info = {
        "bands": n, "band_height": band_h, "diameter": D, "skirt_diameter": 2 * Rs, "layers_per_band": lpb, "tower_height": total_h,
        "layers": len(z_list), "filament_mm": filament_mm, "filament_g": filament_g, "time_s": g.time_s,
        "center": (cx, cy), "seam_step_deg": step_deg, "text_height": th, "labels": labels,
        "warnings": warnings, "missing_keys": cfg.missing, "flavor": flavor,
        "speed": speed, "accel": accel, "layer_height": lh, "flow": q_outer,
        "adaptive_line": f"<PA>,{q_outer:.2f},{accel:g}", "inner_speed": r_inner.speed, "inner_accel": r_inner.accel,
        "roles": {r.name: (round(r.width, 3), round(r.speed, 1), r.accel, r.jerk, r.flow)
                  for r in (r_first, r_solid, r_inner, r_outer, r_text)},
    }
    return "\n".join(g.out) + "\n", info


def output_name(p):
    stamp = datetime.datetime.now().strftime("%y%m%d-%H%M")
    return f"PA_tower_cyl_{float(p['pa_start']):g}-{float(p['pa_end']):g}_step{float(p['pa_step']):g}_{stamp}.gcode"


# ------------------------------------------------------------------------------------------------
# SVG preview (offline check): top view of the first text layer + unwrapped seam map
# ------------------------------------------------------------------------------------------------
def svg_preview(gcode: str, info: dict) -> str:
    cx, cy = info["center"]
    layers, cur, z, x, y = {}, None, 0.0, None, None
    for line in gcode.splitlines():
        if line.startswith(";Z:"):
            z = float(line[3:])
            cur = layers.setdefault(round(z, 3), [])
        elif line.startswith("G1 ") and cur is not None:
            d = dict((t[0], float(t[1:])) for t in line[3:].split() if t[0] in "XYZEF")
            nx, ny = d.get("X", x), d.get("Y", y)
            if "E" in d and d["E"] > 0 and x is not None and ("X" in d or "Y" in d):
                cur.append((x, y, nx, ny))
            x, y = nx, ny
    zs = sorted(layers)
    pick = [zs[0], zs[2] if len(zs) > 2 else zs[-1]]
    s = 6.0
    W = 560
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * 2}" height="{W}" viewBox="0 0 {W * 2} {W}">',
             '<rect width="100%" height="100%" fill="#fff"/>']
    for k, zz in enumerate(pick):
        ox = k * W
        color = "#999" if k == 0 else "#c0392b"
        parts.append(f'<text x="{ox + 10}" y="20" font-size="14" font-family="sans-serif">layer z={zz}</text>')
        for (x1, y1, x2, y2) in layers[zz]:
            X1, Y1 = ox + W / 2 + (x1 - cx) * s, W / 2 - (y1 - cy) * s
            X2, Y2 = ox + W / 2 + (x2 - cx) * s, W / 2 - (y2 - cy) * s
            parts.append(f'<line x1="{X1:.1f}" y1="{Y1:.1f}" x2="{X2:.1f}" y2="{Y2:.1f}" stroke="{color}" '
                         f'stroke-width="{0.42 * s:.1f}" stroke-linecap="round" opacity="0.8"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def seam_check(gcode: str, info: dict):
    """Angle of the first wall extrusion point of every band, from the G-code itself."""
    cx, cy = info["center"]
    out, band, want, x, y = [], None, False, None, None
    for line in gcode.splitlines():
        if line.startswith("; band "):
            band = line
            want = True
        elif want and line == ";TYPE:Inner wall":
            want = "wall"
        elif want == "wall" and line.startswith("G1 X") and "E" not in line:
            d = dict((t[0], float(t[1:])) for t in line[3:].split() if t[0] in "XYF")
            out.append((band, math.degrees(math.atan2(d["Y"] - cy, d["X"] - cx)) % 360,
                        math.hypot(d["X"] - cx, d["Y"] - cy)))
            want = False
    return out


# ------------------------------------------------------------------------------------------------
# dialog
# ------------------------------------------------------------------------------------------------
DIALOG_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{font-family:sans-serif;font-size:13px;margin:12px;background:var(--orca-bg,#fff);color:var(--orca-fg,#222)}
fieldset{border:1px solid #9994;border-radius:6px;margin:0 0 10px;padding:6px 10px 8px}
legend{padding:0 4px;opacity:.8}
.row{display:flex;align-items:center;justify-content:space-between;margin:5px 0}
.row input[type=text]{width:120px;padding:3px 5px}
label.r{margin-right:14px}
#info{font-size:12px;opacity:.85;margin:6px 0 10px;min-height:32px}
#info .warn{color:#d35400}
.btns{text-align:right}
button{padding:5px 18px;margin-left:8px}
button.ok{background:var(--orca-accent,#009688);color:#fff;border:0;border-radius:4px}
</style></head><body>
<fieldset><legend>Тип екструдера</legend>
<label class="r"><input type="radio" name="ext" value="direct" checked> Директ</label>
<label class="r"><input type="radio" name="ext" value="bowden"> Боуден</label></fieldset>
<fieldset><legend>Налаштування</legend>
<div class="row">Початкове ВТ (PA):<input type="text" id="pa_start"></div>
<div class="row">Кінцеве ВТ (PA):<input type="text" id="pa_end"></div>
<div class="row">Крок ВТ (PA):<input type="text" id="pa_step"></div>
<div class="row">Друк значень:<input type="checkbox" id="print_values" checked></div>
<div class="row">Прискорення:<input type="text" id="accel"></div>
<div class="row">Швидкості:<input type="text" id="speed"></div></fieldset>
<fieldset><legend>Вежа</legend>
<div class="row">Діаметр вежі, мм (0 = авто):<input type="text" id="diameter"></div>
<div class="row">Висота пояса (шва), мм:<input type="text" id="band_height"></div>
<div class="row">Стінок, шт:<input type="text" id="wall_loops"></div>
<div class="row">Висота шару, мм:<input type="text" id="layer_height"></div>
<div class="row">Діаметр юбки, мм (0 = авто):<input type="text" id="skirt_diameter"></div>
<div class="row">Шарів юбки:<input type="text" id="base_layers"></div></fieldset>
<div class="row">Власна лінія прочистки (якщо START_PRINT не прочищає):<input type="checkbox" id="purge_line"></div>
<div class="row">Відкрити G-код в Orca після генерації:<input type="checkbox" id="open_after" checked></div>
<div class="row">Надіслати на принтер (__HOST__):<input type="checkbox" id="send_to_printer" __SENDOFF__></div>
<div class="row">&nbsp;&nbsp;і почати друк:<input type="checkbox" id="start_print" __SENDOFF__></div>
<div id="info"></div>
<div class="btns"><button onclick="cancel()">Скасувати</button><button class="ok" onclick="ok()">OK</button></div>
<script>
const D = __DEFAULTS__, EXT = __EXTDEF__, MAXH = __MAXH__, LIM = __LIMITS__;
const ids = ["pa_start","pa_end","pa_step","accel","speed","diameter","band_height","wall_loops","layer_height","skirt_diameter","base_layers"];
const num = id => parseFloat(String(document.getElementById(id).value).replace(",", "."));
function fill(){ ids.forEach(i => document.getElementById(i).value = String(D[i]).replace(".", ",")); }
function info(){
  const s=num("pa_start"), e=num("pa_end"), st=num("pa_step"), bh=num("band_height"), lh=num("layer_height");
  const el=document.getElementById("info");
  if(!(st>0) || !(e>=s) || !(bh>0) || !(lh>0)){ el.innerHTML='<span class="warn">Перевір значення</span>'; return; }
  const n=Math.floor((e-s)/st+1e-9)+1, h=n*Math.max(1,Math.round(bh/lh))*lh;
  const v0=num("speed"), a0=num("accel"), d=num("diameter");
  const area=(LIM.w-lh)*lh+Math.PI*lh*lh/4;
  let v=v0, a=a0, lim=[];
  const vcaps=[];
  if(LIM.spd>0) vcaps.push([LIM.spd, `макс. швидкість принтера ${LIM.spd} мм/с`]);
  vcaps.sort((x,y)=>x[0]-y[0]); if(vcaps.length && v>vcaps[0][0]+1e-6){ v=Math.round(vcaps[0][0]*10)/10; lim.push(`швидкість ${v0} → ${v} мм/с (${vcaps[0][1]})`); }
  if(LIM.acc>0 && a>LIM.acc){ a=LIM.acc; lim.push(`прискорення ${a0} → ${a} мм/с² (ліміт принтера)`); }
  const c5=x=>Math.ceil(x/5-1e-9)*5;
  const dm=(v>0&&a>0)?c5(Math.max(__MIND__, __CM__*2*v*v/a, (v*v/a)/(1-__CS__)/Math.PI)):0, ds=c5(n*Math.max(1,Math.round(bh/lh))*lh/__SR__);
  let t=`Поясів: ${n}, висота вежі ≈ ${h.toFixed(1)} мм + юбка<br>Діаметр: ${d>0?d:Math.max(dm,ds)} мм `+
        `(розгін/гальмування на ${(v*v/a).toFixed(1)} мм шляху; мінімум для руху ${dm} мм, для стійкості ${ds} мм)`;
  const q=v*area, vmax=LIM.vol>0?LIM.vol/area:0;
  t+=`<br>Зовнішня стінка: ${v} мм/с, ${a} мм/с², лінія ${LIM.w}×${lh} мм → витрата <b>${q.toFixed(2)} мм³/с</b>; внутрішня — за пресетом процесу`;
  if(lim.length) t+=`<br><span class="warn">Ліміт принтера: ${lim.join("; ")}</span>`;
  if(d>0 && d<dm) t+=`<br><span class="warn">Замалий діаметр для такої швидкості й прискорення</span>`;
  if(MAXH && h>MAXH) t+=`<br><span class="warn">Більше за висоту друку принтера (${MAXH} мм)</span>`;
  el.innerHTML=t;
}
document.querySelectorAll('input[name=ext]').forEach(r => r.onchange = () => {
  const d=EXT[r.value]; ["pa_start","pa_end","pa_step"].forEach((k,i)=>document.getElementById(k).value=String(d[i]).replace(".",",")); info(); });
ids.forEach(i => document.getElementById(i).oninput = info);
document.getElementById("print_values").onchange = info;
function ok(){
  const r={extruder:document.querySelector('input[name=ext]:checked').value,
           print_values:document.getElementById("print_values").checked,
           open_after:document.getElementById("open_after").checked,
           purge_line:document.getElementById("purge_line").checked,
           send_to_printer:document.getElementById("send_to_printer").checked,
           start_print:document.getElementById("send_to_printer").checked && document.getElementById("start_print").checked};
  for(const i of ids){ const v=num(i); if(isNaN(v)){ alert("Некоректне значення: "+i); return; } r[i]=v; }
  window.orca.submit(r);
}
function cancel(){ if(window.orca && window.orca.close) window.orca.close(); else if(window.orca) window.orca.submit(null); }
fill(); info();
</script></body></html>"""


def html_escape(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def printer_base_url(cfg: Cfg):
    """http://host[:port] of the printer preset's Moonraker host, or None."""
    host = cfg.s("print_host").strip()
    if not host or cfg.s("host_type").lower() not in ("moonraker", "klipper", ""):
        return None
    if "://" not in host:
        host = "http://" + host
    return host.rstrip("/")


def printer_host_label(cfg: Cfg):
    url = printer_base_url(cfg)
    if not url:
        return "не налаштовано в пресеті принтера"
    return url.split("://", 1)[1]


def moonraker_upload(cfg: Cfg, path, start_print, timeout=120):
    """POST the file to Moonraker /server/files/upload (root gcodes); with start_print it starts printing.
    Returns the server's reply text. Raises on HTTP / network errors."""
    import urllib.request
    import uuid
    base = printer_base_url(cfg)
    if not base:
        raise ValueError("у пресеті принтера не задано адресу хоста (Moonraker)")
    boundary = "----PaTower" + uuid.uuid4().hex
    name = os.path.basename(path)
    with open(path, "rb") as fh:
        data = fh.read()
    parts = []
    for k, v in (("root", "gcodes"), ("print", "true" if start_print else "false")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(base + "/server/files/upload", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    key = unescape(cfg.raw.get("printhost_apikey", "")).strip()
    if key:
        req.add_header("X-Api-Key", key)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(2000).decode("utf-8", "replace")


def dialog_limits(cfg: Cfg) -> dict:
    """Preset limits for the live preview in the dialog (same rules as apply_limits)."""
    spd = [v for v in (cfg.f("machine_max_speed_x", 0), cfg.f("machine_max_speed_y", 0)) if v > 0]
    acc = [v for v in (cfg.f("machine_max_acceleration_extruding", 0), cfg.f("machine_max_acceleration_x", 0),
                       cfg.f("machine_max_acceleration_y", 0)) if v > 0]
    return {"w": cfg.width("outer_wall_line_width"), "vol": outer_flow_cap(cfg),
            "hmin": cfg.f("min_layer_height", 0.04) or 0.04,
            "spd": min(spd) if spd else 0, "acc": min(acc) if acc else 0}


def dialog_html(cfg: Cfg) -> str:
    import json
    d = {k: DEFAULT_PARAMS[k] for k in ("pa_start", "pa_end", "pa_step", "accel", "speed", "diameter",
                                         "band_height", "wall_loops", "layer_height", "skirt_diameter",
                                         "base_layers")}
    d["layer_height"] = cfg.f("layer_height", 0) or d["layer_height"]   # from the process preset
    return (DIALOG_HTML.replace("__DEFAULTS__", json.dumps(d))
            .replace("__EXTDEF__", json.dumps(EXTRUDER_DEFAULTS))
            .replace("__MAXH__", json.dumps(cfg.f("printable_height", 0)))
            .replace("__LIMITS__", json.dumps(dialog_limits(cfg)))
            .replace("__HOST__", html_escape(printer_host_label(cfg)))
            .replace("__SENDOFF__", "" if printer_base_url(cfg) else "disabled")
            .replace("__MIND__", repr(MIN_DIAMETER)).replace("__CM__", repr(CENTRIPETAL_MARGIN))
            .replace("__CS__", repr(CRUISE_SHARE)).replace("__SR__", repr(STABILITY_RATIO)))


def parse_params(res) -> dict:
    import json
    if isinstance(res, (bytes, bytearray)):
        res = res.decode("utf-8")
    if isinstance(res, str):
        res = json.loads(res)
    if isinstance(res, dict) and "pa_start" not in res:
        for key in ("data", "result", "value"):
            if isinstance(res.get(key), (dict, str)):
                return parse_params(res[key])
    p = dict(DEFAULT_PARAMS)
    for k, v in (res or {}).items():
        if k in p:
            p[k] = v
    p["wall_loops"] = int(round(float(p["wall_loops"])))
    p["base_layers"] = max(1, int(round(float(p["base_layers"]))))
    p["print_values"] = bool(p["print_values"])
    p["open_after"] = bool(p["open_after"])
    p["purge_line"] = bool(p["purge_line"])
    p["send_to_printer"] = bool(p["send_to_printer"])
    p["start_print"] = bool(p["start_print"]) and p["send_to_printer"]
    return p


# ------------------------------------------------------------------------------------------------
# OrcaSlicer glue
# ------------------------------------------------------------------------------------------------
def orca_executable():
    """orca-slicer.exe of the running OrcaSlicer (the embedded Python lives in <install>/python)."""
    names = ("orca-slicer.exe", "OrcaSlicer.exe", "orca-slicer", "OrcaSlicer")
    exe = sys.executable or ""
    if os.path.basename(exe).lower() in [n.lower() for n in names]:
        return exe
    dirs = []
    for base in (sys.base_prefix, sys.prefix, os.path.dirname(exe)):
        if base:
            dirs += [base, os.path.dirname(base)]
    dirs.append(os.path.join(os.environ.get("ProgramFiles", "C:/Program Files"), "OrcaSlicer"))
    for d in dirs:
        for n in names:
            cand = os.path.join(d, n)
            if os.path.isfile(cand):
                return cand
    return None


def open_in_orca(path):
    """Start a new OrcaSlicer window with the G-code file (preview). Returns an error text or None."""
    import subprocess
    exe = orca_executable()
    if not exe:
        return "не знайдено orca-slicer.exe"
    try:
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0x8) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        # With Preferences > "single instance" on, the new process hands the file to the running OrcaSlicer, which
        # opens it in its own G-code preview. Without it a second OrcaSlicer starts on the same data folder,
        # and 2.5.2 crashes at start-up (ACCESS_VIOLATION); with its own --datadir it runs the first-start wizard.
        subprocess.Popen([exe, path], cwd=os.path.dirname(exe), close_fds=True, creationflags=flags)
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def _run_log(text):
    """One line per step of a run in Documents/OrcaPA/pa_tower_run.log (to diagnose silent failures)."""
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(os.path.join(OUT_DIR, "pa_tower_run.log"), "a", encoding="utf-8") as fh:
            fh.write(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S ") + PLUGIN_VERSION + " " + text + "\n")
    except Exception:
        pass


def _filament_edit(changes):
    """Unsaved edit of the first filament slot's preset (like OrcaSlicer's own calibrations). Raises on failure."""
    tx = orca.host.preset.filament.begin_update(1)
    for k, v in changes.items():
        tx.set(k, v)
    tx.commit()


def disable_preset_pa():
    """Switch pressure advance off in the filament preset for the test. Returns the previous value ('1' / '0')."""
    bundle = orca.host.preset_bundle()
    before = first(bundle.full_config_value("enable_pressure_advance"))
    if before != "0":
        _filament_edit({"enable_pressure_advance": "0"})
    return before


def restore_preset_pa(value):
    try:
        _filament_edit({"enable_pressure_advance": value})
        _run_log(f"enable_pressure_advance restored to {value}")
        _notify(f"Вежа PA: PA у пресеті філаменту повернуто ({'увімкнено' if value == '1' else 'вимкнено'}).")
    except Exception as e:
        _run_log(f"restore PA failed: {type(e).__name__}: {e}")
        _notify(f"Вежа PA: не вдалося повернути PA в пресеті: {e}", warning=True)


def _notify(text, warning=False, path=None):
    """Notification in OrcaSlicer's notification area; with a path: a link that opens it in a new Orca window."""
    try:
        ui = orca.host.ui
        lv = ui.NotificationLevel.WarningNotificationLevel if warning else ui.NotificationLevel.RegularNotificationLevel
        text = text.replace("→", "->").replace("²", "2").replace("³", "3")  # the notification font lacks them
        if path:
            try:
                ui.push_notification(lv, text, hyper_text="Відкрити в Orca", on_click=lambda: open_in_orca(path))
                return
            except TypeError:
                pass
        ui.push_notification(lv, text)
    except Exception as e:
        _run_log(f"notification failed: {type(e).__name__}: {e}")


def _log_error(text):
    """Append a traceback to pa_tower_errors.log in the plugin's own storage folder (always writable)."""
    try:
        folder = orca.host.plugin.storage()
        folder = getattr(folder, "path", folder)
        path = os.path.join(str(folder), "pa_tower_errors.log")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(datetime.datetime.now().isoformat() + "\n" + text + "\n")
        return path
    except Exception as e:
        print("pa_tower: cannot write the error log:", e, file=sys.stderr)
        print(text, file=sys.stderr)
        return "python log (stderr)"


if orca is not None:
    def _show_error(e):
        import traceback
        tb = traceback.format_exc()
        where = _log_error(tb)
        try:
            orca.host.ui.message(f"{type(e).__name__}: {e}\n\n{tb[-1500:]}\n\nЖурнал: {where}",
                                 title=PLUGIN_NAME, buttons="ok", icon="error")
        except Exception:
            pass

    def _open_window(html, title, on_submit, on_close):
        """orca.host.ui.create_window of OrcaSlicer 2.5.2 (show_dialog does not exist there).
        Keyword names differ between builds, so fall back to fewer keywords on TypeError."""
        ui = orca.host.ui
        style = getattr(ui, "WINDOW_MODAL", None)
        tries = [
            dict(html=html, title=title, width=460, height=760, style=style, on_submit=on_submit, on_close=on_close),
            dict(html=html, title=title, width=460, height=760, on_submit=on_submit, on_close=on_close),
            dict(html=html, title=title, on_submit=on_submit),
            dict(html=html, on_submit=on_submit),
        ]
        last = None
        for kw in tries:
            kw = {k: v for k, v in kw.items() if v is not None}
            try:
                return ui.create_window(**kw)
            except TypeError as e:
                last = e
        raise last

    class PaTowerScript(orca.script.ScriptPluginCapabilityBase):
        def __init__(self):
            super().__init__()
            self._win = None
            self._raw = {}
            self._pa_before = None  # enable_pressure_advance before the first test of this session

        def get_name(self):
            return PLUGIN_NAME

        def execute(self):
            try:
                if self._win is not None:
                    try:
                        if self._win.is_open():
                            return orca.ExecutionResult.success("Діалог уже відкритий")
                    except Exception:
                        pass
                _run_log("execute")
                self._raw = read_host_config()
                cfg = Cfg(self._raw)
                self._win = _open_window(dialog_html(cfg), "Калібрування ВТ (PA) — циліндрична вежа",
                                         self._on_submit, self._on_close)
                return orca.ExecutionResult.success("Діалог відкрито")
            except Exception as e:
                _show_error(e)
                return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, f"{type(e).__name__}: {e}")

        def _send(self, path, start_print):
            """Upload to the printer after an explicit Yes; nothing is sent without it."""
            cfg = Cfg(self._raw)
            host = printer_host_label(cfg)
            what = "надіслати і ПОЧАТИ ДРУК" if start_print else "надіслати (без запуску друку)"
            try:
                ans = orca.host.ui.message(f"{what.capitalize()}?\n\nФайл: {os.path.basename(path)}\n"
                                           f"Принтер: {host}", title=PLUGIN_NAME, buttons="yes_no", icon="question")
            except Exception as e:
                _run_log(f"confirm failed: {type(e).__name__}: {e}")
                ans = "no"
            _run_log(f"send to {host} (print={start_print}): answer {ans!r}")
            if ans != "yes":
                _notify("Вежа PA: файл на принтер не надсилався.")
                return
            try:
                reply = moonraker_upload(cfg, path, start_print)
                _run_log(f"upload ok: {reply[:300]}")
                _notify(f"Вежа PA: файл надіслано на {host}" + (", друк запущено." if start_print else "."))
            except Exception as e:
                _run_log(f"upload failed: {type(e).__name__}: {e}")
                _notify(f"Вежа PA: не вдалося надіслати на {host}: {e}", warning=True)
                try:
                    orca.host.ui.message(f"Не вдалося надіслати файл на {host}:\n{type(e).__name__}: {e}",
                                         title=PLUGIN_NAME, buttons="ok", icon="error")
                except Exception:
                    pass

        def _on_close(self, *args):
            self._win = None

        def _on_submit(self, data=None, *args):
            win, self._win = self._win, None
            try:
                if win is not None:
                    win.close()
            except Exception:
                pass
            _run_log(f"submit: {data!r}"[:600])
            try:
                if not data:
                    return
                params = parse_params(data)
                # PA off in the filament preset for the time of the test (OrcaSlicer's calibrations also edit
                # the presets without saving them); the previous value is restored from the notification link
                pa_note = ""
                try:
                    before = disable_preset_pa()
                    if self._pa_before is None:
                        self._pa_before = before
                    self._raw = read_host_config()
                    _run_log(f"enable_pressure_advance {before} -> 0 (to restore: {self._pa_before})")
                    pa_note = "PA у пресеті філаменту вимкнено на час тесту (незбережена зміна)."
                except Exception as e:
                    _run_log(f"disable PA failed: {type(e).__name__}: {e}")
                    pa_note = f"Не вдалося вимкнути PA у пресеті філаменту: {e}"
                text, info = generate(params, self._raw)
                os.makedirs(OUT_DIR, exist_ok=True)
                path = os.path.join(OUT_DIR, output_name(params))
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
                _run_log(f"written {path} ({info['bands']} bands, D{info['diameter']:g}, H{info['tower_height']:.1f})")
                summary = (f"Вежа PA: {info['bands']} поясів × {info['band_height']:g} мм, "
                           f"зовнішня стінка {info['speed']:g} мм/с, {info['accel']:g} мм/с², "
                           f"витрата {info['flow']:.1f} мм³/с, "
                           f"Ø{info['diameter']:g} × {info['tower_height']:.1f} мм, ≈ {info['filament_g']:.0f} г")
                opened = None
                if params["open_after"]:
                    err = open_in_orca(path)
                    _run_log(f"open_in_orca: {err or 'started ' + str(orca_executable())}")
                    opened = err is None
                    if err:
                        summary += f". Не вдалося відкрити в Orca: {err}"
                _notify(summary + f". Файл: {os.path.basename(path)}",
                        warning=bool(info["warnings"]) or opened is False, path=path)
                if self._pa_before not in (None, "0"):
                    restore_value = self._pa_before

                    def _restore():
                        restore_preset_pa(restore_value)
                        self._pa_before = None
                    try:
                        orca.host.ui.push_notification(orca.host.ui.NotificationLevel.RegularNotificationLevel,
                                                       "Вежа PA: " + pa_note, hyper_text="Повернути PA",
                                                       on_click=_restore)
                    except TypeError:
                        _notify("Вежа PA: " + pa_note + " Поверни вручну: Філамент → Pressure advance.")
                elif pa_note:
                    _notify("Вежа PA: " + pa_note, warning=pa_note.startswith("Не"))
                for wtxt in info["warnings"]:
                    _notify("Вежа PA: " + wtxt, warning=True)
                msg = (f"G-код збережено:\n{path}\n\n{summary}\n"
                       + ("\nФайл передано в Orca (потрібно ввімкнути «лише один екземпляр» у Налаштуваннях).\n" if opened else
                          "\nВідкрий файл: Файл → Імпорт → Імпорт G-коду, або надішли на принтер.\n"))
                if pa_note:
                    msg += "\n" + pa_note + (" Повернути: посилання «Повернути PA» у сповіщенні.\n"
                                              if self._pa_before not in (None, "0") else "\n")
                msg += (f"\nДля adaptive PA (профіль філаменту, рядок PA,витрата,прискорення): "
                        f"{info['adaptive_line']}, де <PA> — значення найкращого пояса.\n")
                if info["warnings"]:
                    msg += "\nУвага:\n- " + "\n- ".join(info["warnings"])
                try:
                    r = orca.host.ui.message(msg, title=PLUGIN_NAME, buttons="ok",
                                             icon="warning" if info["warnings"] else "info")
                    _run_log(f"message -> {r!r}")
                except Exception as e:
                    _run_log(f"message failed: {type(e).__name__}: {e}")
                if params["send_to_printer"]:
                    self._send(path, params["start_print"])
            except ValueError as e:
                _run_log(f"ValueError: {e}")
                _notify("Вежа PA: " + str(e), warning=True)
                try:
                    orca.host.ui.message(str(e), title=PLUGIN_NAME, buttons="ok", icon="error")
                except Exception:
                    pass
            except Exception as e:
                _run_log(f"{type(e).__name__}: {e}")
                _show_error(e)

    @orca.plugin
    class PaTowerPlugin(orca.base):
        def register_capabilities(self):
            out = [OUT_DIR.replace("\\", "/") + "/*"]
            exe = orca_executable()
            tries = []
            if exe:
                tries.append(dict(fs_readwrite=out, process=[exe.replace("\\", "/")]))
            tries.append(dict(fs_readwrite=out))
            try:
                url = printer_base_url(Cfg(read_host_config()))
            except Exception:
                url = None
            if url:
                tries = [dict(kw, network_http=[url + "/*"]) for kw in tries] + tries
            for kw in tries:
                try:
                    orca.request_permissions(**kw)
                    break
                except TypeError:
                    continue  # this build does not know a keyword: OrcaSlicer asks on first use
            orca.register_capability(PaTowerScript)


# ------------------------------------------------------------------------------------------------
# offline test
# ------------------------------------------------------------------------------------------------
if __name__ == "__main__" and orca is None:
    args = sys.argv[1:]
    if args and args[0] == "--test":
        out = args[1] if len(args) > 1 else "pa_tower_test.gcode"
        params = dict(DEFAULT_PARAMS)
        for a in args[2:]:
            if "=" in a:
                k, v = a.split("=", 1)
                params[k] = type(DEFAULT_PARAMS[k])(float(v)) if not isinstance(DEFAULT_PARAMS[k], bool) else v == "1"
        cfg_raw = {}
        cfg_file = os.environ.get("PA_CFG_JSON")
        if cfg_file:
            import json
            with open(cfg_file, encoding="utf-8") as fh:
                cfg_raw = json.load(fh).get("config", {})
        text, info = generate(params, cfg_raw)
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        with open(os.path.splitext(out)[0] + ".svg", "w", encoding="utf-8") as fh:
            fh.write(svg_preview(text, info))
        for k in ("bands", "band_height", "diameter", "skirt_diameter", "layers_per_band", "tower_height", "layers", "filament_mm", "filament_g",
                  "center", "seam_step_deg", "text_height", "flavor", "warnings", "missing_keys"):
            print(f"{k}: {info[k]}")
        print("labels:", " ".join(info["labels"]))
        for band, ang, r in seam_check(text, info)[:4] + seam_check(text, info)[-2:]:
            print(f"  {band}  seam angle {ang:.2f}  r {r:.3f}")
