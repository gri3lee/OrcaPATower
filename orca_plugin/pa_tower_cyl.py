# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Cylindrical PA Tower"
# description = "Generates G-code of a cylindrical pressure advance tower: one band per PA value, seams on a spiral, values printed on the skirt opposite each seam."
# author = "YuriiGR"
# version = "0.10.5"
# ///
"""Cylindrical PA tower for OrcaSlicer 2.5 (Script plugin).

The tower is a thin cylinder (2 wall loops by default) standing on a round skirt (solid base disk).
Every PA value gets its own band of height band_height; the seam of each band is turned by 360/N degrees,
so the seams climb the tower on a spiral. The value of each band is printed radially on the skirt, right
under its seam, and the volumetric flow, acceleration and speed are printed on a tab in front of the skirt.
Tower height = N bands * band_height, N = (PA end - PA start) / PA step + 1.

The plugin reads the selected printer / filament / process presets (read only), shows a dialog with the
calibration parameters and writes a ready .gcode file (Documents/OrcaPA). The same file runs without
OrcaSlicer for testing:  python pa_tower_cyl.py --test out.gcode [key=value ...] [lang=en]
Dialog preview in a browser:  python pa_tower_cyl.py --dialog dialog.html [lang=de]
Languages: Ukrainian, English, German, Spanish, French, Italian, Portuguese, Polish, Japanese, Korean;
picked in the dialog, default = OrcaSlicer's language.
Install guide: https://www.orcaslicer.com/wiki/plugins/plugins_local
Licence: MIT with a use prohibition for states that commit aggression against Ukraine or assist the
aggressor; see LICENSE in https://github.com/gri3lee/OrcaPATower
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
PLUGIN_VERSION = "0.10.5"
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
    "diameter": 45.0,       # outer diameter of the tower, mm; 0 = auto from speed / acceleration
    "band_height": 3.0,    # height of one PA band (one seam), mm
    "wall_loops": 2,
    "skirt_diameter": 0.0,  # 0 = auto: tower + room for the PA labels
    "layer_height": 0.2,
    "base_layers": 1,      # solid skirt layers (one is enough; digits stand on it)
    "text_layers": 2,      # raised digits on top of the skirt
    "text_height": 4.0,    # digit height (tangential), mm
    "start_angle": -90.0,  # seam of the first band: -90 = front of the bed
    "purge_line": False,   # own purge line; off by default: Klipper START_PRINT macros purge themselves
                           # (LINE_PURGE) once the objects are defined before START_PRINT
    "open_after": True,    # open the G-code in OrcaSlicer's preview
    "send_to_printer": False,  # upload to the printer host of the printer preset (Moonraker), after a confirmation
    "start_print": False,      # ... and start printing it
    "series": False,           # a series of 4 towers printed one after another (by object): a 2 x 2 grid of
                               # flow x acceleration, the smallest table OrcaSlicer's adaptive PA works with
    "flow_min": 2.0,           # mm3/s, the slowest tower
    "flow_max": 0.0,           # mm3/s, the fastest tower; 0 = filament max volumetric speed
}

# process roles: key, line width, speed, acceleration (OrcaSlicer's process preset keys); the series takes its
# acceleration range from them
SERIES_ROLES = (
    ("outer", "outer_wall_line_width", "outer_wall_speed", "outer_wall_acceleration"),
    ("inner", "inner_wall_line_width", "inner_wall_speed", "inner_wall_acceleration"),
    ("top", "top_surface_line_width", "top_surface_speed", "top_surface_acceleration"),
    ("sparse", "sparse_infill_line_width", "sparse_infill_speed", "sparse_infill_acceleration"),
)
NICE_STEPS = (0.001, 0.002, 0.0025, 0.003, 0.004, 0.005, 0.006, 0.008, 0.01, 0.0125, 0.015, 0.02, 0.025,
              0.03, 0.04, 0.05, 0.06, 0.08, 0.1)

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
    "machine_min_extruding_rate", "machine_min_travel_rate", "printer_settings_id", "filament_settings_id", "nozzle_type",
    "filament_colour", "default_filament_colour",
    # tower series (roles, print by object)
    "extruder_clearance_radius", "extruder_clearance_height_to_rod", "sparse_infill_speed", "sparse_infill_acceleration", "sparse_infill_line_width", "outer_wall_speed", "outer_wall_acceleration",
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
    ",": [[(0.3, 0.4), (0.3, 0), (0.05, -0.5)]],
    "-": [[(0, 1), (1, 1)]],
    "V": [[(0, 2), (0.5, 0), (1, 2)]],
    "Q": [[(1, 0), (0, 0), (0, 2), (1, 2), (1, 0)], [(0.6, 0.5), (1.1, -0.2)]],
    "A": [[(0, 0), (0.5, 2), (1, 0)], [(0.25, 1), (0.75, 1)]],
    "P": [[(0, 0), (0, 2), (1, 2), (1, 1), (0, 1)]],
    "F": [[(1, 2), (0, 2), (0, 0)], [(0, 1), (0.7, 1)]],
    "S": [[(1, 1.7), (0.7, 2), (0, 2), (0, 1.1), (1, 0.9), (1, 0), (0.3, 0), (0, 0.3)]],  # not a 7-segment 5
    "_": [[(-0.3, -0.2), (1.3, -0.2)]],   # joins the neighbours: a line to write a value on
    " ": [],
}
GLYPH_ADV = {".": 0.45, ",": 0.75, " ": 1.0}  # advance in cell widths (others 1.0 + gap)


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
        self.emit(f"@@PROGRESS {len(self.layer_time)}")
        self.layer_time.append(self.time_s)   # replaced by M73 P.. R.. once the total time is known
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
# languages: Ukrainian, English, German, Spanish, French, Italian, Portuguese, Polish, Japanese, Korean
# ------------------------------------------------------------------------------------------------
LANGS = ("uk", "en", "de", "es", "fr", "it", "pt", "pl", "ja", "ko")
LANG_NAMES = {"uk": "Українська", "en": "English", "de": "Deutsch", "es": "Español", "fr": "Français",
              "it": "Italiano", "pt": "Português", "pl": "Polski", "ja": "日本語", "ko": "한국어"}
INSTALL_GUIDE_URL = "https://www.orcaslicer.com/wiki/plugins/plugins_local"

# key: (uk, en, de, es, fr, it, pt, pl, ja, ko); {name} fields are filled by T()
TR = {
    "prefix": (
        "Вежа PA",
        "PA tower",
        "PA-Turm",
        "Torre PA",
        "Tour PA",
        "Torre PA",
        "Torre PA",
        "Wieża PA",
        "PA タワー",
        "PA 타워",
    ),
    "title": (
        "Калібрування ВТ (PA) — циліндрична вежа",
        "Pressure advance calibration — cylindrical tower",
        "Pressure-Advance-Kalibrierung — zylindrischer Turm",
        "Calibración de Pressure Advance — torre cilíndrica",
        "Calibration du pressure advance — tour cylindrique",
        "Calibrazione del pressure advance — torre cilindrica",
        "Calibração do pressure advance — torre cilíndrica",
        "Kalibracja Pressure Advance — wieża cylindryczna",
        "プレッシャーアドバンス（PA）校正 — 円柱タワー",
        "프레셔 어드밴스(PA) 보정 — 원통형 타워",
    ),
    "u_mms": (
        "мм/с",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
        "mm/s",
    ),
    # --- errors and warnings of the generator
    "err_step": (
        "Крок PA має бути більшим за 0",
        "PA step must be greater than 0",
        "Die PA-Schrittweite muss größer als 0 sein",
        "El paso de PA debe ser mayor que 0",
        "Le pas de PA doit être supérieur à 0",
        "Il passo di PA deve essere maggiore di 0",
        "O passo de PA deve ser maior que 0",
        "Krok PA musi być większy od 0",
        "PA のステップは 0 より大きくする必要があります",
        "PA 간격은 0보다 커야 합니다",
    ),
    "err_range": (
        "Кінцеве PA менше за початкове",
        "PA end is less than PA start",
        "Der PA-Endwert ist kleiner als der Startwert",
        "El PA final es menor que el inicial",
        "La valeur finale de PA est inférieure à la valeur initiale",
        "Il PA finale è minore del PA iniziale",
        "O PA final é menor que o PA inicial",
        "Końcowe PA jest mniejsze od początkowego",
        "PA の終了値が開始値より小さいです",
        "PA 끝값이 시작값보다 작습니다",
    ),
    "err_speed": (
        "Швидкість і прискорення мають бути більшими за 0",
        "Speed and acceleration must be greater than 0",
        "Geschwindigkeit und Beschleunigung müssen größer als 0 sein",
        "La velocidad y la aceleración deben ser mayores que 0",
        "La vitesse et l'accélération doivent être supérieures à 0",
        "Velocità e accelerazione devono essere maggiori di 0",
        "A velocidade e a aceleração devem ser maiores que 0",
        "Prędkość i przyspieszenie muszą być większe od 0",
        "速度と加速度は 0 より大きくする必要があります",
        "속도와 가속도는 0보다 커야 합니다",
    ),
    "cap_vol": (
        "макс. об'ємна витрата філаменту {v} мм³/с",
        "filament max volumetric speed {v} mm³/s",
        "max. volumetrische Geschwindigkeit des Filaments {v} mm³/s",
        "caudal volumétrico máx. del filamento {v} mm³/s",
        "débit volumétrique max. du filament {v} mm³/s",
        "velocità volumetrica max del filamento {v} mm³/s",
        "vazão volumétrica máx. do filamento {v} mm³/s",
        "maks. przepływ objętościowy filamentu {v} mm³/s",
        "フィラメントの最大体積速度 {v} mm³/s",
        "필라멘트 최대 체적 속도 {v} mm³/s",
    ),
    "note_speed": (
        "Швидкість обмежено {a} → {b} мм/с ({why})",
        "Speed limited {a} → {b} mm/s ({why})",
        "Geschwindigkeit begrenzt {a} → {b} mm/s ({why})",
        "Velocidad limitada {a} → {b} mm/s ({why})",
        "Vitesse limitée {a} → {b} mm/s ({why})",
        "Velocità limitata {a} → {b} mm/s ({why})",
        "Velocidade limitada {a} → {b} mm/s ({why})",
        "Prędkość ograniczona {a} → {b} mm/s ({why})",
        "速度を制限しました {a} → {b} mm/s（{why}）",
        "속도 제한 {a} → {b} mm/s ({why})",
    ),
    "note_accel": (
        "Прискорення обмежено {a} → {b} мм/с² ({why})",
        "Acceleration limited {a} → {b} mm/s² ({why})",
        "Beschleunigung begrenzt {a} → {b} mm/s² ({why})",
        "Aceleración limitada {a} → {b} mm/s² ({why})",
        "Accélération limitée {a} → {b} mm/s² ({why})",
        "Accelerazione limitata {a} → {b} mm/s² ({why})",
        "Aceleração limitada {a} → {b} mm/s² ({why})",
        "Przyspieszenie ograniczone {a} → {b} mm/s² ({why})",
        "加速度を制限しました {a} → {b} mm/s²（{why}）",
        "가속도 제한 {a} → {b} mm/s² ({why})",
    ),
    "warn_diam": (
        "Діаметр {D} мм менший за розрахунковий {dm} мм для {v} мм/с і {a} мм/с² — голова не встигне розігнатися до заданої швидкості",
        "Diameter {D} mm is less than the calculated {dm} mm for {v} mm/s and {a} mm/s² — the head cannot reach the set speed",
        "Durchmesser {D} mm ist kleiner als der berechnete {dm} mm für {v} mm/s und {a} mm/s² — der Kopf erreicht die eingestellte Geschwindigkeit nicht",
        "El diámetro {D} mm es menor que el calculado {dm} mm para {v} mm/s y {a} mm/s²: el cabezal no alcanzará la velocidad fijada",
        "Le diamètre {D} mm est inférieur aux {dm} mm calculés pour {v} mm/s et {a} mm/s² — la tête n'atteint pas la vitesse réglée",
        "Il diametro {D} mm è inferiore ai {dm} mm calcolati per {v} mm/s e {a} mm/s² — la testina non raggiunge la velocità impostata",
        "O diâmetro {D} mm é menor que os {dm} mm calculados para {v} mm/s e {a} mm/s² — o cabeçote não atinge a velocidade definida",
        "Średnica {D} mm jest mniejsza od obliczonej {dm} mm dla {v} mm/s i {a} mm/s² — głowica nie zdąży rozpędzić się do zadanej prędkości",
        "直径 {D} mm は {v} mm/s・{a} mm/s² に必要な計算値 {dm} mm より小さく、ヘッドが設定速度まで加速できません",
        "직경 {D} mm가 {v} mm/s, {a} mm/s²에 필요한 계산값 {dm} mm보다 작아 헤드가 설정 속도까지 가속하지 못합니다",
    ),
    "warn_tall": (
        "Вежа висока й тонка (висота більша за {r} діаметри) — можуть бути коливання",
        "The tower is tall and thin (height over {r} diameters) — it may wobble",
        "Der Turm ist hoch und dünn (Höhe über {r} Durchmesser) — er kann schwingen",
        "La torre es alta y delgada (altura mayor que {r} diámetros): puede oscilar",
        "La tour est haute et fine (hauteur supérieure à {r} diamètres) — elle peut osciller",
        "La torre è alta e sottile (altezza oltre {r} diametri) — può oscillare",
        "A torre é alta e fina (altura acima de {r} diâmetros) — ela pode balançar",
        "Wieża jest wysoka i cienka (wysokość ponad {r} średnice) — może się chwiać",
        "タワーが高く細すぎます（高さが直径の {r} 倍超）— 揺れる可能性があります",
        "타워가 높고 가늡니다(높이가 직경의 {r}배 초과) — 흔들릴 수 있습니다",
    ),
    "err_walls": (
        "Діаметр вежі замалий для такої кількості стінок",
        "Tower diameter is too small for this number of walls",
        "Der Turmdurchmesser ist zu klein für diese Anzahl Wände",
        "El diámetro de la torre es demasiado pequeño para este número de paredes",
        "Le diamètre de la tour est trop petit pour ce nombre de parois",
        "Il diametro della torre è troppo piccolo per questo numero di pareti",
        "O diâmetro da torre é pequeno demais para esse número de paredes",
        "Średnica wieży jest za mała dla tej liczby ścianek",
        "この壁の数に対してタワーの直径が小さすぎます",
        "이 벽 수에 비해 타워 직경이 너무 작습니다",
    ),
    "warn_height": (
        "Висота вежі {h} мм більша за висоту друку принтера {m} мм — зменш висоту пояса або діапазон PA",
        "Tower height {h} mm exceeds the printer's printable height {m} mm — reduce the band height or the PA range",
        "Turmhöhe {h} mm übersteigt die Druckhöhe des Druckers {m} mm — Bandhöhe oder PA-Bereich verringern",
        "La altura de la torre {h} mm supera la altura de impresión {m} mm: reduce la altura de banda o el rango de PA",
        "La hauteur de la tour {h} mm dépasse la hauteur d'impression de l'imprimante {m} mm — réduisez la hauteur des bandes ou la plage de PA",
        "L'altezza della torre {h} mm supera l'altezza di stampa della stampante {m} mm — riduci l'altezza delle fasce o l'intervallo di PA",
        "A altura da torre {h} mm excede a altura de impressão da impressora {m} mm — reduza a altura das faixas ou o intervalo de PA",
        "Wysokość wieży {h} mm przekracza wysokość druku drukarki {m} mm — zmniejsz wysokość pasa lub zakres PA",
        "タワーの高さ {h} mm がプリンターの造形高さ {m} mm を超えています — バンドの高さか PA の範囲を小さくしてください",
        "타워 높이 {h} mm가 프린터 출력 높이 {m} mm를 넘습니다 — 밴드 높이나 PA 범위를 줄이세요",
    ),
    "err_skirt": (
        "Діаметр юбки має бути щонайменше на 6 мм більшим за діаметр вежі",
        "The base disk diameter must be at least 6 mm larger than the tower diameter",
        "Der Sockeldurchmesser muss mindestens 6 mm größer als der Turmdurchmesser sein",
        "El diámetro del disco base debe ser al menos 6 mm mayor que el de la torre",
        "Le diamètre du disque de base doit dépasser d'au moins 6 mm celui de la tour",
        "Il diametro del disco di base deve superare di almeno 6 mm quello della torre",
        "O diâmetro do disco de base deve ser pelo menos 6 mm maior que o da torre",
        "Średnica podstawy musi być co najmniej o 6 mm większa od średnicy wieży",
        "ベースディスクの直径はタワーの直径より 6 mm 以上大きくする必要があります",
        "베이스 디스크 직경은 타워 직경보다 6 mm 이상 커야 합니다",
    ),
    "warn_labels": (
        "Підписи PA довші за ширину юбки — збільш діаметр юбки",
        "PA labels do not fit on the base disk — increase its diameter",
        "PA-Beschriftungen passen nicht auf den Sockel — Durchmesser erhöhen",
        "Las etiquetas de PA no caben en el disco base: aumenta su diámetro",
        "Les valeurs de PA ne tiennent pas sur le disque de base — augmentez son diamètre",
        "I valori di PA non entrano nel disco di base — aumentane il diametro",
        "Os valores de PA não cabem no disco de base — aumente o diâmetro dele",
        "Napisy PA nie mieszczą się na podstawie — zwiększ jej średnicę",
        "PA ラベルがベースディスクに収まりません — 直径を大きくしてください",
        "PA 라벨이 베이스 디스크에 들어가지 않습니다 — 직경을 늘리세요",
    ),
    "err_bed": (
        "Юбка не вміщається на столі",
        "The base disk does not fit on the bed",
        "Der Sockel passt nicht aufs Druckbett",
        "El disco base no cabe en la cama",
        "Le disque de base ne tient pas sur le plateau",
        "Il disco di base non entra nel piano",
        "O disco de base não cabe na mesa",
        "Podstawa nie mieści się na stole",
        "ベースディスクがベッドに収まりません",
        "베이스 디스크가 베드에 들어가지 않습니다",
    ),
    # --- printer host, Orca glue
    "host_none": (
        "не налаштовано в пресеті принтера",
        "not set in the printer preset",
        "im Druckerprofil nicht eingestellt",
        "no configurado en el perfil de impresora",
        "non défini dans le profil d'imprimante",
        "non impostato nel profilo della stampante",
        "não definido no perfil da impressora",
        "nie ustawiono w profilu drukarki",
        "プリンタープリセットで未設定",
        "프린터 프리셋에 설정되지 않음",
    ),
    "err_host": (
        "у пресеті принтера не задано адресу хоста (Moonraker)",
        "the printer preset has no host address (Moonraker)",
        "im Druckerprofil ist keine Host-Adresse (Moonraker) angegeben",
        "el perfil de impresora no tiene dirección de host (Moonraker)",
        "le profil d'imprimante n'a pas d'adresse d'hôte (Moonraker)",
        "il profilo della stampante non ha un indirizzo host (Moonraker)",
        "o perfil da impressora não tem endereço de host (Moonraker)",
        "w profilu drukarki nie podano adresu hosta (Moonraker)",
        "プリンタープリセットにホストアドレス（Moonraker）が設定されていません",
        "프린터 프리셋에 호스트 주소(Moonraker)가 없습니다",
    ),
    "exe_missing": (
        "не знайдено orca-slicer.exe",
        "orca-slicer.exe not found",
        "orca-slicer.exe nicht gefunden",
        "no se encontró orca-slicer.exe",
        "orca-slicer.exe introuvable",
        "orca-slicer.exe non trovato",
        "orca-slicer.exe não encontrado",
        "nie znaleziono orca-slicer.exe",
        "orca-slicer.exe が見つかりません",
        "orca-slicer.exe를 찾을 수 없습니다",
    ),
    "on": (
        "увімкнено",
        "on",
        "ein",
        "activado",
        "activé",
        "attivo",
        "ligado",
        "włączone",
        "オン",
        "켜짐",
    ),
    "off": (
        "вимкнено",
        "off",
        "aus",
        "desactivado",
        "désactivé",
        "disattivo",
        "desligado",
        "wyłączone",
        "オフ",
        "꺼짐",
    ),
    "pa_restored": (
        "PA у пресеті філаменту повернуто ({state}).",
        "PA in the filament preset restored ({state}).",
        "PA im Filamentprofil wiederhergestellt ({state}).",
        "PA del perfil de filamento restaurado ({state}).",
        "PA du profil de filament rétabli ({state}).",
        "PA del profilo filamento ripristinato ({state}).",
        "PA do perfil de filamento restaurado ({state}).",
        "PA w profilu filamentu przywrócono ({state}).",
        "フィラメントプリセットの PA を元に戻しました（{state}）。",
        "필라멘트 프리셋의 PA를 복원했습니다({state}).",
    ),
    "pa_restore_fail": (
        "не вдалося повернути PA в пресеті: {e}",
        "could not restore PA in the preset: {e}",
        "PA im Profil konnte nicht wiederhergestellt werden: {e}",
        "no se pudo restaurar el PA del perfil: {e}",
        "impossible de rétablir le PA dans le profil : {e}",
        "impossibile ripristinare il PA nel profilo: {e}",
        "não foi possível restaurar o PA no perfil: {e}",
        "nie udało się przywrócić PA w profilu: {e}",
        "プリセットの PA を元に戻せませんでした: {e}",
        "프리셋의 PA를 복원하지 못했습니다: {e}",
    ),
    "open_in_orca": (
        "Відкрити в Orca",
        "Open in Orca",
        "In Orca öffnen",
        "Abrir en Orca",
        "Ouvrir dans Orca",
        "Apri in Orca",
        "Abrir no Orca",
        "Otwórz w Orca",
        "Orca で開く",
        "Orca에서 열기",
    ),
    "log": (
        "Журнал",
        "Log",
        "Protokoll",
        "Registro",
        "Journal",
        "Registro",
        "Registro",
        "Dziennik",
        "ログ",
        "로그",
    ),
    "dlg_already": (
        "Діалог уже відкритий",
        "The dialog is already open",
        "Der Dialog ist bereits geöffnet",
        "El diálogo ya está abierto",
        "La fenêtre est déjà ouverte",
        "La finestra è già aperta",
        "A janela já está aberta",
        "Okno dialogowe jest już otwarte",
        "ダイアログはすでに開いています",
        "대화 상자가 이미 열려 있습니다",
    ),
    "dlg_opened": (
        "Діалог відкрито",
        "Dialog opened",
        "Dialog geöffnet",
        "Diálogo abierto",
        "Fenêtre ouverte",
        "Finestra aperta",
        "Janela aberta",
        "Otwarto okno dialogowe",
        "ダイアログを開きました",
        "대화 상자를 열었습니다",
    ),
    "send_print": (
        "надіслати і ПОЧАТИ ДРУК",
        "send and START PRINTING",
        "senden und DRUCK STARTEN",
        "enviar e INICIAR LA IMPRESIÓN",
        "envoyer et LANCER L'IMPRESSION",
        "invia e AVVIA LA STAMPA",
        "enviar e INICIAR A IMPRESSÃO",
        "wysłać i ROZPOCZĄĆ DRUK",
        "送信して印刷を開始",
        "전송하고 출력 시작",
    ),
    "send_only": (
        "надіслати (без запуску друку)",
        "send (without starting the print)",
        "senden (ohne Druckstart)",
        "enviar (sin iniciar la impresión)",
        "envoyer (sans lancer l'impression)",
        "invia (senza avviare la stampa)",
        "enviar (sem iniciar a impressão)",
        "wysłać (bez uruchamiania druku)",
        "送信（印刷は開始しない）",
        "전송(출력은 시작하지 않음)",
    ),
    "file": (
        "Файл",
        "File",
        "Datei",
        "Archivo",
        "Fichier",
        "File",
        "Arquivo",
        "Plik",
        "ファイル",
        "파일",
    ),
    "printer": (
        "Принтер",
        "Printer",
        "Drucker",
        "Impresora",
        "Imprimante",
        "Stampante",
        "Impressora",
        "Drukarka",
        "プリンター",
        "프린터",
    ),
    "not_sent": (
        "файл на принтер не надсилався.",
        "the file was not sent to the printer.",
        "die Datei wurde nicht an den Drucker gesendet.",
        "el archivo no se envió a la impresora.",
        "le fichier n'a pas été envoyé à l'imprimante.",
        "il file non è stato inviato alla stampante.",
        "o arquivo não foi enviado à impressora.",
        "plik nie został wysłany do drukarki.",
        "ファイルはプリンターに送信されませんでした。",
        "파일을 프린터로 보내지 않았습니다.",
    ),
    "sent": (
        "файл надіслано на {host}.",
        "file sent to {host}.",
        "Datei an {host} gesendet.",
        "archivo enviado a {host}.",
        "fichier envoyé à {host}.",
        "file inviato a {host}.",
        "arquivo enviado para {host}.",
        "plik wysłano do {host}.",
        "ファイルを {host} に送信しました。",
        "파일을 {host}(으)로 보냈습니다.",
    ),
    "sent_print": (
        "файл надіслано на {host}, друк запущено.",
        "file sent to {host}, printing started.",
        "Datei an {host} gesendet, Druck gestartet.",
        "archivo enviado a {host}, impresión iniciada.",
        "fichier envoyé à {host}, impression lancée.",
        "file inviato a {host}, stampa avviata.",
        "arquivo enviado para {host}, impressão iniciada.",
        "plik wysłano do {host}, druk uruchomiony.",
        "ファイルを {host} に送信し、印刷を開始しました。",
        "파일을 {host}(으)로 보내고 출력을 시작했습니다.",
    ),
    "send_fail": (
        "не вдалося надіслати на {host}: {e}",
        "could not send to {host}: {e}",
        "Senden an {host} fehlgeschlagen: {e}",
        "no se pudo enviar a {host}: {e}",
        "échec de l'envoi à {host} : {e}",
        "invio a {host} non riuscito: {e}",
        "falha ao enviar para {host}: {e}",
        "nie udało się wysłać do {host}: {e}",
        "{host} に送信できませんでした: {e}",
        "{host}(으)로 보내지 못했습니다: {e}",
    ),
    "send_fail_box": (
        "Не вдалося надіслати файл на {host}:\n{e}",
        "Could not send the file to {host}:\n{e}",
        "Die Datei konnte nicht an {host} gesendet werden:\n{e}",
        "No se pudo enviar el archivo a {host}:\n{e}",
        "Impossible d'envoyer le fichier à {host} :\n{e}",
        "Impossibile inviare il file a {host}:\n{e}",
        "Não foi possível enviar o arquivo para {host}:\n{e}",
        "Nie udało się wysłać pliku do {host}:\n{e}",
        "ファイルを {host} に送信できませんでした:\n{e}",
        "파일을 {host}(으)로 보내지 못했습니다:\n{e}",
    ),
    "pa_off": (
        "PA у пресеті філаменту вимкнено на час тесту (незбережена зміна).",
        "PA is switched off in the filament preset for the test (unsaved change).",
        "PA ist im Filamentprofil für den Test ausgeschaltet (nicht gespeicherte Änderung).",
        "El PA está desactivado en el perfil de filamento durante la prueba (cambio sin guardar).",
        "Le PA est désactivé dans le profil de filament pour le test (modification non enregistrée).",
        "Il PA è disattivato nel profilo filamento per il test (modifica non salvata).",
        "O PA foi desligado no perfil de filamento para o teste (alteração não salva).",
        "PA w profilu filamentu wyłączono na czas testu (niezapisana zmiana).",
        "テスト中はフィラメントプリセットの PA をオフにしました（未保存の変更）。",
        "테스트 동안 필라멘트 프리셋의 PA를 껐습니다(저장되지 않은 변경).",
    ),
    "pa_off_fail": (
        "Не вдалося вимкнути PA у пресеті філаменту: {e}",
        "Could not switch off PA in the filament preset: {e}",
        "PA konnte im Filamentprofil nicht ausgeschaltet werden: {e}",
        "No se pudo desactivar el PA en el perfil de filamento: {e}",
        "Impossible de désactiver le PA dans le profil de filament : {e}",
        "Impossibile disattivare il PA nel profilo filamento: {e}",
        "Não foi possível desligar o PA no perfil de filamento: {e}",
        "Nie udało się wyłączyć PA w profilu filamentu: {e}",
        "フィラメントプリセットの PA をオフにできませんでした: {e}",
        "필라멘트 프리셋의 PA를 끄지 못했습니다: {e}",
    ),
    "summary": (
        "{bands} поясів × {bh} мм, зовнішня стінка {v} мм/с, {a} мм/с², витрата {q} мм³/с, Ø{d} × {h} мм, ≈ {g} г",
        "{bands} bands × {bh} mm, outer wall {v} mm/s, {a} mm/s², flow {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} Bänder × {bh} mm, Außenwand {v} mm/s, {a} mm/s², Durchfluss {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} bandas × {bh} mm, pared exterior {v} mm/s, {a} mm/s², caudal {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} bandes × {bh} mm, paroi extérieure {v} mm/s, {a} mm/s², débit {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} fasce × {bh} mm, parete esterna {v} mm/s, {a} mm/s², flusso {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} faixas × {bh} mm, parede externa {v} mm/s, {a} mm/s², vazão {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} pasów × {bh} mm, ścianka zewnętrzna {v} mm/s, {a} mm/s², przepływ {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
        "{bands} バンド × {bh} mm、外壁 {v} mm/s、{a} mm/s²、流量 {q} mm³/s、Ø{d} × {h} mm、≈ {g} g",
        "{bands}개 밴드 × {bh} mm, 외벽 {v} mm/s, {a} mm/s², 유량 {q} mm³/s, Ø{d} × {h} mm, ≈ {g} g",
    ),
    "open_fail": (
        "Не вдалося відкрити в Orca: {e}",
        "Could not open in Orca: {e}",
        "Öffnen in Orca fehlgeschlagen: {e}",
        "No se pudo abrir en Orca: {e}",
        "Impossible d'ouvrir dans Orca : {e}",
        "Impossibile aprire in Orca: {e}",
        "Não foi possível abrir no Orca: {e}",
        "Nie udało się otworzyć w Orca: {e}",
        "Orca で開けませんでした: {e}",
        "Orca에서 열지 못했습니다: {e}",
    ),
    "restore_pa": (
        "Повернути PA",
        "Restore PA",
        "PA wiederherstellen",
        "Restaurar PA",
        "Rétablir le PA",
        "Ripristina il PA",
        "Restaurar o PA",
        "Przywróć PA",
        "PA を元に戻す",
        "PA 복원",
    ),
    "restore_manual": (
        "Поверни вручну: Філамент → Pressure advance.",
        "Restore it manually: Filament → Pressure advance.",
        "Manuell wiederherstellen: Filament → Pressure advance.",
        "Restáuralo a mano: Filamento → Pressure advance.",
        "Rétablissez-le à la main : Filament → Pressure advance.",
        "Ripristinalo a mano: Filamento → Pressure advance.",
        "Restaure manualmente: Filamento → Pressure advance.",
        "Przywróć ręcznie: Filament → Pressure advance.",
        "手動で戻してください: フィラメント → Pressure advance。",
        "수동으로 복원하세요: 필라멘트 → Pressure advance.",
    ),
    "saved": (
        "G-код збережено:\n{path}",
        "G-code saved:\n{path}",
        "G-Code gespeichert:\n{path}",
        "G-code guardado:\n{path}",
        "G-code enregistré :\n{path}",
        "G-code salvato:\n{path}",
        "G-code salvo:\n{path}",
        "Zapisano G-code:\n{path}",
        "G-code を保存しました:\n{path}",
        "G-code를 저장했습니다:\n{path}",
    ),
    "passed": (
        "Файл відкрито в перегляді Orca.",
        "The file was opened in Orca's preview.",
        "Die Datei wurde in der Orca-Vorschau geöffnet.",
        "El archivo se abrió en la vista previa de Orca.",
        "Le fichier a été ouvert dans l'aperçu d'Orca.",
        "Il file è stato aperto nell'anteprima di Orca.",
        "O arquivo foi aberto na pré-visualização do Orca.",
        "Plik otwarto w podglądzie Orca.",
        "ファイルを Orca のプレビューで開きました。",
        "파일을 Orca 미리보기에서 열었습니다.",
    ),
    "open_manual": (
        "Відкрий файл: Файл → Імпорт → Імпорт G-коду, або надішли на принтер.",
        "Open the file: File → Import → Import G-code, or send it to the printer.",
        "Datei öffnen: Datei → Importieren → G-Code importieren, oder an den Drucker senden.",
        "Abre el archivo: Archivo → Importar → Importar G-code, o envíalo a la impresora.",
        "Ouvrez le fichier : Fichier → Importer → Importer un G-code, ou envoyez-le à l'imprimante.",
        "Apri il file: File → Importa → Importa G-code, oppure invialo alla stampante.",
        "Abra o arquivo: Arquivo → Importar → Importar G-code, ou envie-o para a impressora.",
        "Otwórz plik: Plik → Importuj → Importuj G-code albo wyślij go do drukarki.",
        "ファイルを開く: ファイル → インポート → G-code をインポート、またはプリンターに送信してください。",
        "파일 열기: 파일 → 가져오기 → G-code 가져오기, 또는 프린터로 보내세요.",
    ),
    "restore_hint": (
        "Повернути: посилання «Повернути PA» у сповіщенні.",
        "To restore it: the “Restore PA” link in the notification.",
        "Wiederherstellen: Link „PA wiederherstellen“ in der Benachrichtigung.",
        "Para restaurarlo: enlace «Restaurar PA» en la notificación.",
        "Pour le rétablir : le lien « Rétablir le PA » dans la notification.",
        "Per ripristinarlo: il link «Ripristina il PA» nella notifica.",
        "Para restaurar: o link “Restaurar o PA” na notificação.",
        "Aby przywrócić: link „Przywróć PA” w powiadomieniu.",
        "元に戻すには、通知の「PA を元に戻す」リンクを使います。",
        "복원하려면 알림의 'PA 복원' 링크를 누르세요.",
    ),
    "adaptive": (
        "Для adaptive PA (профіль філаменту, рядок PA,витрата,прискорення): {line}, де <PA> — значення найкращого пояса.",
        "For adaptive PA (filament profile, line PA,flow,acceleration): {line}, where <PA> is the value of the best band.",
        "Für Adaptive PA (Filamentprofil, Zeile PA,Durchfluss,Beschleunigung): {line}, wobei <PA> der Wert des besten Bandes ist.",
        "Para PA adaptativo (perfil de filamento, línea PA,caudal,aceleración): {line}, donde <PA> es el valor de la mejor banda.",
        "Pour le PA adaptatif (profil de filament, ligne PA,débit,accélération) : {line}, où <PA> est la valeur de la meilleure bande.",
        "Per il PA adattivo (profilo filamento, riga PA,flusso,accelerazione): {line}, dove <PA> è il valore della fascia migliore.",
        "Para o PA adaptativo (perfil de filamento, linha PA,vazão,aceleração): {line}, onde <PA> é o valor da melhor faixa.",
        "Dla adaptacyjnego PA (profil filamentu, wiersz PA,przepływ,przyspieszenie): {line}, gdzie <PA> to wartość najlepszego pasa.",
        "アダプティブ PA（フィラメントプロファイル、行 PA,流量,加速度）: {line}、<PA> は最良のバンドの値です。",
        "적응형 PA(필라멘트 프로필, 형식 PA,유량,가속도): {line}, 여기서 <PA>는 가장 좋은 밴드의 값입니다.",
    ),
    "attention": (
        "Увага",
        "Warning",
        "Achtung",
        "Atención",
        "Attention",
        "Attenzione",
        "Atenção",
        "Uwaga",
        "注意",
        "주의",
    ),
    "howto": (
        "Як оцінити результат: перевірте вежу на дотик. Проведіть нігтем уздовж стінки впоперек поясів, біля шва. Якщо ніготь чіпляється за горбки чи напливи, значення PA цього пояса не підходить. Ідучи від нижчих значень до вищих, перший пояс, на якому ніготь перестає чіплятися, і є робочим значенням PA.",
        "How to read the result: check the tower by touch. Run a fingernail along the wall across the bands, next to the seam. Where the nail catches on bumps or blobs, that band's PA value is wrong. Going from the lowest value up, the first band where the nail no longer catches is your working PA value.",
        "Auswertung: Prüfen Sie den Turm mit dem Tastsinn. Fahren Sie mit dem Fingernagel neben der Naht quer über die Bänder. Bleibt der Nagel an Erhebungen oder Wülsten hängen, passt der PA-Wert dieses Bandes nicht. Vom niedrigsten Wert aufwärts ist das erste Band, an dem der Nagel nicht mehr hängen bleibt, Ihr PA-Arbeitswert.",
        "Cómo evaluar el resultado: revisa la torre al tacto. Pasa la uña por la pared cruzando las bandas, junto a la costura. Si la uña se engancha en bultos o goterones, el valor de PA de esa banda no es adecuado. Subiendo desde el valor más bajo, la primera banda en la que la uña ya no se engancha es tu valor de PA de trabajo.",
        "Lecture du résultat : vérifiez la tour au toucher. Passez l'ongle le long de la paroi, en travers des bandes, à côté de la couture. Là où l'ongle accroche sur des bosses ou des bourrelets, la valeur de PA de cette bande ne convient pas. En partant de la valeur la plus basse, la première bande où l'ongle n'accroche plus donne votre valeur de PA.",
        "Come leggere il risultato: controlla la torre al tatto. Passa l'unghia lungo la parete, attraverso le fasce, accanto alla cucitura. Dove l'unghia si impiglia su rilievi o accumuli, il valore di PA di quella fascia è sbagliato. Salendo dal valore più basso, la prima fascia in cui l'unghia non si impiglia più è il tuo valore di PA.",
        "Como ler o resultado: verifique a torre pelo tato. Passe a unha ao longo da parede, atravessando as faixas, ao lado da costura. Onde a unha prende em saliências ou acúmulos, o valor de PA daquela faixa está errado. Subindo a partir do menor valor, a primeira faixa em que a unha não prende mais é o seu valor de PA.",
        "Jak ocenić wynik: sprawdź wieżę dotykiem. Przeciągnij paznokciem po ściance w poprzek pasów, obok szwu. Jeśli paznokieć zaczepia o wybrzuszenia lub nadlewki, wartość PA tego pasa jest nieodpowiednia. Idąc od najniższej wartości w górę, pierwszy pas, na którym paznokieć przestaje zaczepiać, to robocza wartość PA.",
        "結果の見方：タワーを指で触って確認します。継ぎ目の近くで、爪を壁に沿ってバンドを横切るように滑らせてください。爪が凸凹やダマに引っかかるバンドは PA 値が合っていません。低い値から順に見て、爪が引っかからなくなった最初のバンドが使える PA 値です。",
        "결과 확인 방법: 타워를 손으로 만져 확인합니다. 솔기 옆에서 손톱으로 벽을 따라 밴드를 가로질러 긁어 보세요. 손톱이 돌기나 뭉침에 걸리는 밴드는 PA 값이 맞지 않습니다. 낮은 값부터 올라가며, 손톱이 더 이상 걸리지 않는 첫 번째 밴드가 사용할 PA 값입니다.",
    ),
    # --- dialog (also used by the dialog's JavaScript)
    "d_lang": (
        "Мова",
        "Language",
        "Sprache",
        "Idioma",
        "Langue",
        "Lingua",
        "Idioma",
        "Język",
        "言語",
        "언어",
    ),
    "d_extruder": (
        "Тип екструдера",
        "Extruder type",
        "Extrudertyp",
        "Tipo de extrusor",
        "Type d'extrudeur",
        "Tipo di estrusore",
        "Tipo de extrusora",
        "Typ ekstrudera",
        "エクストルーダーの種類",
        "압출기 종류",
    ),
    "d_direct": (
        "Директ",
        "Direct drive",
        "Direktantrieb",
        "Directo",
        "Direct drive",
        "Direct drive",
        "Direct drive",
        "Direct",
        "ダイレクト",
        "다이렉트",
    ),
    "d_bowden": (
        "Боуден",
        "Bowden",
        "Bowden",
        "Bowden",
        "Bowden",
        "Bowden",
        "Bowden",
        "Bowden",
        "ボーデン",
        "보우덴",
    ),
    "d_settings": (
        "Налаштування",
        "Settings",
        "Einstellungen",
        "Ajustes",
        "Réglages",
        "Impostazioni",
        "Configurações",
        "Ustawienia",
        "設定",
        "설정",
    ),
    "d_pa_start": (
        "Початкове ВТ (PA):",
        "PA start:",
        "PA-Startwert:",
        "PA inicial:",
        "PA initial :",
        "PA iniziale:",
        "PA inicial:",
        "PA początkowe:",
        "PA 開始値：",
        "PA 시작값:",
    ),
    "d_pa_end": (
        "Кінцеве ВТ (PA):",
        "PA end:",
        "PA-Endwert:",
        "PA final:",
        "PA final :",
        "PA finale:",
        "PA final:",
        "PA końcowe:",
        "PA 終了値：",
        "PA 끝값:",
    ),
    "d_pa_step": (
        "Крок ВТ (PA):",
        "PA step:",
        "PA-Schrittweite:",
        "Paso de PA:",
        "Pas de PA :",
        "Passo di PA:",
        "Passo de PA:",
        "Krok PA:",
        "PA ステップ：",
        "PA 간격:",
    ),
    "d_print_values": (
        "Друк значень:",
        "Print values:",
        "Werte drucken:",
        "Imprimir valores:",
        "Imprimer les valeurs :",
        "Stampa i valori:",
        "Imprimir os valores:",
        "Drukuj wartości:",
        "数値を印刷：",
        "값 출력:",
    ),
    "d_accel": (
        "Прискорення:",
        "Acceleration:",
        "Beschleunigung:",
        "Aceleración:",
        "Accélération :",
        "Accelerazione:",
        "Aceleração:",
        "Przyspieszenie:",
        "加速度：",
        "가속도:",
    ),
    "d_speed": (
        "Швидкості:",
        "Speed:",
        "Geschwindigkeit:",
        "Velocidad:",
        "Vitesse :",
        "Velocità:",
        "Velocidade:",
        "Prędkość:",
        "速度：",
        "속도:",
    ),
    "d_tower": (
        "Вежа",
        "Tower",
        "Turm",
        "Torre",
        "Tour",
        "Torre",
        "Torre",
        "Wieża",
        "タワー",
        "타워",
    ),
    "d_diameter": (
        "Діаметр вежі, мм (0 = авто):",
        "Tower diameter, mm (0 = auto):",
        "Turmdurchmesser, mm (0 = auto):",
        "Diámetro de la torre, mm (0 = auto):",
        "Diamètre de la tour, mm (0 = auto) :",
        "Diametro della torre, mm (0 = auto):",
        "Diâmetro da torre, mm (0 = auto):",
        "Średnica wieży, mm (0 = auto):",
        "タワー直径、mm（0 = 自動）：",
        "타워 직경, mm (0 = 자동):",
    ),
    "d_band_height": (
        "Висота пояса (шва), мм:",
        "Band (seam) height, mm:",
        "Bandhöhe (Naht), mm:",
        "Altura de banda (costura), mm:",
        "Hauteur de bande (couture), mm :",
        "Altezza fascia (cucitura), mm:",
        "Altura da faixa (costura), mm:",
        "Wysokość pasa (szwu), mm:",
        "バンド（継ぎ目）の高さ、mm：",
        "밴드(솔기) 높이, mm:",
    ),
    "d_walls": (
        "Стінок, шт:",
        "Walls:",
        "Wände:",
        "Paredes:",
        "Parois :",
        "Pareti:",
        "Paredes:",
        "Ścianki:",
        "壁の数：",
        "벽 수:",
    ),
    "d_layer": (
        "Висота шару, мм:",
        "Layer height, mm:",
        "Schichthöhe, mm:",
        "Altura de capa, mm:",
        "Hauteur de couche, mm :",
        "Altezza strato, mm:",
        "Altura de camada, mm:",
        "Wysokość warstwy, mm:",
        "積層ピッチ、mm：",
        "레이어 높이, mm:",
    ),
    "d_skirt_d": (
        "Діаметр юбки, мм (0 = авто):",
        "Base disk diameter, mm (0 = auto):",
        "Sockeldurchmesser, mm (0 = auto):",
        "Diámetro del disco base, mm (0 = auto):",
        "Diamètre du disque de base, mm (0 = auto) :",
        "Diametro del disco di base, mm (0 = auto):",
        "Diâmetro do disco de base, mm (0 = auto):",
        "Średnica podstawy, mm (0 = auto):",
        "ベースディスク直径、mm（0 = 自動）：",
        "베이스 디스크 직경, mm (0 = 자동):",
    ),
    "d_series": (
        "Серія веж (сітка 2 × 2 для adaptive PA)",
        "Tower series (2 × 2 grid for adaptive PA)",
        "Turmserie (2 × 2-Raster für Adaptive PA)",
        "Serie de torres (cuadrícula 2 × 2 para PA adaptativo)",
        "Série de tours (grille 2 × 2 pour le PA adaptatif)",
        "Serie di torri (griglia 2 × 2 per il PA adattivo)",
        "Série de torres (grade 2 × 2 para o PA adaptativo)",
        "Seria wież (siatka 2 × 2 dla adaptive PA)",
        "タワーシリーズ（アダプティブ PA 用 2 × 2 グリッド）",
        "타워 시리즈 (적응형 PA용 2 × 2 격자)",
    ),
    "d_fmin": (
        "Мін. витрата, мм³/с:",
        "Min flow, mm³/s:",
        "Min. Durchfluss, mm³/s:",
        "Flujo mín., mm³/s:",
        "Débit min, mm³/s :",
        "Flusso min, mm³/s:",
        "Vazão mín., mm³/s:",
        "Min. przepływ, mm³/s:",
        "最小流量、mm³/s：",
        "최소 유량, mm³/s:",
    ),
    "d_fmax": (
        "Макс. витрата, мм³/с (0 = макс. філаменту):",
        "Max flow, mm³/s (0 = filament max):",
        "Max. Durchfluss, mm³/s (0 = Filament-Max.):",
        "Flujo máx., mm³/s (0 = máx. del filamento):",
        "Débit max, mm³/s (0 = max du filament) :",
        "Flusso max, mm³/s (0 = max del filamento):",
        "Vazão máx., mm³/s (0 = máx. do filamento):",
        "Maks. przepływ, mm³/s (0 = maks. filamentu):",
        "最大流量、mm³/s（0 = フィラメント最大値）：",
        "최대 유량, mm³/s (0 = 필라멘트 최대):",
    ),
    "d_tower_i": (
        "Вежа {i}",
        "Tower {i}",
        "Turm {i}",
        "Torre {i}",
        "Tour {i}",
        "Torre {i}",
        "Torre {i}",
        "Wieża {i}",
        "タワー {i}",
        "타워 {i}",
    ),
    "d_err_flow": (
        "Мінімальна витрата має бути меншою за максимальну ({q} мм³/с)",
        "Min flow must be less than max flow ({q} mm³/s)",
        "Der min. Durchfluss muss kleiner als der max. sein ({q} mm³/s)",
        "El flujo mínimo debe ser menor que el máximo ({q} mm³/s)",
        "Le débit min doit être inférieur au débit max ({q} mm³/s)",
        "Il flusso minimo deve essere minore del massimo ({q} mm³/s)",
        "A vazão mínima deve ser menor que a máxima ({q} mm³/s)",
        "Min. przepływ musi być mniejszy niż maks. ({q} mm³/s)",
        "最小流量は最大流量（{q} mm³/s）より小さくしてください",
        "최소 유량은 최대 유량({q} mm³/s)보다 작아야 합니다",
    ),
    "d_role_outer": (
        "Зовнішня стінка",
        "Outer wall",
        "Außenwand",
        "Perímetro exterior",
        "Paroi extérieure",
        "Parete esterna",
        "Parede externa",
        "Ściana zewnętrzna",
        "外壁",
        "외벽",
    ),
    "d_role_inner": (
        "Внутрішня стінка",
        "Inner wall",
        "Innenwand",
        "Perímetro interior",
        "Paroi intérieure",
        "Parete interna",
        "Parede interna",
        "Ściana wewnętrzna",
        "内壁",
        "내벽",
    ),
    "d_role_top": (
        "Верхня поверхня",
        "Top surface",
        "Obere Oberfläche",
        "Superficie superior",
        "Surface supérieure",
        "Superficie superiore",
        "Superfície superior",
        "Górna powierzchnia",
        "上面",
        "상단 표면",
    ),
    "d_role_sparse": (
        "Часткове заповнення",
        "Sparse infill",
        "Füllung",
        "Relleno poco denso",
        "Remplissage",
        "Riempimento sparso",
        "Preenchimento esparso",
        "Wypełnienie",
        "スパースインフィル",
        "드문 채우기",
    ),
    "d_h_fmin": (
        "<b>Витрата найповільнішої вежі.</b><br>Рекомендовано: <b>{rec} мм³/с</b> — близько 30% від найповільнішої ролі профілю, {role} (S{v} → {q} мм³/с): нависання, дрібні периметри й сповільнення для охолодження друкуються повільніше за профіль.",
        "<b>Flow of the slowest tower.</b><br>Recommended: <b>{rec} mm³/s</b>, about 30% of the slowest role of your preset, {role} (S{v} → {q} mm³/s): overhangs, small perimeters and cooling slowdowns print slower than the preset.",
        "<b>Durchfluss des langsamsten Turms.</b><br>Empfohlen: <b>{rec} mm³/s</b>, etwa 30 % der langsamsten Rolle Ihres Profils, {role} (S{v} → {q} mm³/s): Überhänge, kleine Umfänge und Verlangsamung für die Kühlung werden langsamer gedruckt als im Profil.",
        "<b>Flujo de la torre más lenta.</b><br>Recomendado: <b>{rec} mm³/s</b>, alrededor del 30 % del rol más lento de su perfil, {role} (S{v} → {q} mm³/s): voladizos, perímetros pequeños y ralentizaciones por refrigeración se imprimen más despacio que el perfil.",
        "<b>Débit de la tour la plus lente.</b><br>Recommandé : <b>{rec} mm³/s</b>, environ 30 % du rôle le plus lent de votre profil, {role} (S{v} → {q} mm³/s) : surplombs, petits périmètres et ralentissements pour le refroidissement s'impriment plus lentement que le profil.",
        "<b>Flusso della torre più lenta.</b><br>Consigliato: <b>{rec} mm³/s</b>, circa il 30% del ruolo più lento del tuo profilo, {role} (S{v} → {q} mm³/s): sporgenze, perimetri piccoli e rallentamenti per il raffreddamento si stampano più lentamente del profilo.",
        "<b>Vazão da torre mais lenta.</b><br>Recomendado: <b>{rec} mm³/s</b>, cerca de 30% da função mais lenta do seu perfil, {role} (S{v} → {q} mm³/s): balanços, perímetros pequenos e desacelerações para resfriamento são impressos mais devagar que o perfil.",
        "<b>Przepływ najwolniejszej wieży.</b><br>Zalecane: <b>{rec} mm³/s</b>, około 30% najwolniejszej roli profilu, {role} (S{v} → {q} mm³/s): nawisy, małe obrysy i spowolnienia dla chłodzenia drukują się wolniej niż w profilu.",
        "<b>最も遅いタワーの流量。</b><br>推奨：<b>{rec} mm³/s</b>。プロファイルで最も遅い役割 {role}（S{v} → {q} mm³/s）の約30%：オーバーハング、小さな外周、冷却のための減速はプロファイルより遅く印刷されます。",
        "<b>가장 느린 타워의 유량.</b><br>권장: <b>{rec} mm³/s</b> — 프로파일에서 가장 느린 역할 {role}(S{v} → {q} mm³/s)의 약 30%: 오버행, 작은 둘레, 냉각을 위한 감속은 프로파일보다 느리게 인쇄됩니다.",
    ),
    "d_h_fmax": (
        "<b>Витрата найшвидшої вежі.</b><br>Рекомендовано: <b>{rec}</b>.<br>Найшвидша роль профілю: {role} (S{v} → {q} мм³/с); межа — {cap} мм³/с ({why}).",
        "<b>Flow of the fastest tower.</b><br>Recommended: <b>{rec}</b>.<br>The fastest role of your preset: {role} (S{v} → {q} mm³/s); the limit is {cap} mm³/s ({why}).",
        "<b>Durchfluss des schnellsten Turms.</b><br>Empfohlen: <b>{rec}</b>.<br>Die schnellste Rolle Ihres Profils: {role} (S{v} → {q} mm³/s); die Grenze ist {cap} mm³/s ({why}).",
        "<b>Flujo de la torre más rápida.</b><br>Recomendado: <b>{rec}</b>.<br>El rol más rápido de su perfil: {role} (S{v} → {q} mm³/s); el límite es {cap} mm³/s ({why}).",
        "<b>Débit de la tour la plus rapide.</b><br>Recommandé : <b>{rec}</b>.<br>Le rôle le plus rapide de votre profil : {role} (S{v} → {q} mm³/s) ; la limite est {cap} mm³/s ({why}).",
        "<b>Flusso della torre più veloce.</b><br>Consigliato: <b>{rec}</b>.<br>Il ruolo più veloce del tuo profilo: {role} (S{v} → {q} mm³/s); il limite è {cap} mm³/s ({why}).",
        "<b>Vazão da torre mais rápida.</b><br>Recomendado: <b>{rec}</b>.<br>A função mais rápida do seu perfil: {role} (S{v} → {q} mm³/s); o limite é {cap} mm³/s ({why}).",
        "<b>Przepływ najszybszej wieży.</b><br>Zalecane: <b>{rec}</b>.<br>Najszybsza rola profilu: {role} (S{v} → {q} mm³/s); limit to {cap} mm³/s ({why}).",
        "<b>最も速いタワーの流量。</b><br>推奨：<b>{rec}</b>。<br>プロファイルで最も速い役割：{role}（S{v} → {q} mm³/s）。上限は {cap} mm³/s（{why}）。",
        "<b>가장 빠른 타워의 유량.</b><br>권장: <b>{rec}</b>.<br>프로파일에서 가장 빠른 역할: {role}(S{v} → {q} mm³/s); 한계는 {cap} mm³/s ({why}).",
    ),
    "d_h_rec0": (
        "0 (= {cap} мм³/с, межа)",
        "0 (= {cap} mm³/s, the limit)",
        "0 (= {cap} mm³/s, die Grenze)",
        "0 (= {cap} mm³/s, el límite)",
        "0 (= {cap} mm³/s, la limite)",
        "0 (= {cap} mm³/s, il limite)",
        "0 (= {cap} mm³/s, o limite)",
        "0 (= {cap} mm³/s, limit)",
        "0（= {cap} mm³/s、上限）",
        "0 (= {cap} mm³/s, 한계)",
    ),
    "d_h_recq": (
        "{q} мм³/с — швидше ваш профіль не друкує",
        "{q} mm³/s: your preset does not print faster",
        "{q} mm³/s: schneller druckt Ihr Profil nicht",
        "{q} mm³/s: su perfil no imprime más rápido",
        "{q} mm³/s : votre profil n'imprime pas plus vite",
        "{q} mm³/s: il tuo profilo non stampa più veloce",
        "{q} mm³/s: seu perfil não imprime mais rápido",
        "{q} mm³/s: profil nie drukuje szybciej",
        "{q} mm³/s：プロファイルはこれより速く印刷しません",
        "{q} mm³/s: 프로파일은 이보다 빠르게 인쇄하지 않습니다",
    ),
    "d_h_wfil": (
        "макс. об'ємна витрата філаменту",
        "filament max volumetric speed",
        "max. volumetrische Geschwindigkeit des Filaments",
        "velocidad volumétrica máx. del filamento",
        "débit volumétrique max. du filament",
        "velocità volumetrica max del filamento",
        "vazão volumétrica máx. do filamento",
        "maks. prędkość objętościowa filamentu",
        "フィラメントの最大体積速度",
        "필라멘트 최대 체적 속도",
    ),
    "d_h_wspd": (
        "макс. швидкість принтера {v} мм/с",
        "printer max speed {v} mm/s",
        "max. Druckergeschwindigkeit {v} mm/s",
        "velocidad máx. de la impresora {v} mm/s",
        "vitesse max. de l'imprimante {v} mm/s",
        "velocità max della stampante {v} mm/s",
        "velocidade máx. da impressora {v} mm/s",
        "maks. prędkość drukarki {v} mm/s",
        "プリンターの最大速度 {v} mm/s",
        "프린터 최대 속도 {v} mm/s",
    ),
    "d_h_fil": (
        "Філамент: <b>{type}</b> ({name}), макс. витрата {f} мм³/с. Значення — з вибраних пресетів: виберіть в Orca пресет іншого філаменту, і вони перерахуються.",
        "Filament: <b>{type}</b> ({name}), max flow {f} mm³/s. The values come from the selected presets: select another filament preset in Orca and they are recalculated.",
        "Filament: <b>{type}</b> ({name}), max. Durchfluss {f} mm³/s. Die Werte stammen aus den gewählten Profilen: wählen Sie in Orca ein anderes Filamentprofil, und sie werden neu berechnet.",
        "Filamento: <b>{type}</b> ({name}), flujo máx. {f} mm³/s. Los valores vienen de los perfiles seleccionados: seleccione otro perfil de filamento en Orca y se recalculan.",
        "Filament : <b>{type}</b> ({name}), débit max {f} mm³/s. Les valeurs viennent des profils sélectionnés : choisissez un autre profil de filament dans Orca et elles sont recalculées.",
        "Filamento: <b>{type}</b> ({name}), flusso max {f} mm³/s. I valori vengono dai profili selezionati: scegli un altro profilo filamento in Orca e vengono ricalcolati.",
        "Filamento: <b>{type}</b> ({name}), vazão máx. {f} mm³/s. Os valores vêm dos perfis selecionados: selecione outro perfil de filamento no Orca e eles são recalculados.",
        "Filament: <b>{type}</b> ({name}), maks. przepływ {f} mm³/s. Wartości pochodzą z wybranych profili: wybierz w Orca profil innego filamentu, a zostaną przeliczone.",
        "フィラメント：<b>{type}</b>（{name}）、最大流量 {f} mm³/s。値は選択中のプリセットから取得されます。Orca で別のフィラメントプリセットを選ぶと再計算されます。",
        "필라멘트: <b>{type}</b> ({name}), 최대 유량 {f} mm³/s. 값은 선택한 프리셋에서 가져옵니다. Orca에서 다른 필라멘트 프리셋을 선택하면 다시 계산됩니다.",
    ),
    "d_h_flex": (
        "Гнучкий філамент: витрати малі, мінімальна — до 1 мм³/с; PA зазвичай значно більше, ніж у PLA, розширте діапазон PA.",
        "Flexible filament: the flows are low, the min down to 1 mm³/s; PA is usually much higher than for PLA, widen the PA range.",
        "Flexibles Filament: niedrige Durchflüsse, das Minimum bis 1 mm³/s; PA ist meist deutlich höher als bei PLA, PA-Bereich erweitern.",
        "Filamento flexible: flujos bajos, el mínimo hasta 1 mm³/s; el PA suele ser mucho mayor que con PLA, amplíe el rango de PA.",
        "Filament flexible : débits faibles, le minimum jusqu'à 1 mm³/s ; le PA est en général bien plus élevé qu'avec le PLA, élargissez la plage de PA.",
        "Filamento flessibile: flussi bassi, il minimo fino a 1 mm³/s; il PA di solito è molto più alto che con il PLA, allarga l'intervallo di PA.",
        "Filamento flexível: vazões baixas, a mínima até 1 mm³/s; o PA costuma ser bem maior que no PLA, amplie o intervalo de PA.",
        "Filament elastyczny: przepływy są małe, minimum do 1 mm³/s; PA zwykle jest znacznie wyższe niż dla PLA, poszerz zakres PA.",
        "フレキシブルフィラメント：流量は小さく、最小は 1 mm³/s まで。PA は通常 PLA よりかなり大きいので、PA の範囲を広げてください。",
        "유연 필라멘트: 유량이 작아 최소 1 mm³/s까지; PA는 보통 PLA보다 훨씬 크므로 PA 범위를 넓히세요.",
    ),
    "d_h_fiber": (
        "Наповнений волокном: абразивний, потрібне загартоване сопло. PA і допустима витрата відрізняються від базового пластику, калібруйте його окремо.",
        "Fibre-filled: abrasive, a hardened nozzle is needed. PA and the possible flow differ from the base plastic, calibrate it separately.",
        "Faserverstärkt: abrasiv, eine gehärtete Düse ist nötig. PA und möglicher Durchfluss weichen vom Grundkunststoff ab, separat kalibrieren.",
        "Con fibra: abrasivo, se necesita una boquilla endurecida. El PA y el flujo posible difieren del plástico base, calíbrelo por separado.",
        "Chargé de fibres : abrasif, une buse trempée est nécessaire. Le PA et le débit possible diffèrent du plastique de base, calibrez-le séparément.",
        "Caricato con fibre: abrasivo, serve un ugello temprato. PA e flusso possibile differiscono dalla plastica di base, calibralo a parte.",
        "Com fibra: abrasivo, é preciso um bico endurecido. O PA e a vazão possível diferem do plástico base, calibre-o separadamente.",
        "Z włóknem: ścierny, potrzebna jest hartowana dysza. PA i możliwy przepływ różnią się od bazowego tworzywa, kalibruj go osobno.",
        "繊維入り：研磨性があり、硬化ノズルが必要です。PA と可能な流量はベース樹脂と異なるため、別途キャリブレーションしてください。",
        "섬유 강화: 마모성이 있어 경화 노즐이 필요합니다. PA와 가능한 유량이 기본 플라스틱과 다르므로 따로 보정하세요.",
    ),
    "d_h_noz": (
        "<span class=\"warn\">У пресеті принтера сопло: {n}.</span>",
        "<span class=\"warn\">The printer preset nozzle: {n}.</span>",
        "<span class=\"warn\">Düse im Druckerprofil: {n}.</span>",
        "<span class=\"warn\">Boquilla en el perfil de impresora: {n}.</span>",
        "<span class=\"warn\">Buse du profil d'imprimante : {n}.</span>",
        "<span class=\"warn\">Ugello nel profilo stampante: {n}.</span>",
        "<span class=\"warn\">Bico no perfil da impressora: {n}.</span>",
        "<span class=\"warn\">Dysza w profilu drukarki: {n}.</span>",
        "<span class=\"warn\">プリンタープリセットのノズル：{n}。</span>",
        "<span class=\"warn\">프린터 프리셋의 노즐: {n}.</span>",
    ),
    "d_h_ser": (
        "<b>Якщо вежі показали однаковий PA.</b><br>Коли витрати і прискорення веж близькі, найкращий пояс на всіх вежах може збігтися. Це нормальний результат: для цього філаменту adaptive PA не потрібен, достатньо одного значення PA.<br>Щоб різницю було видно, витрати мають відрізнятися приблизно в 4–5 разів, прискорення — утричі, а PA на вежах — щонайменше на 2 пояси; менша різниця — це похибка зчитування.<br>Зараз у серії: витрата ×{fr}, прискорення ×{ar}.",
        "<b>If the towers read the same PA.</b><br>When the flows and accelerations of the towers are close, the best band can be the same on all towers. That is a normal result: this filament does not need adaptive PA, one PA value is enough.<br>For a visible difference the flows should differ about 4–5 times, the accelerations about 3 times, and the PA of the towers by at least 2 bands; a smaller difference is reading error.<br>This series: flow ×{fr}, acceleration ×{ar}.",
        "<b>Wenn die Türme denselben PA zeigen.</b><br>Liegen Durchflüsse und Beschleunigungen der Türme nah beieinander, kann das beste Band auf allen Türmen dasselbe sein. Das ist ein normales Ergebnis: dieses Filament braucht kein Adaptive PA, ein PA-Wert genügt.<br>Für einen sichtbaren Unterschied sollten sich die Durchflüsse etwa um das 4–5-Fache, die Beschleunigungen etwa um das 3-Fache und der PA der Türme um mindestens 2 Bänder unterscheiden; ein kleinerer Unterschied ist Ablesefehler.<br>Diese Serie: Durchfluss ×{fr}, Beschleunigung ×{ar}.",
        "<b>Si las torres dan el mismo PA.</b><br>Cuando los flujos y las aceleraciones de las torres son parecidos, la mejor banda puede coincidir en todas. Es un resultado normal: este filamento no necesita PA adaptativo, basta un valor de PA.<br>Para ver una diferencia, los flujos deben diferir unas 4–5 veces, las aceleraciones unas 3 veces y el PA de las torres al menos 2 bandas; una diferencia menor es error de lectura.<br>Esta serie: flujo ×{fr}, aceleración ×{ar}.",
        "<b>Si les tours donnent le même PA.</b><br>Quand les débits et les accélérations des tours sont proches, la meilleure bande peut être la même sur toutes. C'est un résultat normal : ce filament n'a pas besoin du PA adaptatif, une seule valeur de PA suffit.<br>Pour voir une différence, les débits doivent différer d'environ 4 à 5 fois, les accélérations d'environ 3 fois, et le PA des tours d'au moins 2 bandes ; une différence plus faible relève de l'erreur de lecture.<br>Cette série : débit ×{fr}, accélération ×{ar}.",
        "<b>Se le torri danno lo stesso PA.</b><br>Quando flussi e accelerazioni delle torri sono vicini, la fascia migliore può coincidere su tutte. È un risultato normale: questo filamento non ha bisogno del PA adattivo, basta un solo valore di PA.<br>Per vedere una differenza i flussi devono differire di circa 4–5 volte, le accelerazioni di circa 3 volte e il PA delle torri di almeno 2 fasce; una differenza minore è errore di lettura.<br>Questa serie: flusso ×{fr}, accelerazione ×{ar}.",
        "<b>Se as torres derem o mesmo PA.</b><br>Quando as vazões e acelerações das torres são próximas, a melhor faixa pode coincidir em todas. É um resultado normal: este filamento não precisa de PA adaptativo, um valor de PA basta.<br>Para ver diferença, as vazões devem diferir cerca de 4–5 vezes, as acelerações cerca de 3 vezes e o PA das torres pelo menos 2 faixas; uma diferença menor é erro de leitura.<br>Esta série: vazão ×{fr}, aceleração ×{ar}.",
        "<b>Jeśli wieże pokazują to samo PA.</b><br>Gdy przepływy i przyspieszenia wież są zbliżone, najlepszy pas może być ten sam na wszystkich. To normalny wynik: ten filament nie potrzebuje adaptive PA, wystarczy jedna wartość PA.<br>Aby różnica była widoczna, przepływy powinny różnić się około 4–5 razy, przyspieszenia około 3 razy, a PA wież o co najmniej 2 pasy; mniejsza różnica to błąd odczytu.<br>Ta seria: przepływ ×{fr}, przyspieszenie ×{ar}.",
        "<b>タワーの PA が同じになった場合。</b><br>タワー間の流量と加速度が近いと、最良のバンドがすべてのタワーで同じになることがあります。これは正常な結果で、このフィラメントにアダプティブ PA は不要、PA は1つの値で十分です。<br>差が見えるには、流量が約4〜5倍、加速度が約3倍異なり、タワー間の PA が2バンド以上違う必要があります。それより小さい差は読み取り誤差です。<br>このシリーズ：流量 ×{fr}、加速度 ×{ar}。",
        "<b>타워들의 PA가 같게 나온 경우.</b><br>타워 간 유량과 가속도가 비슷하면 가장 좋은 밴드가 모든 타워에서 같을 수 있습니다. 정상적인 결과입니다: 이 필라멘트에는 적응형 PA가 필요 없고 PA 값 하나면 충분합니다.<br>차이가 보이려면 유량은 약 4~5배, 가속도는 약 3배 달라야 하고, 타워 간 PA는 2밴드 이상 차이 나야 합니다. 그보다 작은 차이는 판독 오차입니다.<br>이 시리즈: 유량 ×{fr}, 가속도 ×{ar}.",
    ),
    "d_h_pa_start": (
        "<b>Найменше PA вежі</b> — нижній пояс. Беріть трохи нижче за очікуване значення, щоб найкращий пояс не був крайнім.",
        "<b>The lowest PA of the tower</b>, the bottom band. Take it a little below the expected value, so that the best band is not the first one.",
        "<b>Der niedrigste PA des Turms</b>, das unterste Band. Etwas unter dem erwarteten Wert wählen, damit das beste Band nicht das erste ist.",
        "<b>El PA más bajo de la torre</b>, la banda inferior. Tómelo algo por debajo del valor esperado, para que la mejor banda no sea la primera.",
        "<b>Le PA le plus bas de la tour</b>, la bande du bas. Prenez-le un peu en dessous de la valeur attendue, pour que la meilleure bande ne soit pas la première.",
        "<b>Il PA più basso della torre</b>, la fascia in basso. Prendilo un po' sotto il valore atteso, così la fascia migliore non è la prima.",
        "<b>O menor PA da torre</b>, a faixa de baixo. Use um pouco abaixo do valor esperado, para que a melhor faixa não seja a primeira.",
        "<b>Najniższe PA wieży</b>, dolny pas. Weź nieco poniżej oczekiwanej wartości, aby najlepszy pas nie był pierwszym.",
        "<b>タワーの最小 PA</b>（一番下のバンド）。最良のバンドが最初のバンドにならないよう、予想値より少し低くします。",
        "<b>타워의 최소 PA</b>(맨 아래 밴드). 가장 좋은 밴드가 첫 밴드가 되지 않도록 예상값보다 조금 낮게 잡으세요.",
    ),
    "d_h_pa_end": (
        "<b>Найбільше PA вежі</b> — верхній пояс. Беріть із запасом вище за очікуване значення, щоб найкращий пояс не був останнім.",
        "<b>The highest PA of the tower</b>, the top band. Take it with a margin above the expected value, so that the best band is not the last one.",
        "<b>Der höchste PA des Turms</b>, das oberste Band. Mit Reserve über dem erwarteten Wert wählen, damit das beste Band nicht das letzte ist.",
        "<b>El PA más alto de la torre</b>, la banda superior. Tómelo con margen por encima del valor esperado, para que la mejor banda no sea la última.",
        "<b>Le PA le plus haut de la tour</b>, la bande du haut. Prenez-le avec une marge au-dessus de la valeur attendue, pour que la meilleure bande ne soit pas la dernière.",
        "<b>Il PA più alto della torre</b>, la fascia in alto. Prendilo con un margine sopra il valore atteso, così la fascia migliore non è l'ultima.",
        "<b>O maior PA da torre</b>, a faixa de cima. Use com folga acima do valor esperado, para que a melhor faixa não seja a última.",
        "<b>Najwyższe PA wieży</b>, górny pas. Weź z zapasem powyżej oczekiwanej wartości, aby najlepszy pas nie był ostatnim.",
        "<b>タワーの最大 PA</b>（一番上のバンド）。最良のバンドが最後のバンドにならないよう、予想値より余裕をもって高くします。",
        "<b>타워의 최대 PA</b>(맨 위 밴드). 가장 좋은 밴드가 마지막 밴드가 되지 않도록 예상값보다 여유 있게 높게 잡으세요.",
    ),
    "d_h_mat": (
        "Матеріал",
        "Material",
        "Material",
        "Material",
        "Matériau",
        "Materiale",
        "Material",
        "Materiał",
        "材料",
        "재료",
    ),
    "d_h_pa_note": (
        "Рекомендовані діапазони «початкове – кінцеве», орієнтовно, сопло 0,4 мм. Наповнені волокном (CF, GF) — як базовий пластик. Якщо найкращий пояс вийшов крайнім, зсуньте діапазон і надрукуйте ще раз.",
        "Recommended ranges \"start – end\", approximate, 0.4 mm nozzle. Fibre-filled (CF, GF): as the base plastic. If the best band is the first or the last one, shift the range and print again.",
        "Empfohlene Bereiche „Start – Ende“, Richtwerte, Düse 0,4 mm. Faserverstärkt (CF, GF): wie der Grundkunststoff. Ist das beste Band das erste oder letzte, den Bereich verschieben und erneut drucken.",
        "Rangos recomendados «inicio – fin», orientativos, boquilla de 0,4 mm. Con fibra (CF, GF): como el plástico base. Si la mejor banda es la primera o la última, desplace el rango e imprima de nuevo.",
        "Plages recommandées « début – fin », indicatives, buse de 0,4 mm. Chargés de fibres (CF, GF) : comme le plastique de base. Si la meilleure bande est la première ou la dernière, décalez la plage et réimprimez.",
        "Intervalli consigliati «inizio – fine», indicativi, ugello 0,4 mm. Caricati con fibre (CF, GF): come la plastica di base. Se la fascia migliore è la prima o l'ultima, sposta l'intervallo e ristampa.",
        "Intervalos recomendados “início – fim”, aproximados, bico de 0,4 mm. Com fibra (CF, GF): como o plástico base. Se a melhor faixa for a primeira ou a última, desloque o intervalo e imprima de novo.",
        "Zalecane zakresy „początek – koniec”, orientacyjne, dysza 0,4 mm. Z włóknem (CF, GF): jak tworzywo bazowe. Jeśli najlepszy pas jest pierwszy lub ostatni, przesuń zakres i wydrukuj ponownie.",
        "推奨範囲「開始 – 終了」（目安、ノズル 0.4 mm）。繊維入り（CF、GF）はベース樹脂と同じ。最良のバンドが最初か最後になった場合は、範囲をずらして再印刷してください。",
        "권장 범위 “시작 – 끝”(대략, 노즐 0.4 mm). 섬유 강화(CF, GF)는 기본 플라스틱과 같습니다. 가장 좋은 밴드가 첫 번째나 마지막이면 범위를 옮겨 다시 인쇄하세요.",
    ),
    "d_h_acc": (
        "<b>Прискорення стінки вежі.</b> Дивіться у профілі друку (процесу), вкладка «Швидкість», розділ «Прискорення». Зазвичай беруть прискорення зовнішньої стінки. Зараз у вибраному профілі:",
        "<b>Acceleration of the tower wall.</b> See the process preset, the Speed tab, section Acceleration. Usually the outer wall acceleration is taken. The selected preset now has:",
        "<b>Beschleunigung der Turmwand.</b> Siehe Prozessprofil, Reiter „Geschwindigkeit“, Abschnitt „Beschleunigung“. Meist nimmt man die Beschleunigung der Außenwand. Im gewählten Profil gilt jetzt:",
        "<b>Aceleración de la pared de la torre.</b> Véala en el perfil de proceso, pestaña «Velocidad», sección «Aceleración». Normalmente se toma la del perímetro exterior. El perfil seleccionado tiene ahora:",
        "<b>Accélération de la paroi de la tour.</b> Voyez le profil de traitement, onglet « Vitesse », section « Accélération ». On prend en général celle de la paroi extérieure. Le profil sélectionné a actuellement :",
        "<b>Accelerazione della parete della torre.</b> Guarda nel profilo di processo, scheda «Velocità», sezione «Accelerazione». Di solito si prende quella della parete esterna. Il profilo selezionato ora ha:",
        "<b>Aceleração da parede da torre.</b> Veja no perfil de processo, aba “Velocidade”, seção “Aceleração”. Normalmente usa-se a da parede externa. O perfil selecionado tem agora:",
        "<b>Przyspieszenie ściany wieży.</b> Zobacz w profilu procesu, zakładka „Prędkość”, sekcja „Przyspieszenie”. Zwykle bierze się przyspieszenie ściany zewnętrznej. Wybrany profil ma teraz:",
        "<b>タワーの壁の加速度。</b>プロセスプリセットの「速度」タブ、「加速度」セクションを参照してください。通常は外壁の加速度を使います。選択中のプリセットの値：",
        "<b>타워 벽의 가속도.</b> 프로세스 프리셋의 “속도” 탭, “가속도” 섹션을 보세요. 보통 외벽 가속도를 사용합니다. 선택한 프리셋의 현재 값:",
    ),
    "d_h_spd": (
        "<b>Швидкість стінки вежі.</b> Дивіться у профілі друку (процесу), вкладка «Швидкість». Зазвичай беруть швидкість зовнішньої стінки. Зараз у вибраному профілі:",
        "<b>Speed of the tower wall.</b> See the process preset, the Speed tab. Usually the outer wall speed is taken. The selected preset now has:",
        "<b>Geschwindigkeit der Turmwand.</b> Siehe Prozessprofil, Reiter „Geschwindigkeit“. Meist nimmt man die Geschwindigkeit der Außenwand. Im gewählten Profil gilt jetzt:",
        "<b>Velocidad de la pared de la torre.</b> Véala en el perfil de proceso, pestaña «Velocidad». Normalmente se toma la del perímetro exterior. El perfil seleccionado tiene ahora:",
        "<b>Vitesse de la paroi de la tour.</b> Voyez le profil de traitement, onglet « Vitesse ». On prend en général celle de la paroi extérieure. Le profil sélectionné a actuellement :",
        "<b>Velocità della parete della torre.</b> Guarda nel profilo di processo, scheda «Velocità». Di solito si prende quella della parete esterna. Il profilo selezionato ora ha:",
        "<b>Velocidade da parede da torre.</b> Veja no perfil de processo, aba “Velocidade”. Normalmente usa-se a da parede externa. O perfil selecionado tem agora:",
        "<b>Prędkość ściany wieży.</b> Zobacz w profilu procesu, zakładka „Prędkość”. Zwykle bierze się prędkość ściany zewnętrznej. Wybrany profil ma teraz:",
        "<b>タワーの壁の速度。</b>プロセスプリセットの「速度」タブを参照してください。通常は外壁の速度を使います。選択中のプリセットの値：",
        "<b>타워 벽의 속도.</b> 프로세스 프리셋의 “속도” 탭을 보세요. 보통 외벽 속도를 사용합니다. 선택한 프리셋의 현재 값:",
    ),
    "d_h_sa_ser": (
        "У серії веж це поле не використовується: швидкості рахуються з витрати, прискорення беруться з профілю.",
        "In a tower series this field is not used: the speeds come from the flows, the accelerations from the preset.",
        "In der Turmserie wird dieses Feld nicht verwendet: Geschwindigkeiten ergeben sich aus den Durchflüssen, Beschleunigungen aus dem Profil.",
        "En la serie de torres este campo no se usa: las velocidades salen de los flujos y las aceleraciones del perfil.",
        "Dans la série de tours ce champ n'est pas utilisé : les vitesses viennent des débits, les accélérations du profil.",
        "Nella serie di torri questo campo non si usa: le velocità derivano dai flussi, le accelerazioni dal profilo.",
        "Na série de torres este campo não é usado: as velocidades vêm das vazões e as acelerações do perfil.",
        "W serii wież to pole nie jest używane: prędkości wynikają z przepływów, przyspieszenia z profilu.",
        "タワーシリーズではこの欄は使われません。速度は流量から、加速度はプリセットから決まります。",
        "타워 시리즈에서는 이 칸을 쓰지 않습니다. 속도는 유량에서, 가속도는 프리셋에서 정해집니다.",
    ),
    "d_seq": (
        "4 вежі: мінімальна і максимальна витрата × найменше і найбільше прискорення профілю процесу. Orca потрібно щонайменше 2 витрати на кожне прискорення; проміжні значення він інтерполює. Спершу друкуються основи всіх веж пошарово, потім вежі по об'єктах. Діаметр — спільний мінімум (0 = авто).",
        "4 towers: the min and the max flow × the lowest and the highest acceleration of the process preset. OrcaSlicer needs at least 2 flows per acceleration; it interpolates in between. The bases of all towers are printed first, layer by layer, then the towers by object. The diameter is a common minimum (0 = auto).",
        "4 Türme: minimaler und maximaler Durchfluss × niedrigste und höchste Beschleunigung des Prozessprofils. OrcaSlicer braucht mindestens 2 Durchflüsse je Beschleunigung; dazwischen interpoliert er. Zuerst werden die Sockel aller Türme schichtweise gedruckt, dann die Türme nach Objekt. Der Durchmesser ist ein gemeinsames Minimum (0 = auto).",
        "4 torres: flujo mínimo y máximo × la menor y la mayor aceleración del perfil de proceso. OrcaSlicer necesita al menos 2 flujos por aceleración; entre ellos interpola. Primero se imprimen las bases de todas las torres por capas, luego las torres por objeto. El diámetro es un mínimo común (0 = auto).",
        "4 tours : débit min et max × la plus faible et la plus forte accélération du profil de traitement. OrcaSlicer a besoin d'au moins 2 débits par accélération ; il interpole entre eux. Les bases de toutes les tours sont imprimées d'abord, couche par couche, puis les tours objet par objet. Le diamètre est un minimum commun (0 = auto).",
        "4 torri: flusso minimo e massimo × l'accelerazione più bassa e più alta del profilo di processo. OrcaSlicer richiede almeno 2 flussi per accelerazione; tra questi interpola. Prima si stampano le basi di tutte le torri, strato per strato, poi le torri oggetto per oggetto. Il diametro è un minimo comune (0 = auto).",
        "4 torres: vazão mínima e máxima × a menor e a maior aceleração do perfil de processo. O OrcaSlicer precisa de pelo menos 2 vazões por aceleração; entre elas ele interpola. Primeiro são impressas as bases de todas as torres, camada por camada, depois as torres objeto por objeto. O diâmetro é um mínimo comum (0 = auto).",
        "4 wieże: minimalny i maksymalny przepływ × najmniejsze i największe przyspieszenie profilu procesu. OrcaSlicer potrzebuje co najmniej 2 przepływów na każde przyspieszenie; pomiędzy nimi interpoluje. Najpierw drukowane są podstawy wszystkich wież warstwami, potem wieże według obiektów. Średnica to wspólne minimum (0 = auto).",
        "タワー4本：最小・最大流量 × プロセスプロファイルの最小・最大加速度。OrcaSlicer は加速度ごとに2つ以上の流量が必要で、その間は補間します。まず全タワーのベースをレイヤーごとに、次にタワーをオブジェクトごとに印刷します。直径は全タワー共通の最小値（0 = 自動）。",
        "타워 4개: 최소·최대 유량 × 프로세스 프로파일의 최소·최대 가속도. OrcaSlicer는 가속도마다 유량이 2개 이상 필요하며 그 사이는 보간합니다. 먼저 모든 타워의 베이스를 레이어별로, 그다음 타워를 객체별로 인쇄합니다. 직경은 모든 타워 공통 최소값(0 = 자동)입니다.",
    ),
    "d_auto": (
        "авто",
        "auto",
        "auto",
        "auto",
        "auto",
        "auto",
        "auto",
        "auto",
        "自動",
        "자동",
    ),
    "d_profile": (
        "з профілю",
        "from preset",
        "aus Profil",
        "del perfil",
        "du profil",
        "dal profilo",
        "do perfil",
        "z profilu",
        "プロファイル",
        "프로파일",
    ),
    "d_rod": (
        "Вежі, крім останньої, вищі за {m} мм (висота до напрямної) — збільште крок PA",
        "Towers except the last are taller than {m} mm (clearance height to rod) — increase the PA step",
        "Türme außer dem letzten sind höher als {m} mm (Höhe bis zur Führung) — PA-Schritt erhöhen",
        "Las torres salvo la última superan {m} mm (altura hasta la guía) — aumente el paso de PA",
        "Les tours sauf la dernière dépassent {m} mm (hauteur de dégagement jusqu'à la tige) — augmentez le pas de PA",
        "Le torri tranne l'ultima superano {m} mm (altezza libera fino alla barra) — aumenta il passo di PA",
        "As torres, exceto a última, passam de {m} mm (altura livre até a guia) — aumente o passo de PA",
        "Wieże poza ostatnią są wyższe niż {m} mm (wysokość do prowadnicy) — zwiększ krok PA",
        "最後以外のタワーが {m} mm（ロッドまでの高さ）を超えています — PA ステップを大きくしてください",
        "마지막을 제외한 타워가 {m} mm(로드까지 높이)를 넘습니다 — PA 단계를 늘리세요",
    ),
    "d_ser_info": (
        "Веж у серії: {k}, по черзі, кожна {h} мм",
        "{k} towers one after another, {h} mm each",
        "{k} Türme nacheinander, je {h} mm",
        "{k} torres una tras otra, {h} mm cada una",
        "{k} tours l'une après l'autre, {h} mm chacune",
        "{k} torri una dopo l'altra, {h} mm ciascuna",
        "{k} torres uma após a outra, {h} mm cada",
        "Wież w serii: {k}, po kolei, każda {h} mm",
        "{k} 本のタワーを順番に、各 {h} mm",
        "타워 {k}개를 차례로, 각 {h} mm",
    ),
    "err_series_tall": (
        "Вежа {h} мм вища за висоту до напрямної {m} мм: у серії по об'єктах головка зачепить надруковані вежі. Збільште крок PA або звузьте діапазон",
        "The tower ({h} mm) is taller than the clearance height to rod ({m} mm): printing by object the head would hit the printed towers. Increase the PA step or narrow the range",
        "Der Turm ({h} mm) ist höher als die Höhe bis zur Führung ({m} mm): beim Druck nach Objekt träfe der Kopf die gedruckten Türme. PA-Schritt erhöhen oder Bereich verkleinern",
        "La torre ({h} mm) supera la altura hasta la guía ({m} mm): imprimiendo por objeto el cabezal chocaría con las torres impresas. Aumente el paso de PA o reduzca el rango",
        "La tour ({h} mm) dépasse la hauteur de dégagement jusqu'à la tige ({m} mm) : en impression objet par objet, la tête heurterait les tours déjà imprimées. Augmentez le pas de PA ou réduisez la plage",
        "La torre ({h} mm) supera l'altezza libera fino alla barra ({m} mm): stampando oggetto per oggetto la testina urterebbe le torri già stampate. Aumenta il passo di PA o restringi l'intervallo",
        "A torre ({h} mm) é mais alta que a altura livre até a guia ({m} mm): imprimindo objeto por objeto, o cabeçote bateria nas torres já impressas. Aumente o passo de PA ou reduza o intervalo",
        "Wieża ({h} mm) jest wyższa niż wysokość do prowadnicy ({m} mm): przy druku według obiektów głowica zahaczy o wydrukowane wieże. Zwiększ krok PA lub zawęź zakres",
        "タワー（{h} mm）がロッドまでの高さ（{m} mm）を超えています。オブジェクトごとの印刷ではヘッドが印刷済みのタワーに当たります。PA ステップを大きくするか範囲を狭めてください",
        "타워({h} mm)가 로드까지 높이({m} mm)보다 높습니다. 객체별 출력 시 헤드가 출력된 타워에 부딪힙니다. PA 단계를 늘리거나 범위를 좁히세요",
    ),
    "err_series_fit": (
        "Веж у серії: {n} — не вміщаються на столі з радіусом огляду головки {r} мм, зменшіть діаметр вежі",
        "{n} towers do not fit on the bed with the extruder clearance radius {r} mm — reduce the tower diameter",
        "{n} Türme passen mit dem Kopf-Freiradius {r} mm nicht aufs Bett — Turmdurchmesser verringern",
        "{n} torres no caben en la cama con el radio de separación del cabezal {r} mm — reduzca el diámetro de la torre",
        "{n} tours ne tiennent pas sur le plateau avec le rayon de dégagement de la tête {r} mm — réduisez le diamètre de la tour",
        "{n} torri non entrano nel piano con il raggio libero della testina di {r} mm — riduci il diametro della torre",
        "{n} torres não cabem na mesa com o raio livre do cabeçote de {r} mm — reduza o diâmetro da torre",
        "{n} wież nie mieści się na stole przy promieniu prześwitu głowicy {r} mm — zmniejsz średnicę wieży",
        "タワー {n} 本はヘッドのクリアランス半径 {r} mm ではベッドに収まりません — タワーの直径を小さくしてください",
        "타워 {n}개가 헤드 간격 반경 {r} mm로는 베드에 들어가지 않습니다 — 타워 직경을 줄이세요",
    ),
    "summary_series": (
        "серія по об'єктах, веж: {k}, по {bands} поясів × {bh} мм, висота {h} мм, ≈ {g} г",
        "series of {k} towers by object, {bands} bands × {bh} mm each, height {h} mm, ≈ {g} g",
        "Serie aus {k} Türmen nach Objekt, je {bands} Bänder × {bh} mm, Höhe {h} mm, ≈ {g} g",
        "serie de {k} torres por objeto, {bands} franjas × {bh} mm cada una, altura {h} mm, ≈ {g} g",
        "série de {k} tours objet par objet, {bands} bandes × {bh} mm chacune, hauteur {h} mm, ≈ {g} g",
        "serie di {k} torri oggetto per oggetto, {bands} fasce × {bh} mm ciascuna, altezza {h} mm, ≈ {g} g",
        "série de {k} torres objeto por objeto, {bands} faixas × {bh} mm cada, altura {h} mm, ≈ {g} g",
        "seria według obiektów, wież: {k}, po {bands} pasów × {bh} mm, wysokość {h} mm, ≈ {g} g",
        "オブジェクトごとに {k} 本のタワー、各 {bands} 帯 × {bh} mm、高さ {h} mm、≈ {g} g",
        "객체별 타워 {k}개, 각 {bands}개 띠 × {bh} mm, 높이 {h} mm, ≈ {g} g",
    ),
    "adaptive_series": (
        "Для adaptive PA (профіль філаменту, рядки PA,витрата,прискорення; <PA> — значення найкращого пояса кожної вежі):",
        "For adaptive PA (filament profile, lines PA,flow,acceleration; <PA> is the value of the best band of each tower):",
        "Für Adaptive PA (Filamentprofil, Zeilen PA,Durchfluss,Beschleunigung; <PA> ist der Wert des besten Bandes jedes Turms):",
        "Para PA adaptativo (perfil de filamento, líneas PA,flujo,aceleración; <PA> es el valor de la mejor franja de cada torre):",
        "Pour le PA adaptatif (profil de filament, lignes PA,débit,accélération ; <PA> est la valeur de la meilleure bande de chaque tour) :",
        "Per il PA adattivo (profilo filamento, righe PA,flusso,accelerazione; <PA> è il valore della fascia migliore di ogni torre):",
        "Para o PA adaptativo (perfil de filamento, linhas PA,vazão,aceleração; <PA> é o valor da melhor faixa de cada torre):",
        "Dla adaptacyjnego PA (profil filamentu, wiersze PA,przepływ,przyspieszenie; <PA> to wartość najlepszego pasa każdej wieży):",
        "アダプティブ PA 用（フィラメントプロファイル、行 PA,流量,加速度。<PA> は各タワーの最良の帯の値）：",
        "적응형 PA용(필라멘트 프로파일, 행 PA,유량,가속도; <PA>는 각 타워의 가장 좋은 띠 값):",
    ),
    "d_advanced": (
        "Розширені",
        "Advanced",
        "Erweitert",
        "Avanzado",
        "Avancé",
        "Avanzate",
        "Avançado",
        "Zaawansowane",
        "詳細設定",
        "고급",
    ),
    "d_skirt_l": (
        "Шарів юбки:",
        "Base disk layers:",
        "Sockelschichten:",
        "Capas del disco base:",
        "Couches du disque de base :",
        "Strati del disco di base:",
        "Camadas do disco de base:",
        "Warstwy podstawy:",
        "ベースディスクの層数：",
        "베이스 디스크 레이어 수:",
    ),
    "d_purge": (
        "Власна лінія прочистки (якщо START_PRINT не прочищає):",
        "Own purge line (if START_PRINT does not purge):",
        "Eigene Reinigungslinie (wenn START_PRINT nicht reinigt):",
        "Línea de purga propia (si START_PRINT no purga):",
        "Ligne de purge propre (si START_PRINT ne purge pas) :",
        "Linea di spurgo propria (se START_PRINT non spurga):",
        "Linha de purga própria (se o START_PRINT não purgar):",
        "Własna linia czyszcząca (jeśli START_PRINT nie czyści):",
        "独自のパージライン（START_PRINT でパージしない場合）：",
        "자체 퍼지 라인(START_PRINT가 퍼지하지 않을 때):",
    ),
    "d_open_after": (
        "Відкрити G-код в Orca після генерації:",
        "Open the G-code in Orca afterwards:",
        "G-Code danach in Orca öffnen:",
        "Abrir el G-code en Orca después:",
        "Ouvrir ensuite le G-code dans Orca :",
        "Apri poi il G-code in Orca:",
        "Abrir o G-code no Orca depois:",
        "Otwórz G-code w Orca po wygenerowaniu:",
        "生成後に Orca で G-code を開く：",
        "생성 후 Orca에서 G-code 열기:",
    ),
    "d_send": (
        "Надіслати на принтер ({host}):",
        "Send to printer ({host}):",
        "An Drucker senden ({host}):",
        "Enviar a la impresora ({host}):",
        "Envoyer à l'imprimante ({host}) :",
        "Invia alla stampante ({host}):",
        "Enviar para a impressora ({host}):",
        "Wyślij do drukarki ({host}):",
        "プリンターに送信（{host}）：",
        "프린터로 전송 ({host}):",
    ),
    "d_start_print": (
        "і почати друк:",
        "and start printing:",
        "und Druck starten:",
        "e iniciar la impresión:",
        "et lancer l'impression :",
        "e avvia la stampa:",
        "e iniciar a impressão:",
        "i rozpocznij druk:",
        "印刷を開始：",
        "출력 시작:",
    ),
    "d_cancel": (
        "Скасувати",
        "Cancel",
        "Abbrechen",
        "Cancelar",
        "Annuler",
        "Annulla",
        "Cancelar",
        "Anuluj",
        "キャンセル",
        "취소",
    ),
    "d_check": (
        "Перевір значення",
        "Check the values",
        "Werte prüfen",
        "Revisa los valores",
        "Vérifiez les valeurs",
        "Controlla i valori",
        "Verifique os valores",
        "Sprawdź wartości",
        "値を確認してください",
        "값을 확인하세요",
    ),
    "d_cap_spd": (
        "макс. швидкість принтера {v} мм/с",
        "printer max speed {v} mm/s",
        "max. Druckergeschwindigkeit {v} mm/s",
        "velocidad máx. de la impresora {v} mm/s",
        "vitesse max. de l'imprimante {v} mm/s",
        "velocità max della stampante {v} mm/s",
        "velocidade máx. da impressora {v} mm/s",
        "maks. prędkość drukarki {v} mm/s",
        "プリンターの最大速度 {v} mm/s",
        "프린터 최대 속도 {v} mm/s",
    ),
    "d_lim_spd": (
        "швидкість {a} → {b} мм/с ({why})",
        "speed {a} → {b} mm/s ({why})",
        "Geschwindigkeit {a} → {b} mm/s ({why})",
        "velocidad {a} → {b} mm/s ({why})",
        "vitesse {a} → {b} mm/s ({why})",
        "velocità {a} → {b} mm/s ({why})",
        "velocidade {a} → {b} mm/s ({why})",
        "prędkość {a} → {b} mm/s ({why})",
        "速度 {a} → {b} mm/s（{why}）",
        "속도 {a} → {b} mm/s ({why})",
    ),
    "d_lim_acc": (
        "прискорення {a} → {b} мм/с² (ліміт принтера)",
        "acceleration {a} → {b} mm/s² (printer limit)",
        "Beschleunigung {a} → {b} mm/s² (Druckerlimit)",
        "aceleración {a} → {b} mm/s² (límite de la impresora)",
        "accélération {a} → {b} mm/s² (limite de l'imprimante)",
        "accelerazione {a} → {b} mm/s² (limite della stampante)",
        "aceleração {a} → {b} mm/s² (limite da impressora)",
        "przyspieszenie {a} → {b} mm/s² (limit drukarki)",
        "加速度 {a} → {b} mm/s²（プリンターの上限）",
        "가속도 {a} → {b} mm/s² (프린터 한계)",
    ),
    "d_info1": (
        "Поясів: {n}, висота вежі ≈ {h} мм + юбка",
        "Bands: {n}, tower height ≈ {h} mm + base disk",
        "Bänder: {n}, Turmhöhe ≈ {h} mm + Sockel",
        "Bandas: {n}, altura de la torre ≈ {h} mm + disco base",
        "Bandes : {n}, hauteur de la tour ≈ {h} mm + disque de base",
        "Fasce: {n}, altezza della torre ≈ {h} mm + disco di base",
        "Faixas: {n}, altura da torre ≈ {h} mm + disco de base",
        "Pasy: {n}, wysokość wieży ≈ {h} mm + podstawa",
        "バンド数：{n}、タワー高さ ≈ {h} mm + ベースディスク",
        "밴드: {n}개, 타워 높이 ≈ {h} mm + 베이스 디스크",
    ),
    "d_info2": (
        "Діаметр: {d} мм (розгін/гальмування на {r} мм шляху; мінімум для руху {dm} мм, для стійкості {ds} мм)",
        "Diameter: {d} mm (accelerating/braking over {r} mm of path; minimum for motion {dm} mm, for stability {ds} mm)",
        "Durchmesser: {d} mm (Beschleunigen/Bremsen auf {r} mm Weg; Minimum für Bewegung {dm} mm, für Stabilität {ds} mm)",
        "Diámetro: {d} mm (aceleración/frenado en {r} mm de recorrido; mínimo por movimiento {dm} mm, por estabilidad {ds} mm)",
        "Diamètre : {d} mm (accélération/freinage sur {r} mm de trajet ; minimum pour le mouvement {dm} mm, pour la stabilité {ds} mm)",
        "Diametro: {d} mm (accelerazione/frenata su {r} mm di percorso; minimo per il moto {dm} mm, per la stabilità {ds} mm)",
        "Diâmetro: {d} mm (aceleração/frenagem em {r} mm de percurso; mínimo para o movimento {dm} mm, para a estabilidade {ds} mm)",
        "Średnica: {d} mm (rozpędzanie/hamowanie na {r} mm drogi; minimum dla ruchu {dm} mm, dla stabilności {ds} mm)",
        "直径：{d} mm（加減速に {r} mm の経路；動作の最小 {dm} mm、安定性の最小 {ds} mm）",
        "직경: {d} mm (가감속에 경로 {r} mm; 동작 최소 {dm} mm, 안정성 최소 {ds} mm)",
    ),
    "d_info3": (
        "Зовнішня стінка: {v} мм/с, {a} мм/с², лінія {w}×{lh} мм → витрата <b>{q} мм³/с</b>; внутрішня — за пресетом процесу",
        "Outer wall: {v} mm/s, {a} mm/s², line {w}×{lh} mm → flow <b>{q} mm³/s</b>; inner wall per the process preset",
        "Außenwand: {v} mm/s, {a} mm/s², Linie {w}×{lh} mm → Durchfluss <b>{q} mm³/s</b>; Innenwand laut Prozessprofil",
        "Pared exterior: {v} mm/s, {a} mm/s², línea {w}×{lh} mm → caudal <b>{q} mm³/s</b>; la interior según el perfil de proceso",
        "Paroi extérieure : {v} mm/s, {a} mm/s², ligne {w}×{lh} mm → débit <b>{q} mm³/s</b> ; paroi intérieure selon le profil de traitement",
        "Parete esterna: {v} mm/s, {a} mm/s², linea {w}×{lh} mm → flusso <b>{q} mm³/s</b>; parete interna secondo il profilo di processo",
        "Parede externa: {v} mm/s, {a} mm/s², linha {w}×{lh} mm → vazão <b>{q} mm³/s</b>; parede interna conforme o perfil de processo",
        "Ścianka zewnętrzna: {v} mm/s, {a} mm/s², linia {w}×{lh} mm → przepływ <b>{q} mm³/s</b>; wewnętrzna wg profilu procesu",
        "外壁：{v} mm/s、{a} mm/s²、線 {w}×{lh} mm → 流量 <b>{q} mm³/s</b>；内壁はプロセスプリセットに従う",
        "외벽: {v} mm/s, {a} mm/s², 라인 {w}×{lh} mm → 유량 <b>{q} mm³/s</b>; 내벽은 공정 프리셋을 따름",
    ),
    "d_plimit": (
        "Ліміт принтера: {list}",
        "Printer limit: {list}",
        "Druckerlimit: {list}",
        "Límite de la impresora: {list}",
        "Limite de l'imprimante : {list}",
        "Limite della stampante: {list}",
        "Limite da impressora: {list}",
        "Limit drukarki: {list}",
        "プリンターの上限：{list}",
        "프린터 한계: {list}",
    ),
    "d_small": (
        "Замалий діаметр для такої швидкості й прискорення",
        "Diameter too small for this speed and acceleration",
        "Durchmesser zu klein für diese Geschwindigkeit und Beschleunigung",
        "Diámetro demasiado pequeño para esta velocidad y aceleración",
        "Diamètre trop petit pour cette vitesse et cette accélération",
        "Diametro troppo piccolo per questa velocità e accelerazione",
        "Diâmetro pequeno demais para essa velocidade e aceleração",
        "Za mała średnica dla tej prędkości i przyspieszenia",
        "この速度と加速度には直径が小さすぎます",
        "이 속도와 가속도에는 직경이 너무 작습니다",
    ),
    "d_tall": (
        "Більше за висоту друку принтера ({m} мм)",
        "Exceeds the printer's printable height ({m} mm)",
        "Übersteigt die Druckhöhe des Druckers ({m} mm)",
        "Supera la altura de impresión ({m} mm)",
        "Dépasse la hauteur d'impression de l'imprimante ({m} mm)",
        "Supera l'altezza di stampa della stampante ({m} mm)",
        "Excede a altura de impressão da impressora ({m} mm)",
        "Przekracza wysokość druku drukarki ({m} mm)",
        "プリンターの造形高さ（{m} mm）を超えています",
        "프린터 출력 높이({m} mm)를 넘습니다",
    ),
    "d_bad": (
        "Некоректне значення: {id}",
        "Invalid value: {id}",
        "Ungültiger Wert: {id}",
        "Valor no válido: {id}",
        "Valeur invalide : {id}",
        "Valore non valido: {id}",
        "Valor inválido: {id}",
        "Nieprawidłowa wartość: {id}",
        "無効な値：{id}",
        "잘못된 값: {id}",
    ),
}

_LANG = "uk"
_LANG_ALIASES = {"ukrainian": "uk", "english": "en", "german": "de", "deutsch": "de", "spanish": "es",
                 "french": "fr", "français": "fr", "francais": "fr", "italian": "it", "italiano": "it",
                 "portuguese": "pt", "português": "pt", "portugues": "pt",
                 "polish": "pl", "japanese": "ja", "korean": "ko"}
SETTINGS_FILE = os.path.join(OUT_DIR, "pa_tower_settings.json")


def T(key, **kw):
    """Text of key in the current language (English when the language is unknown)."""
    row = TR[key]
    s = row[LANGS.index(_LANG)] if _LANG in LANGS else row[1]
    return s.format(**kw) if kw else s


def set_lang(code):
    global _LANG
    code = lang_code(code)
    if code:
        _LANG = code
    return _LANG


def lang_code(value):
    """'uk_UA', 'ja-JP', 'German_Germany', 'de' -> a code of LANGS, or None."""
    if not value:
        return None
    v = str(value).strip().lower().replace("-", "_")
    for name, code in _LANG_ALIASES.items():
        if v.startswith(name):
            return code
    v = v.split("_")[0].split(".")[0]
    return v if v in LANGS else None


def ensure_out_dir():
    """Create Documents/OrcaPA only when it is missing: OrcaSlicer's sandbox refuses mkdir on a folder that the
    plugin may only write into, even when the folder already exists (os.makedirs calls mkdir anyway)."""
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR, exist_ok=True)


def _load_settings():
    import json
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_lang(code):
    """Remember the language picked in the dialog (Documents/OrcaPA/pa_tower_settings.json)."""
    import json
    code = lang_code(code)
    if not code:
        return
    try:
        ensure_out_dir()
        data = _load_settings()
        data["lang"] = code
        with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception:
        pass


def detect_lang():
    """Language: the one picked in the dialog before, else OrcaSlicer's own language, else the system's, else English."""
    import json
    cands = [_load_settings().get("lang")]
    if orca is not None:
        try:
            info = orca.host.app_info()
            cands += [info.get("language"), info.get("locale")]
        except Exception:
            pass
    # OrcaSlicer.conf only offline: inside OrcaSlicer app_info() has the language, and reading a file outside the
    # allowed folder would make OrcaSlicer show a "operation refused" message
    homes = [] if orca is not None else [os.environ.get("APPDATA"), os.path.expanduser("~/Library/Application Support"),
                                         os.path.expanduser("~/.config")]
    for home in homes:
        if not home:
            continue
        try:
            with open(os.path.join(home, "OrcaSlicer", "OrcaSlicer.conf"), encoding="utf-8") as fh:
                cands.append(json.load(fh).get("app", {}).get("language"))
            break
        except Exception:
            continue
    try:
        import locale
        cands.append(locale.getlocale()[0])
    except Exception:
        pass
    for c in cands:
        code = lang_code(c)
        if code:
            return code
    return "en"


def dialog_texts() -> dict:
    """{lang: {key: text}} of the dialog keys, for the dialog's JavaScript."""
    keys = [k for k in TR if k.startswith("d_")] + ["howto", "title", "host_none", "err_series_fit"]
    return {lang: {k: TR[k][i] for k in keys} for i, lang in enumerate(LANGS)}


# ------------------------------------------------------------------------------------------------
# the tower
# ------------------------------------------------------------------------------------------------
def pa_values(p):
    start, end, step = float(p["pa_start"]), float(p["pa_end"]), float(p["pa_step"])
    if step <= 0:
        raise ValueError(T("err_step"))
    if end < start:
        raise ValueError(T("err_range"))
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
        raise ValueError(T("err_speed"))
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
        caps.append((max_vol / line_area(w, lh), T("cap_vol", v=f"{max_vol:g}")))
    for k in ("machine_max_speed_x", "machine_max_speed_y"):
        v = cfg.f(k, 0)
        if v > 0:
            caps.append((v, f"{k} = {v:g} " + T("u_mms")))
    if caps:
        cap, why = min(caps)
        if speed > cap + 1e-6:
            notes.append(T("note_speed", a=f"{speed:g}", b=f"{cap:.1f}", why=why))
            speed = round(cap, 1)
    acaps = [(cfg.f(k, 0), k) for k in ("machine_max_acceleration_extruding", "machine_max_acceleration_x",
                                         "machine_max_acceleration_y")]
    acaps = [c for c in acaps if c[0] > 0]
    if acaps:
        cap, why = min(acaps)
        if accel > cap + 1e-6:
            notes.append(T("note_accel", a=f"{accel:g}", b=f"{cap:g}", why=why))
            accel = cap
    return speed, accel, notes


def role_profile(cfg, key):
    """Line width, speed, acceleration and volumetric cap of a role (SERIES_ROLES) from the presets."""
    _, wkey, skey, akey = next(r for r in SERIES_ROLES if r[0] == key)
    acc_default = cfg.f("default_acceleration", 0) or DEFAULT_PARAMS["accel"]
    a_s = cfg.s(akey)
    try:
        a = acc_default * float(a_s[:-1]) / 100 if a_s.endswith("%") else float(a_s or 0)
    except ValueError:
        a = 0.0
    v = cfg.f(skey, 0) or DEFAULT_PARAMS["speed"]
    cap = outer_flow_cap(cfg) if key == "outer" else cfg.f("filament_max_volumetric_speed", 0)
    return {"w": cfg.width(wkey), "v": v, "a": a or acc_default, "cap": cap}


def series_bounds(cfg):
    """Acceleration range of the process roles and the default highest flow of a series: the filament max
    volumetric speed, else (0) the fastest role speed (the dialog multiplies it by the line area)."""
    roles = [role_profile(cfg, r[0]) for r in SERIES_ROLES]
    return {"acc": [min(r["a"] for r in roles), max(r["a"] for r in roles)],
            "fmax": cfg.f("filament_max_volumetric_speed", 0), "vmax": max(r["v"] for r in roles),
            "roles": [dict(r, k=k[0]) for k, r in zip(SERIES_ROLES, roles)],   # for the help in the dialog
            "fil": {"type": cfg.s("filament_type"), "name": cfg.s("filament_settings_id").strip('"'),
                    "nozzle": cfg.s("nozzle_type")}}


def series_specs(cfg, lh, q_min, q_max):
    """Towers of a series, a 2 x 2 grid: the flows q_min and q_max (0 = filament max volumetric speed) at the outer
    wall line width, each at the lowest and at the highest acceleration of the process roles. OrcaSlicer's adaptive
    PA keeps an acceleration only when it has at least 2 flows, so every acceleration gets both flows. When the
    two accelerations are equal there are 2 towers. The machine max speed caps the highest flow. The dialog's
    JavaScript does the same (serSpecs)."""
    w = cfg.width("outer_wall_line_width")
    area = line_area(w, lh)
    b = series_bounds(cfg)
    q_hi = q_max or b["fmax"] or b["vmax"] * area
    spd = [v for v in (cfg.f("machine_max_speed_x", 0), cfg.f("machine_max_speed_y", 0)) if v > 0]
    if spd:
        q_hi = min(q_hi, min(spd) * area)
    q_lo = q_min if q_min > 0 else DEFAULT_PARAMS["flow_min"]
    if q_lo >= q_hi - 1e-6:
        raise ValueError(T("d_err_flow", q=f"{q_hi:.1f}"))
    specs = []
    for a0 in sorted(set(apply_limits(cfg, 1.0, a, w, lh, volumetric=False)[1] for a in b["acc"])):
        for q in (q_lo, q_hi):
            v = math.floor(q / area * 10 + 1e-6) / 10
            v, a, _ = apply_limits(cfg, v, a0, w, lh, volumetric=False)
            i = len(specs) + 1
            specs.append({"key": f"f{i}", "name": T("d_tower_i", i=i), "w": w, "speed": v, "accel": a})
    return specs


def footprint(cx, cy, rs, tab_w, tab_h):
    """Points of the first layer outline of a tower: base disk and (tab_h > 0) the tab in front."""
    pts = [(cx + rs * math.cos(2 * math.pi * k / 90), cy + rs * math.sin(2 * math.pi * k / 90)) for k in range(90)]
    if tab_h > 0:
        yb = cy - rs - tab_h
        for k in range(21):
            x = cx - tab_w / 2 + tab_w * k / 20
            pts.append((x, yb))
        for k in range(11):
            y = yb + (rs * 0.5 + tab_h) * k / 10
            pts += [(cx - tab_w / 2, y), (cx + tab_w / 2, y)]
    return pts


TAB_LINE_GAP = 1.5   # mm between the two lines of the tab


def tab_lines(q, accel, speed):
    """Text of the tab: OrcaSlicer's adaptive PA triplet "PA,flow,acceleration" with an empty place for the PA of
    the best band (written by hand), flow in mm3/s with 2 decimals; then the speed. The dialog builds the same."""
    return [f"P___,F{q:.2f},A{accel:g}", f"S{speed:g}"]


def tab_height(text_h):
    """Tab height: two lines of digits plus margins."""
    return 2 * text_h + TAB_LINE_GAP + 2.5


def series_layout(sizes, box, tab_h):
    """Corners for the towers of a series, sizes [(R, Rs, tab_w)], box (x_left, x_right, y_front, y_back) of the
    centres. The bases (disk + tab) are printed first for all towers, then the towers one after another: the
    clearance that counts is between tower walls (centre distance - R1 - R2); the bases must not overlap.
    Every assignment of corners is tried, the largest smallest wall clearance wins.
    Returns (that clearance, [(x, y)]) or (-1e9, ...) if the bases overlap everywhere.
    The dialog's JavaScript does the same (seriesFit)."""
    import itertools
    xl, xr, yf, yb = box
    corners = [(xl, yf), (xr, yf), (xl, yb), (xr, yb)]
    best = (-1e9, corners[:len(sizes)])
    for combo in itertools.combinations(range(4), len(sizes)):
        for perm in itertools.permutations(combo):
            pos = [corners[i] for i in perm]
            m, ok = 1e9, True
            for i in range(len(pos)):
                pts = footprint(pos[i][0], pos[i][1], sizes[i][1], sizes[i][2], tab_h)
                for j in range(len(pos)):
                    if i == j:
                        continue
                    jx, jy = pos[j]
                    if min(math.hypot(px - jx, py - jy) for px, py in pts) < sizes[j][1] + 1.0:
                        ok = False   # base i runs into base j
                    if j < i:
                        m = min(m, math.hypot(pos[i][0] - jx, pos[i][1] - jy) - sizes[i][0] - sizes[j][0])
            if ok and m > best[0] + 1e-9:
                best = (m, pos)
    return best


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
    series = bool(p.get("series"))
    if series:
        # towers over a range of flow and acceleration: the points of OrcaSlicer's adaptive PA table
        specs = series_specs(cfg, lh, float(p.get("flow_min", 0) or 0), float(p.get("flow_max", 0) or 0))
    else:
        v, a, limit_notes = apply_limits(cfg, float(p["speed"]), float(p["accel"]), w, lh, volumetric=False)
        warnings += limit_notes
        specs = [{"key": "", "name": "", "w": w, "speed": v, "accel": a}]
    speed, accel, w = specs[0]["speed"], specs[0]["accel"], specs[0]["w"]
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
    d_stable = math.ceil(n * band_h / STABILITY_RATIO / 5.0 - 1e-9) * 5.0
    base_layers = max(1, int(p["base_layers"]))
    text_layers = max(0, int(p["text_layers"])) if p["print_values"] else 0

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
        warnings.append(T("warn_height", h=f"{total_h:.1f}", m=f"{max_h:.0f}"))
    # by object: every tower but the last passes under the gantry while the next ones are printed
    rod = cfg.f("extruder_clearance_height_to_rod", 0)
    if len(specs) > 1 and rod > 0 and total_h > rod + 1e-6:
        raise ValueError(T("err_series_tall", h=f"{total_h:.1f}", m=f"{rod:g}"))

    step_deg = 360.0 / n
    a0 = float(p["start_angle"])
    seam_gap = cfg.s("seam_gap") or "10%"
    gap_mm = nozzle * float(seam_gap[:-1]) / 100 if seam_gap.endswith("%") else float(seam_gap or 0)

    th_set = float(p["text_height"])
    labels = [f"{v:.{dec}f}" for v in values]
    jerk_outer = pct_of("outer_wall_jerk", jerk_default) or jerk_default
    flow_outer = cfg.f("outer_wall_flow_ratio", 1.0) or 1.0

    def tower_geom(spec):
        sp, ac, ww = spec["speed"], spec["accel"], spec["w"]
        tag = (spec["name"] + ": ") if spec["name"] else ""
        d_motion = auto_diameter(sp, ac)
        d_set = float(p["diameter"])
        if series:   # the set diameter is a common minimum: a tower that needs more for its speed gets more
            D = max(d_set, d_motion, d_stable)
        else:
            D = d_set or max(d_motion, d_stable)
        if D < d_motion - 1e-6:
            warnings.append(tag + T("warn_diam", D=f"{D:g}", dm=f"{d_motion:g}", v=f"{sp:g}", a=f"{ac:g}"))
        if D < d_stable - 1e-6:
            warnings.append(tag + T("warn_tall", r=f"{STABILITY_RATIO:g}"))
        R = D / 2
        if R - loops * ww < 2:
            raise ValueError(T("err_walls"))
        # text size: fits the arc between two neighbouring seams at the inner text radius; the labels start
        # further out (up to 10 mm) when the arc at R + 2 is too short for the set digit height
        r_text0 = min(max(R + 2.0, th_set * n / (0.75 * 2 * math.pi)), R + 12.0)
        th = min(th_set, 0.75 * 2 * math.pi * r_text0 / n)
        longest = max(text_strokes(s, th)[1] for s in labels)
        Rs = float(p["skirt_diameter"]) / 2 or (r_text0 + longest + 3.0 if p["print_values"] else R + 5.0)
        Rs = math.ceil(Rs - 1e-9)
        if Rs < R + 3:
            raise ValueError(T("err_skirt"))
        if p["print_values"] and r_text0 + longest > Rs - w0:
            warnings.append(tag + T("warn_labels"))
        q = flow_of(sp, ww, lh)
        # the tab carries its text at the height of the values on the disk; as wide as that text needs,
        # but within the skirt width
        tab_need = text_strokes(tab_lines(q, ac, sp)[0], th)[1] + 4.0
        return dict(spec, D=D, R=R, r_text0=r_text0, th=th, Rs=Rs, q=q,
                    tab_w=min(max(tab_need, 20.0), 2 * (Rs - 2.0)),
                    r_outer=Role("Outer wall", ww, sp, ac, jerk_outer, flow_outer))

    towers = [tower_geom(sp) for sp in specs]
    tab_h = tab_height(th_set)
    tab_hh = tab_h if p["print_values"] else 0.0
    margin = 8.0 if p["purge_line"] else 2.0   # room for the purge line in front of the part
    x0, y0, x1, y1 = cfg.bed_area()
    if len(towers) == 1:
        t = towers[0]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        front = cy - t["Rs"] - tab_hh
        if front < y0 + margin:
            cy += y0 + margin - front
        if cx - t["Rs"] < x0 or cx + t["Rs"] > x1 or cy + t["Rs"] > y1:
            raise ValueError(T("err_bed"))
        t["cx"], t["cy"] = cx, cy
    else:
        # corners of the bed, as far apart as possible; the print head (extruder clearance radius around the
        # nozzle) must stay clear of the walls of the towers printed before, wherever the nozzle prints the next
        # one (its base disk and tab are only a few layers high and do not count)
        rs = max(t["Rs"] for t in towers)
        xl, xr = x0 + 2.0 + rs, x1 - 2.0 - rs
        yf, yb = y0 + margin + tab_hh + rs, y1 - 2.0 - rs
        if xr < xl or yb < yf:
            raise ValueError(T("err_bed"))
        clr = cfg.f("extruder_clearance_radius", 0)
        margin_mm, spots = series_layout([(t["R"], t["Rs"], t["tab_w"]) for t in towers], (xl, xr, yf, yb), tab_hh)
        if margin_mm < clr - 1e-6:
            raise ValueError(T("err_series_fit", n=len(towers), r=f"{clr:g}"))
        for t, (sx, sy) in zip(towers, spots):
            t["cx"], t["cy"] = sx, sy
    t = towers[0]
    cx, cy, D, R, Rs, r_text0, th, tab_w = t["cx"], t["cy"], t["D"], t["R"], t["Rs"], t["r_text0"], t["th"], t["tab_w"]
    r_outer = t["r_outer"]
    bb_x0 = min(t["cx"] - t["Rs"] for t in towers)
    bb_x1 = max(t["cx"] + t["Rs"] for t in towers)
    bb_y0 = min(t["cy"] - t["Rs"] - tab_hh for t in towers)
    bb_y1 = max(t["cy"] + t["Rs"] for t in towers)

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
        "first_layer_print_min": [f"{bb_x0:.3f}", f"{bb_y0:.3f}"],
        "first_layer_print_max": [f"{bb_x1:.3f}", f"{bb_y1:.3f}"],
        "first_layer_print_size": [f"{bb_x1 - bb_x0:.3f}", f"{bb_y1 - bb_y0:.3f}"],
        "first_layer_center_no_wipe_tower": [f"{(bb_x0 + bb_x1) / 2:.3f}", f"{(bb_y0 + bb_y1) / 2:.3f}"],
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
    if series:
        g.comment(f"series of {len(towers)} towers: the bases (first {base_layers + text_layers} layers) of all "
                  f"towers by layer, then the towers by object")
        for i, t in enumerate(towers):
            g.comment(f"tower {i + 1} ({t['key']}): {t['speed']:g} mm/s, {t['accel']:g} mm/s2, line {t['w']:g} mm, "
                      f"flow {t['q']:.2f} mm3/s, D{t['D']:g}, at X{t['cx']:.1f} Y{t['cy']:.1f}")
    for i, v in enumerate(values):
        z_from = z_tower0 + i * band_h
        g.comment(f"band {i + 1:2d}: PA {labels[i]}  z {z_from:7.2f} .. {z_from + band_h:7.2f}  "
                  f"seam {(a0 + i * step_deg) % 360:6.1f} deg")
    g.emit("")
    # objects are defined BEFORE the start G-code, as OrcaSlicer does: Klipper START_PRINT macros use them for
    # the adaptive bed mesh and the purge line next to the part (printer.exclude_object.objects)
    label = flavor == "klipper" and cfg.s("exclude_object") != "0" and cfg.s("gcode_label_objects") != "0"
    for i, t in enumerate(towers):
        t["obj"] = "pa_tower_cyl" if not series else f"pa_tower_{i + 1}_{t['key']}"
        if not label:
            continue
        tcx, tcy, trs, tw2 = t["cx"], t["cy"], t["Rs"], t["tab_w"] / 2
        front_y = tcy - trs - tab_hh
        poly = [(tcx + trs * math.cos(2 * math.pi * k / 16), tcy + trs * math.sin(2 * math.pi * k / 16))
                for k in range(16)]
        if p["print_values"]:   # include the tab in front
            poly = [q for q in poly if q[1] >= tcy - trs * 0.5] + [(tcx - tw2, tcy - trs * 0.5), (tcx - tw2, front_y),
                                                                    (tcx + tw2, front_y), (tcx + tw2, tcy - trs * 0.5)]
            poly.sort(key=lambda q: math.atan2(q[1] - tcy, q[0] - tcx))
        pts = ",".join(f"[{x:.3f},{y:.3f}]" for x, y in poly + poly[:1])
        g.emit(f"EXCLUDE_OBJECT_DEFINE NAME={t['obj']} CENTER={tcx:.3f},{tcy:.3f} POLYGON=[{pts}]")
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
        # two lines: OrcaSlicer's adaptive PA triplet "PA,flow,acceleration" of the outer wall with an empty place
        # for the PA of the best band (written by hand), flow in mm3/s with 2 decimals; then the speed
        lines = tab_lines(q_outer, accel, speed)
        tht, lgap = th, TAB_LINE_GAP   # the same digit height as the values on the disk
        widest = max(text_strokes(t, tht)[1] for t in lines)
        if widest > tab_w - 2:
            tht *= (tab_w - 2) / widest
        y_mid = cy - Rs - tab_h / 2
        for j, t in enumerate(lines):
            polys, length = text_strokes(t, tht)
            tx, ty = cx - length / 2, y_mid + (0.5 - j) * (tht + lgap)
            for poly in polys:
                g.polyline([(tx + px, ty + py) for px, py in poly], h)

    before_tpl = cfg.text("before_layer_change_gcode").strip()
    after_tpl = cfg.text("layer_change_gcode").strip()

    def layer_tpl(tpl, li, zz, where):
        if not tpl:
            return ""
        vals = dict(placeholder_values, layer_num=str(li), layer_z=f"{zz:.3f}")
        return fill_placeholders(tpl, vals, warnings, where)

    def set_tower(tw):
        """Make the closures (skirt / text / tower layer) work on this tower."""
        nonlocal cx, cy, R, Rs, r_text0, th, tab_w, r_outer, speed, accel, w, q_outer, obj
        cx, cy, R, Rs, r_text0, th, tab_w = tw["cx"], tw["cy"], tw["R"], tw["Rs"], tw["r_text0"], tw["th"], tw["tab_w"]
        r_outer, speed, accel, w, q_outer, obj = tw["r_outer"], tw["speed"], tw["accel"], tw["w"], tw["q"], tw["obj"]

    def tower_content(li, h):
        """Everything of the current tower in layer li."""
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

    obj = towers[0]["obj"]
    # a series prints the low part of all towers first, layer by layer: base disk, tab and the raised digits
    # (base_layers + text_layers, below 1 mm); then the towers one after another (by object). While a tower is
    # printed the nozzle stays on its wall circle, so only the walls of the towers printed before are obstacles.
    n_low = len(z_list) if len(towers) == 1 else min(len(z_list), base_layers + text_layers)
    gli = 0   # layer number over the whole file
    for li in range(n_low):
        zz, h = z_list[li], h_list[li]
        g.layer(gli, zz, h, layer_tpl(before_tpl, gli, zz, "before layer change G-code"),
                layer_tpl(after_tpl, gli, zz, "layer change G-code"))
        gli += 1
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
        for tw in towers:
            set_tower(tw)
            tower_content(li, h)

    for ti, tw in enumerate(towers if n_low < len(z_list) else []):
        set_tower(tw)
        # next object: up above everything printed so far, over to the tower, down to its next layer there
        g.retract()
        top = z_list[n_low - 1] + 2.0 if ti == 0 else total_h + 5.0
        safe = min(top, max_h) if max_h else top
        g.emit(f"; --- tower {ti + 1}/{len(towers)}: {tw['key']} (by object) ---")
        g.emit(g.zcmd(safe))
        g.time_s += abs(safe - g.z) / (g.z_f / 60)
        g.z = safe
        layer_travel(n_low)
        g.set_motion(*g.travel_motion)
        sx, sy = cx + R - w / 2, cy
        g.emit(f"G1 X{sx:.3f} Y{sy:.3f} F{g.travel_f:.0f}")
        g.time_s += math.hypot(sx - g.x, sy - g.y) / (g.travel_f / 60)
        g.x, g.y, g.hist = sx, sy, []
        g.emit(pa_cmd(flavor, values[(n_low - base_layers) // lpb]))
        for li in range(n_low, len(z_list)):
            zz, h = z_list[li], h_list[li]
            g.layer(gli, zz, h, layer_tpl(before_tpl, gli, zz, "before layer change G-code"),
                    layer_tpl(after_tpl, gli, zz, "layer change G-code"))
            gli += 1
            layer_travel(li)
            if li == fan_layer:
                if fan > 0:
                    g.emit(f"M106 S{fan}")
                if aux_fan and aux_speed > 0:
                    g.emit(f"M106 P2 S{aux_speed}")
            tower_content(li, h)

    t = towers[0]
    speed, accel, w = t["speed"], t["accel"], t["w"]   # the first tower describes the file (config block)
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
    g.emit(f"; total layers count = {gli}")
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
        "print_sequence": "by object" if series else "by layer",
    })
    g.emit("")
    g.emit("; CONFIG_BLOCK_START")
    for k in sorted(block):
        g.emit(f"; {k} = {block[k]}")
    g.emit("; CONFIG_BLOCK_END")

    t = towers[0]
    cx, cy, D, Rs, th, speed, accel, q_outer = t["cx"], t["cy"], t["D"], t["Rs"], t["th"], t["speed"], t["accel"], t["q"]
    info = {
        "series": series,
        "towers": [{k: t[k] for k in ("key", "name", "speed", "accel", "w", "q", "D", "Rs", "cx", "cy")}
                   for t in towers],
        "bands": n, "band_height": band_h, "diameter": D, "skirt_diameter": 2 * Rs, "layers_per_band": lpb, "tower_height": total_h,
        "layers": gli, "filament_mm": filament_mm, "filament_g": filament_g, "time_s": g.time_s,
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
    kind = "series" if p.get("series") else "cyl"
    return f"PA_tower_{kind}_{float(p['pa_start']):g}-{float(p['pa_end']):g}_step{float(p['pa_step']):g}_{stamp}.gcode"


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
html,body{height:100%;margin:0;overflow:hidden}
body{font-family:sans-serif;font-size:13px;background:var(--orca-bg,#fff);color:var(--orca-fg,#222)}
#wrap{box-sizing:border-box;height:100%;display:flex;flex-direction:column;padding:10px 12px}
#form{flex:1 1 auto;overflow-y:auto;min-height:0;padding-right:2px}
#foot{flex:0 0 auto;border-top:1px solid #9994;padding-top:6px}
#adv{display:none}
#ser{display:none;margin:0 0 4px 6px}
#ser .row{margin:2px 0}
.sv{font-size:11.5px;opacity:.8;white-space:nowrap}
.seq{font-size:11.5px;opacity:.75;margin:2px 0 3px}
input:disabled{opacity:.6}
fieldset{border:1px solid #9994;border-radius:6px;margin:0 0 8px;padding:2px 10px 5px}
legend{padding:0 4px;opacity:.8}
.row{display:flex;align-items:center;justify-content:space-between;margin:3px 0}
.row input[type=text]{width:120px;padding:2px 5px}
.hlp{display:inline-block;width:15px;height:15px;margin-left:6px;border-radius:50%;background:#8888;color:#fff;
  font-size:11px;font-weight:bold;line-height:15px;text-align:center;cursor:help;position:relative;vertical-align:middle}
.hlp .tip{display:none;position:absolute;left:-8px;top:19px;width:300px;padding:6px 8px;z-index:9;text-align:left;
  font-weight:normal;font-size:11.5px;line-height:1.4;border:1px solid #9998;border-radius:4px;
  background:var(--orca-bg,#fff);color:var(--orca-fg,#222);box-shadow:0 2px 8px #0004}
.hlp:hover .tip,.hlp.on .tip{display:block}
.tip .warn{color:#d35400}
.tip table{border-collapse:collapse;margin:4px 0}
.tip td,.tip th{padding:1px 8px 1px 0;text-align:left;font-weight:normal}
.tip th{opacity:.7}
.tip tr.cur td{font-weight:bold}
label.r{margin-right:14px}
#info{font-size:12px;opacity:.85;margin:0 0 6px;min-height:64px}
#info .warn{color:#d35400}
#howto{font-size:11.5px;opacity:.75;margin:0 0 8px;line-height:1.35}
.btns{text-align:right}
button{padding:5px 18px;margin-left:8px}
button.ok{background:var(--orca-accent,#009688);color:#fff;border:0;border-radius:4px}
.top{display:flex;align-items:center;justify-content:flex-end;gap:6px;margin:0 0 4px}
</style></head><body><div id="wrap"><div id="form">
<div class="top"><span data-t="d_lang"></span><select id="lang"></select></div>
<fieldset><legend data-t="d_extruder"></legend>
<label class="r"><input type="radio" name="ext" value="direct" checked> <span data-t="d_direct"></span></label>
<label class="r"><input type="radio" name="ext" value="bowden"> <span data-t="d_bowden"></span></label></fieldset>
<fieldset><legend data-t="d_settings"></legend>
<div class="row"><span><span data-t="d_series"></span><span class="hlp">?<span class="tip" id="tip_ser"></span></span></span><input type="checkbox" id="series"></div>
<div id="ser"><div class="seq" data-t="d_seq"></div>
<div class="row"><span><span data-t="d_fmin"></span><span class="hlp">?<span class="tip" id="tip_fmin"></span></span></span><input type="text" id="flow_min"></div>
<div class="row"><span><span data-t="d_fmax"></span><span class="hlp">?<span class="tip" id="tip_fmax"></span></span></span><input type="text" id="flow_max"></div></div>
<div class="row"><span><span data-t="d_pa_start"></span><span class="hlp">?<span class="tip" id="tip_pa_start"></span></span></span><input type="text" id="pa_start"></div>
<div class="row"><span><span data-t="d_pa_end"></span><span class="hlp">?<span class="tip" id="tip_pa_end"></span></span></span><input type="text" id="pa_end"></div>
<div class="row"><span data-t="d_pa_step"></span><input type="text" id="pa_step"></div>
<div class="row"><span data-t="d_print_values"></span><input type="checkbox" id="print_values" checked></div>
<div class="row"><span><span data-t="d_accel"></span><span class="hlp">?<span class="tip" id="tip_accel"></span></span></span><input type="text" id="accel"></div>
<div class="row"><span><span data-t="d_speed"></span><span class="hlp">?<span class="tip" id="tip_speed"></span></span></span><input type="text" id="speed"></div></fieldset>
<fieldset><legend data-t="d_tower"></legend>
<div class="row"><span data-t="d_diameter"></span><input type="text" id="diameter"></div>
<div class="row"><span data-t="d_layer"></span><input type="text" id="layer_height"></div>
<div class="row"><span data-t="d_advanced"></span><input type="checkbox" id="advanced"></div>
<div id="adv">
<div class="row"><span data-t="d_band_height"></span><input type="text" id="band_height"></div>
<div class="row"><span data-t="d_walls"></span><input type="text" id="wall_loops"></div>
<div class="row"><span data-t="d_skirt_d"></span><input type="text" id="skirt_diameter"></div>
<div class="row"><span data-t="d_skirt_l"></span><input type="text" id="base_layers"></div></div></fieldset>
<div class="row"><span data-t="d_purge"></span><input type="checkbox" id="purge_line"></div>
<div class="row"><span data-t="d_open_after"></span><input type="checkbox" id="open_after" checked></div>
<div class="row"><span data-t="d_send"></span><input type="checkbox" id="send_to_printer" __SENDOFF__></div>
<div class="row"><span>&nbsp;&nbsp;<span data-t="d_start_print"></span></span><input type="checkbox" id="start_print" __SENDOFF__></div>
</div><div id="foot">
<div id="info"></div>
<div id="howto" data-t="howto"></div>
<div class="btns"><button onclick="cancel()" data-t="d_cancel"></button><button class="ok" onclick="ok()">OK</button></div>
</div></div>
<script>
const D = __DEFAULTS__, EXT = __EXTDEF__, MAXH = __MAXH__, LIM = __LIMITS__, SER = __SERIES__, ROD = __ROD__;
const NICE = __NICE__, BED = __BED__, CLR = __CLR__, TXH = __TXH__, TABH = __TABH__;
const I18N = __I18N__, NAMES = __LANGNAMES__, HOST = __HOST__;
let LANG = __LANG__;
function t(k, o){
  let s = (I18N[LANG] || I18N.en)[k] || I18N.en[k] || k;
  return o ? s.replace(/\{(\w+)\}/g, (m, n) => (n in o ? o[n] : m)) : s;
}
function applyLang(){
  document.querySelectorAll("[data-t]").forEach(el => el.textContent = t(el.dataset.t, {host: HOST || t("host_none")}));
  document.documentElement.lang = LANG; document.title = t("title"); lockFields(); paHelp(); saHelp(); info();
}
const sel = document.getElementById("lang");
Object.keys(NAMES).forEach(c => { const o = document.createElement("option"); o.value = c; o.textContent = NAMES[c]; sel.appendChild(o); });
sel.value = LANG; sel.onchange = () => { LANG = sel.value; applyLang(); };
const ids = ["pa_start","pa_end","pa_step","accel","speed","diameter","band_height","wall_loops","layer_height","skirt_diameter","base_layers","flow_min","flow_max"];
const num = id => parseFloat(String(document.getElementById(id).value).replace(",", "."));
function fill(){ ids.forEach(i => document.getElementById(i).value = String(D[i]).replace(".", ",")); }
const serOn = () => document.getElementById("series").checked;
function lockFields(){
  // series: speed / acceleration from the presets, diameter auto - shown, not editable
  const on = serOn();
  ["speed","accel"].forEach(i => { const el=document.getElementById(i);
    if(on){ el.disabled=true; el.value = t("d_profile"); }
    else if(el.disabled){ el.disabled=false; el.value=String(D[i]).replace(".", ","); } });
}
// recommended PA ranges to test, [start, end] for a direct drive and a Bowden extruder; the row of the selected
// filament is shown in bold
const PAREC = [["PLA", /PLA/, [0, 0.06], [0, 0.8]], ["PETG", /PET/, [0.02, 0.1], [0.2, 1.0]],
               ["ABS / ASA", /ABS|ASA/, [0, 0.06], [0, 0.8]], ["TPU", /TPU|TPE|FLEX/, [0.05, 0.3], null],
               ["Nylon (PA)", /^PA|NYLON|PPA/, [0, 0.08], [0.2, 1.0]]];
function paHelp(){
  const ft=String(SER.fil.type||"").toUpperCase(), cur=PAREC.find(r => r[1].test(ft));
  const f=r => r ? String(r[0]).replace(".", ",")+" – "+String(r[1]).replace(".", ",") : "—";
  let tb="<table><tr><th>"+t("d_h_mat")+"</th><th>"+t("d_direct")+"</th><th>"+t("d_bowden")+"</th></tr>";
  PAREC.forEach(r => { tb+="<tr"+(r===cur?' class="cur"':"")+"><td>"+r[0]+"</td><td>"+f(r[2])+"</td><td>"+f(r[3])+"</td></tr>"; });
  tb+="</table>"+t("d_h_pa_note");
  document.getElementById("tip_pa_start").innerHTML=t("d_h_pa_start")+tb;
  document.getElementById("tip_pa_end").innerHTML=t("d_h_pa_end")+tb;
}
function saHelp(){
  // the ? of speed / acceleration: where to look in the process preset, and its values role by role
  const note="<br>"+t("d_h_sa_ser");
  const tb=(u, f) => "<table>"+SER.roles.map(r => "<tr"+(r.k==="outer"?' class="cur"':"")+"><td>"+t("d_role_"+r.k)+
    "</td><td>"+f(r)+" "+u+"</td></tr>").join("")+"</table>";
  document.getElementById("tip_accel").innerHTML=t("d_h_acc")+tb("mm/s²", r => r.a)+(serOn()?note:"");
  document.getElementById("tip_speed").innerHTML=t("d_h_spd")+tb("mm/s", r => r.v)+(serOn()?note:"");
}
function serHelp(lh){
  // the ? help of the min / max flow: recommended values from the roles of the process preset
  const ar=w => (w-lh)*lh+Math.PI*lh*lh/4, cap=SER.fmax||Infinity;
  const rs=SER.roles.map(r => ({k:r.k, v:r.v, a:r.a, q:Math.min(r.v*ar(r.w), cap)}));
  const lo=rs.reduce((x,y) => y.q<x.q?y:x), hi=rs.reduce((x,y) => y.q>x.q?y:x);
  // the filament: its type changes the advice (flexible: low flows, fibre-filled: abrasive)
  const ft=String(SER.fil.type||"").toUpperCase(), flex=/TPU|TPE|FLEX/.test(ft), fiber=/CF|GF|CARBON|GLASS/.test(ft);
  let fil="<br><br>"+t("d_h_fil", {type: SER.fil.type||"?", name: SER.fil.name||"?", f: SER.fmax||"?"});
  if(flex) fil+="<br>"+t("d_h_flex");
  if(fiber){ fil+="<br>"+t("d_h_fiber");
    if(!/HARDEN|CARBIDE|RUBY|DIAMOND/i.test(SER.fil.nozzle||"")) fil+=" "+t("d_h_noz", {n: SER.fil.nozzle||"?"}); }
  const rec=Math.min(3, Math.max(flex ? 0.5 : 1, Math.round(lo.q*0.3*2)/2));
  document.getElementById("tip_fmin").innerHTML=t("d_h_fmin", {rec: rec, role: t("d_role_"+lo.k), v: lo.v,
    q: lo.q.toFixed(1), a: SER.acc[0]})+fil;
  let qcap=SER.fmax||SER.vmax*ar(LIM.w), why=t("d_h_wfil");
  if(LIM.spd>0 && LIM.spd*ar(LIM.w)<qcap){ qcap=LIM.spd*ar(LIM.w); why=t("d_h_wspd", {v: LIM.spd}); }
  const r2=hi.q>=0.9*qcap ? t("d_h_rec0", {cap: qcap.toFixed(1)}) : t("d_h_recq", {q: Math.ceil(hi.q)});
  document.getElementById("tip_fmax").innerHTML=t("d_h_fmax", {rec: r2, role: t("d_role_"+hi.k), v: hi.v,
    q: hi.q.toFixed(1), cap: qcap.toFixed(1), why: why, a: SER.acc[1]})+fil;
}
function serSpecs(lh){
  // = series_specs in the plugin: 2 x 2 grid, the min and the max flow at the lowest and the highest acceleration
  const area=(LIM.w-lh)*lh+Math.PI*lh*lh/4;
  let qhi=num("flow_max")||SER.fmax||SER.vmax*area;
  if(LIM.spd>0) qhi=Math.min(qhi, LIM.spd*area);
  const qlo=num("flow_min")>0 ? num("flow_min") : D.flow_min;
  if(!(qlo<qhi-1e-6)) return {err: qhi};
  const accs=[...new Set(SER.acc.map(a => LIM.acc>0 && a>LIM.acc ? LIM.acc : a))].sort((x,y) => x-y), out=[];
  for(const a of accs) for(const q of [qlo, qhi]){
    let v=Math.floor(q/area*10+1e-6)/10;
    if(LIM.spd>0 && v>LIM.spd) v=LIM.spd;
    out.push({v:v, a:a, q:v*area}); }
  return {towers: out};
}
function fitStep(){
  // towers of a series (all but the last) must stay below the clearance height to rod: a bigger PA step if needed
  const s=num("pa_start"), e=num("pa_end"), st=num("pa_step"), bh=num("band_height"), lh=num("layer_height");
  if(!(ROD>0) || !(st>0) || !(e>s) || !(bh>0) || !(lh>0)) return;
  const bandh=Math.max(1,Math.round(bh/lh))*lh, base=Math.max(1,num("base_layers"))*lh;
  const nmax=Math.floor((ROD-base)/bandh+1e-9);
  if(nmax<2 || Math.floor((e-s)/st+1e-9)+1<=nmax) return;
  const need=(e-s)/(nmax-1);
  const ns=NICE.find(x => x>=need-1e-9 && Math.floor((e-s)/x+1e-9)+1<=nmax);
  if(ns) document.getElementById("pa_step").value=String(ns).replace(".", ",");
}
function decs(x){ const m=x.toFixed(6).replace(/0+$/,"").split("."); return m.length>1?m[1].length:0; }
function textLen(str, h){   // = text_strokes(...)[1]
  const u=h/2, gap=u*0.6; let x=0;
  for(const ch of str) x += ch==="." ? 0.45*u : (ch===" " ? u : (ch==="," ? 0.75*u : u+gap));
  return Math.max(0, x-gap);
}
function footprint(cx, cy, rs, tw, th){
  const pts=[];
  for(let k=0;k<90;k++) pts.push([cx+rs*Math.cos(2*Math.PI*k/90), cy+rs*Math.sin(2*Math.PI*k/90)]);
  if(th>0){ const yb=cy-rs-th;
    for(let k=0;k<=20;k++) pts.push([cx-tw/2+tw*k/20, yb]);
    for(let k=0;k<=10;k++){ const y=yb+(rs*0.5+th)*k/10; pts.push([cx-tw/2,y],[cx+tw/2,y]); } }
  return pts;
}
function seriesFit(Ds, n, labels){
  // = tower_geom + series_layout in the plugin: true when the towers fit on the bed clear of the print head
  const pv=document.getElementById("print_values").checked, sk=num("skirt_diameter")||0, tabh=pv?TABH:0;
  const sizes=Ds.map(([D, tabtxt]) => { const R=D/2, r0=Math.min(Math.max(R+2, TXH*n/(0.75*2*Math.PI)), R+12);
    const th=Math.min(TXH, 0.75*2*Math.PI*r0/n), longest=Math.max(...labels.map(l => textLen(l, th)));
    const Rs=Math.ceil((sk/2 || (pv ? r0+longest+3 : R+5))-1e-9);
    return [R, Rs, Math.min(Math.max(textLen(tabtxt, th)+4, 20), 2*(Rs-2))]; });
  if(sizes.length<2) return true;
  const rs=Math.max(...sizes.map(z => z[1])), mg=document.getElementById("purge_line").checked?8:2;
  const xl=BED[0]+2+rs, xr=BED[2]-2-rs, yf=BED[1]+mg+tabh+rs, yb=BED[3]-2-rs;
  if(xr<xl || yb<yf) return false;
  const C=[[xl,yf],[xr,yf],[xl,yb],[xr,yb]], k=sizes.length;
  let best=-1e9;
    const perms=(arr)=>arr.length<=1?[arr]:arr.flatMap((a,i)=>perms(arr.slice(0,i).concat(arr.slice(i+1))).map(p=>[a,...p]));
  const combos=[]; for(let m=0;m<16;m++){ const c=[0,1,2,3].filter(i=>m>>i&1); if(c.length===k) combos.push(c); }
  // bases of all towers first (layer by layer), then the towers by object: wall to wall clearance, bases apart
  for(const c of combos) for(const p of perms(c)){
    const pos=p.map(i=>C[i]); let m=1e9, ok=true;
    pos.forEach(([cx,cy],i) => { const pts=footprint(cx, cy, sizes[i][1], sizes[i][2], tabh);
      pos.forEach(([jx,jy],j) => { if(i===j) return;
        if(Math.min(...pts.map(([px,py]) => Math.hypot(px-jx, py-jy))) < sizes[j][1]+1) ok=false;
        if(j<i) m=Math.min(m, Math.hypot(cx-jx, cy-jy)-sizes[i][0]-sizes[j][0]); }); });
    if(ok) best=Math.max(best, m); }
  return best >= CLR-1e-6;
}
function info(){
  const s=num("pa_start"), e=num("pa_end"), st=num("pa_step"), bh=num("band_height"), lh=num("layer_height");
  const el=document.getElementById("info");
  if(!(st>0) || !(e>=s) || !(bh>0) || !(lh>0)){ el.innerHTML='<span class="warn">'+t("d_check")+'</span>'; return; }
  const n=Math.floor((e-s)/st+1e-9)+1, h=n*Math.max(1,Math.round(bh/lh))*lh;
  const c5=x=>Math.ceil(x/5-1e-9)*5;
  { const tw=serSpecs(lh).towers, x=a => (Math.max(...a)/Math.min(...a)).toFixed(1);   // the ? of the series
    document.getElementById("tip_ser").innerHTML=t("d_h_ser", tw ? {fr: x(tw.map(r => r.q)), ar: x(tw.map(r => r.a))}
                                                                 : {fr: "?", ar: "?"}); }
  if(serOn()){
    serHelp(lh);
    const sp=serSpecs(lh), ks=sp.towers||[], ds=c5(h/__SR__), base=Math.max(1,num("base_layers"))*lh;
    let tx=t("d_info1", {n: n, h: h.toFixed(1)})+"<br>"+t("d_ser_info", {k: ks.length, h: (h+base).toFixed(1)});
    const Ds=[], dec=Math.max(decs(st), decs(s)), labels=[];
    for(let i=0;i<n;i++) labels.push((s+i*st).toFixed(dec));
    ks.forEach((r, i) => {
      const dm=c5(Math.max(__MIND__, __CM__*2*r.v*r.v/r.a, (r.v*r.v/r.a)/(1-__CS__)/Math.PI));
      const dd=Math.max(num("diameter")||0, dm, ds);   // the set diameter is a common minimum
      Ds.push([dd, "P___,F"+r.q.toFixed(2)+",A"+r.a]);   // = tab_lines()
      tx+="<br>"+t("d_tower_i", {i: i+1})+": S"+r.v+" A"+r.a+" F"+r.q.toFixed(2)+" Ø"+dd; });
    if(sp.err!==undefined) tx+='<br><span class="warn">'+t("d_err_flow", {q: sp.err.toFixed(1)})+'</span>';
    else if(!seriesFit(Ds, n, labels)) tx+='<br><span class="warn">'+t("err_series_fit", {n: ks.length, r: CLR})+'</span>';
    if(ks.length>1 && ROD>0 && h+base>ROD+1e-6) tx+='<br><span class="warn">'+t("d_rod", {m: ROD})+'</span>';
    el.innerHTML=tx; return;
  }
  const v0=num("speed"), a0=num("accel"), d=num("diameter");
  const area=(LIM.w-lh)*lh+Math.PI*lh*lh/4;
  let v=v0, a=a0, lim=[];
  const vcaps=[];
  if(LIM.spd>0) vcaps.push([LIM.spd, t("d_cap_spd", {v: LIM.spd})]);
  vcaps.sort((x,y)=>x[0]-y[0]); if(vcaps.length && v>vcaps[0][0]+1e-6){ v=Math.round(vcaps[0][0]*10)/10; lim.push(t("d_lim_spd", {a: v0, b: v, why: vcaps[0][1]})); }
  if(LIM.acc>0 && a>LIM.acc){ a=LIM.acc; lim.push(t("d_lim_acc", {a: a0, b: a})); }
  const dm=(v>0&&a>0)?c5(Math.max(__MIND__, __CM__*2*v*v/a, (v*v/a)/(1-__CS__)/Math.PI)):0, ds=c5(n*Math.max(1,Math.round(bh/lh))*lh/__SR__);
  let tx=t("d_info1", {n: n, h: h.toFixed(1)})+"<br>"+
         t("d_info2", {d: d>0?d:Math.max(dm,ds), r: (v*v/a).toFixed(1), dm: dm, ds: ds});
  const q=v*area;
  tx+="<br>"+t("d_info3", {v: v, a: a, w: LIM.w, lh: lh, q: q.toFixed(2)});
  if(lim.length) tx+='<br><span class="warn">'+t("d_plimit", {list: lim.join("; ")})+'</span>';
  if(d>0 && d<dm) tx+='<br><span class="warn">'+t("d_small")+'</span>';
  if(MAXH && h>MAXH) tx+='<br><span class="warn">'+t("d_tall", {m: MAXH})+'</span>';
  el.innerHTML=tx;
}
document.querySelectorAll('input[name=ext]').forEach(r => r.onchange = () => {
  const d=EXT[r.value]; ["pa_start","pa_end","pa_step"].forEach((k,i)=>document.getElementById(k).value=String(d[i]).replace(".",",")); info(); });
ids.forEach(i => document.getElementById(i).oninput = info);
document.getElementById("print_values").onchange = info;
document.getElementById("purge_line").onchange = info;
// the help also opens by a click on its ?; a click anywhere else closes it
document.addEventListener("click", e => { const h=e.target.closest ? e.target.closest(".hlp") : null;
  document.querySelectorAll(".hlp.on").forEach(x => { if(x!==h) x.classList.remove("on"); });
  if(h && !e.target.closest(".tip")) h.classList.toggle("on"); });
document.getElementById("series").onchange = e => {
  document.getElementById("ser").style.display = e.target.checked ? "block" : "none";
  lockFields(); saHelp(); if(e.target.checked) fitStep(); info();
};
const ADV = ["band_height","wall_loops","skirt_diameter","base_layers"];
document.getElementById("advanced").onchange = e => {
  document.getElementById("adv").style.display = e.target.checked ? "block" : "none";
  if(!e.target.checked){ ADV.forEach(i => document.getElementById(i).value = String(D[i]).replace(".", ",")); info(); }
};
function ok(){
  const r={extruder:document.querySelector('input[name=ext]:checked').value,
           print_values:document.getElementById("print_values").checked,
           open_after:document.getElementById("open_after").checked,
           purge_line:document.getElementById("purge_line").checked,
           send_to_printer:document.getElementById("send_to_printer").checked,
           start_print:document.getElementById("send_to_printer").checked && document.getElementById("start_print").checked,
           series:serOn(),
           lang:LANG};
  if(r.series){ const sp=serSpecs(num("layer_height")); if(sp.err!==undefined){ alert(t("d_err_flow", {q: sp.err.toFixed(1)})); return; } }
  for(const i of ids){ if(document.getElementById(i).disabled){ r[i]=D[i]; continue; }
    const v=num(i); if(isNaN(v)){ alert(t("d_bad", {id: i})); return; } r[i]=v; }
  window.orca.submit(r);
}
function cancel(){ if(window.orca && window.orca.close) window.orca.close(); else if(window.orca) window.orca.submit(null); }
fill(); applyLang();
</script></body></html>"""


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
        return T("host_none")
    return url.split("://", 1)[1]


def moonraker_upload(cfg: Cfg, path, start_print, timeout=120):
    """POST the file to Moonraker /server/files/upload (root gcodes); with start_print it starts printing.
    Returns the server's reply text. Raises on HTTP / network errors."""
    import urllib.request
    import uuid
    base = printer_base_url(cfg)
    if not base:
        raise ValueError(T("err_host"))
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
                                         "base_layers", "flow_min", "flow_max")}
    d["layer_height"] = cfg.f("layer_height", 0) or d["layer_height"]   # from the process preset
    return (DIALOG_HTML.replace("__DEFAULTS__", json.dumps(d))
            .replace("__EXTDEF__", json.dumps(EXTRUDER_DEFAULTS))
            .replace("__MAXH__", json.dumps(cfg.f("printable_height", 0)))
            .replace("__LIMITS__", json.dumps(dialog_limits(cfg)))
            .replace("__SERIES__", json.dumps(series_bounds(cfg)))
            .replace("__ROD__", json.dumps(cfg.f("extruder_clearance_height_to_rod", 0)))
            .replace("__NICE__", json.dumps(NICE_STEPS))
            .replace("__BED__", json.dumps(cfg.bed_area()))
            .replace("__CLR__", json.dumps(cfg.f("extruder_clearance_radius", 0)))
            .replace("__TXH__", json.dumps(DEFAULT_PARAMS["text_height"]))
            .replace("__TABH__", json.dumps(tab_height(DEFAULT_PARAMS["text_height"])))
            .replace("__I18N__", json.dumps(dialog_texts(), ensure_ascii=False))
            .replace("__LANGNAMES__", json.dumps(LANG_NAMES, ensure_ascii=False))
            .replace("__LANG__", json.dumps(_LANG))
            .replace("__HOST__", json.dumps(printer_host_label(cfg) if printer_base_url(cfg) else "", ensure_ascii=False))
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
    p["series"] = bool(p["series"])
    p["flow_min"] = float(p["flow_min"])
    p["flow_max"] = float(p["flow_max"])
    p["lang"] = lang_code((res or {}).get("lang")) or ""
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


def _cstyle(args):
    """Slic3r's escape_strings_cstyle: ';'-joined, quoted with \\ escapes when needed."""
    out = []
    for s in args:
        if any(c in s for c in ' \t;\\"\r\n'):
            s = '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n") + '"'
        out.append(s)
    return ";".join(out)


def _copydata_to_own_window(path):
    """Windows, inside OrcaSlicer: hand the file to our own main window with the WM_COPYDATA message that a second
    OrcaSlicer instance would send. OrcaSlicer 2.5.3 does not set the Instance_Hash window properties the second
    instance looks for, so that hand-over never arrives; the receiving handler itself accepts the message from any
    sender. Returns True when the main window took the message."""
    import ctypes
    from ctypes import wintypes as w
    u = ctypes.windll.user32
    pid, found = os.getpid(), []
    proto = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def cb(h, _l):
        p = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h) and not u.GetWindow(h, 4):   # GW_OWNER: top-level frames only
            cn = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, cn, 64)
            t = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(h, t, 256)
            if cn.value == "wxWindowNR" and "OrcaSlicer" in t.value:
                found.append(h)
        return True

    u.EnumWindows(proto(cb), 0)
    if not found:
        return False

    class CDS(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_size_t), ("cbData", w.DWORD), ("lpData", ctypes.c_void_p)]

    buf = ctypes.create_unicode_buffer(_cstyle(["orca-slicer.exe", os.path.abspath(path)]))
    cds = CDS(1, ctypes.sizeof(buf), ctypes.cast(buf, ctypes.c_void_p))
    res = ctypes.c_size_t()
    ok = u.SendMessageTimeoutW(w.HWND(found[0]), 0x004A, 0, ctypes.byref(cds), 0x0002, 5000, ctypes.byref(res))
    return bool(ok)


def open_in_orca(path):
    """Open the G-code file in OrcaSlicer's preview. Returns an error text or None."""
    import subprocess
    if os.name == "nt" and orca is not None:
        try:
            if _copydata_to_own_window(path):
                _run_log("open_in_orca: WM_COPYDATA to own main window")
                return None
        except Exception as e:
            _run_log(f"open_in_orca: WM_COPYDATA failed: {type(e).__name__}: {e}")
    exe = orca_executable()
    if not exe:
        return T("exe_missing")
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
        ensure_out_dir()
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
        _notify(T("prefix") + ": " + T("pa_restored", state=T("on" if value == "1" else "off")))
    except Exception as e:
        _run_log(f"restore PA failed: {type(e).__name__}: {e}")
        _notify(T("prefix") + ": " + T("pa_restore_fail", e=e), warning=True)


def _notify(text, warning=False, path=None):
    """Notification in OrcaSlicer's notification area; with a path: a link that opens it in a new Orca window."""
    try:
        ui = orca.host.ui
        lv = ui.NotificationLevel.WarningNotificationLevel if warning else ui.NotificationLevel.RegularNotificationLevel
        text = text.replace("→", "->").replace("²", "2").replace("³", "3")  # the notification font lacks them
        if path:
            try:
                ui.push_notification(lv, text, hyper_text=T("open_in_orca"), on_click=lambda: open_in_orca(path))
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
            orca.host.ui.message(f"{type(e).__name__}: {e}\n\n{tb[-1500:]}\n\n{T('log')}: {where}",
                                 title=PLUGIN_NAME, buttons="ok", icon="error")
        except Exception:
            pass

    def _open_window(html, title, on_submit, on_close):
        """orca.host.ui.create_window of OrcaSlicer 2.5.2 (show_dialog does not exist there).
        Keyword names differ between builds, so fall back to fewer keywords on TypeError."""
        ui = orca.host.ui
        style = getattr(ui, "WINDOW_MODAL", None)
        tries = [
            dict(html=html, title=title, width=480, height=860, style=style, on_submit=on_submit, on_close=on_close),
            dict(html=html, title=title, width=480, height=860, on_submit=on_submit, on_close=on_close),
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
                            return orca.ExecutionResult.success(T("dlg_already"))
                    except Exception:
                        pass
                _run_log("execute")
                set_lang(detect_lang())
                self._raw = read_host_config()
                cfg = Cfg(self._raw)
                self._win = _open_window(dialog_html(cfg), T("title"),
                                         self._on_submit, self._on_close)
                return orca.ExecutionResult.success(T("dlg_opened"))
            except Exception as e:
                _show_error(e)
                return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError, f"{type(e).__name__}: {e}")

        def _send(self, path, start_print):
            """Upload to the printer after an explicit Yes; nothing is sent without it."""
            cfg = Cfg(self._raw)
            host = printer_host_label(cfg)
            what = T("send_print" if start_print else "send_only")
            try:
                ans = orca.host.ui.message(f"{what[:1].upper() + what[1:]}?\n\n{T('file')}: {os.path.basename(path)}\n"
                                           f"{T('printer')}: {host}", title=PLUGIN_NAME, buttons="yes_no", icon="question")
            except Exception as e:
                _run_log(f"confirm failed: {type(e).__name__}: {e}")
                ans = "no"
            _run_log(f"send to {host} (print={start_print}): answer {ans!r}")
            if ans != "yes":
                _notify(T("prefix") + ": " + T("not_sent"))
                return
            try:
                reply = moonraker_upload(cfg, path, start_print)
                _run_log(f"upload ok: {reply[:300]}")
                _notify(T("prefix") + ": " + T("sent_print" if start_print else "sent", host=host))
            except Exception as e:
                _run_log(f"upload failed: {type(e).__name__}: {e}")
                _notify(T("prefix") + ": " + T("send_fail", host=host, e=e), warning=True)
                try:
                    orca.host.ui.message(T("send_fail_box", host=host, e=f"{type(e).__name__}: {e}"),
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
                if params.get("lang"):
                    set_lang(params["lang"])
                    save_lang(params["lang"])
                # PA off in the filament preset for the time of the test (OrcaSlicer's calibrations also edit
                # the presets without saving them); the previous value is restored from the notification link
                pa_note, pa_fail = "", False
                try:
                    before = disable_preset_pa()
                    if self._pa_before is None:
                        self._pa_before = before
                    self._raw = read_host_config()
                    _run_log(f"enable_pressure_advance {before} -> 0 (to restore: {self._pa_before})")
                    pa_note, pa_fail = T("pa_off"), False
                except Exception as e:
                    _run_log(f"disable PA failed: {type(e).__name__}: {e}")
                    pa_note, pa_fail = T("pa_off_fail", e=e), True
                text, info = generate(params, self._raw)
                ensure_out_dir()
                path = os.path.join(OUT_DIR, output_name(params))
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
                _run_log(f"written {path} ({info['bands']} bands, D{info['diameter']:g}, H{info['tower_height']:.1f})")
                if info["series"]:
                    summary = T("prefix") + ": " + T("summary_series", k=len(info["towers"]), bands=info["bands"],
                                                      bh=f"{info['band_height']:g}", h=f"{info['tower_height']:.1f}",
                                                      g=f"{info['filament_g']:.0f}")
                else:
                    summary = T("prefix") + ": " + T("summary", bands=info["bands"], bh=f"{info['band_height']:g}",
                                                      v=f"{info['speed']:g}", a=f"{info['accel']:g}",
                                                      q=f"{info['flow']:.1f}", d=f"{info['diameter']:g}",
                                                      h=f"{info['tower_height']:.1f}", g=f"{info['filament_g']:.0f}")
                opened = None
                if params["open_after"]:
                    err = open_in_orca(path)
                    _run_log(f"open_in_orca: {err or 'ok'}")
                    opened = err is None
                    if err:
                        summary += ". " + T("open_fail", e=err)
                _notify(summary + f". {T('file')}: {os.path.basename(path)}",
                        warning=bool(info["warnings"]) or opened is False, path=path)
                if self._pa_before not in (None, "0"):
                    restore_value = self._pa_before

                    def _restore():
                        restore_preset_pa(restore_value)
                        self._pa_before = None
                    try:
                        orca.host.ui.push_notification(orca.host.ui.NotificationLevel.RegularNotificationLevel,
                                                       T("prefix") + ": " + pa_note, hyper_text=T("restore_pa"),
                                                       on_click=_restore)
                    except TypeError:
                        _notify(T("prefix") + ": " + pa_note + " " + T("restore_manual"))
                elif pa_note:
                    _notify(T("prefix") + ": " + pa_note, warning=pa_fail)
                for wtxt in info["warnings"]:
                    _notify(T("prefix") + ": " + wtxt, warning=True)
                msg = (T("saved", path=path) + f"\n\n{summary}\n\n" + T("passed" if opened else "open_manual") + "\n")
                if pa_note:
                    msg += "\n" + pa_note + (" " + T("restore_hint") + "\n" if self._pa_before not in (None, "0") else "\n")
                msg += "\n" + T("howto") + "\n"
                if info["series"]:
                    msg += "\n" + T("adaptive_series") + "\n" + "\n".join(
                        f"  {t['name']} (S{t['speed']:g}): <PA>,{t['q']:.2f},{t['accel']:g}" for t in info["towers"]) + "\n"
                else:
                    msg += "\n" + T("adaptive", line=info["adaptive_line"]) + "\n"
                if info["warnings"]:
                    msg += "\n" + T("attention") + ":\n- " + "\n- ".join(info["warnings"])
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
                _notify(T("prefix") + ": " + str(e), warning=True)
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
            out = [OUT_DIR.replace("\\", "/"), OUT_DIR.replace("\\", "/") + "/*"]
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
    for a in [a for a in args if a.startswith("lang=")]:
        set_lang(a.split("=", 1)[1])
        args.remove(a)
    if args and args[0] == "--dialog":
        out = args[1] if len(args) > 1 else "dialog.html"
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(dialog_html(Cfg({})).replace("window.orca.submit(r);", "alert(JSON.stringify(r));"))
        print("dialog:", out, "lang:", _LANG)
    elif args and args[0] == "--test":
        out = args[1] if len(args) > 1 else "pa_tower_test.gcode"
        params = dict(DEFAULT_PARAMS)
        for a in args[2:]:
            if "=" in a:
                k, v = a.split("=", 1)
                d0 = DEFAULT_PARAMS[k]
                params[k] = (v == "1" if isinstance(d0, bool) else v if isinstance(d0, str) else type(d0)(float(v)))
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
        for t in info["towers"]:
            print(f"tower {t['key'] or '-'}: S{t['speed']:g} A{t['accel']:g} w{t['w']:g} F{t['q']:.2f} D{t['D']:g} "
                  f"at {t['cx']:.1f},{t['cy']:.1f}")
        for band, ang, r in ([] if info["series"] else seam_check(text, info)[:4] + seam_check(text, info)[-2:]):
            print(f"  {band}  seam angle {ang:.2f}  r {r:.3f}")
