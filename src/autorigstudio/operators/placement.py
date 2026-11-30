
import bpy
import gpu
import blf
import math
import os

from mathutils import Vector
from bpy_extras.view3d_utils import (
    location_3d_to_region_2d,
    region_2d_to_location_3d,
)
from gpu_extras.batch import batch_for_shader


_ACTIVE_PLACEMENT = None


class AUTORIGSTUDIO_OT_PreparePlacement(bpy.types.Operator):
    bl_idname = "autorigstudio.prepare_placement"
    bl_label = "Placer les repères"

    COLOR_CENTER = (1.0, 0.65, 0.05, 1.0)
    COLOR_LEFT = (0.15, 0.55, 1.0, 1.0)
    COLOR_RIGHT = (1.0, 0.35, 0.15, 1.0)
    COLOR_TEXT = (1.0, 1.0, 1.0, 1.0)

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == "EMPTY"
            and obj.select_get()
            and (
                obj.get("autorigstudio_character", False)
                or obj.name.startswith("AutoRig_Character")
            )
        )

    def invoke(self, context, event):
        global _ACTIVE_PLACEMENT

        if not self.poll(context):
            self.report({"ERROR"}, "Sélectionne la racine du personnage.")
            return {"CANCELLED"}

        # Nettoyage d'un éventuel ancien affichage.
        remove_saved_markers()

        self.root = context.active_object
        self.root.location = (0, 0, 0)

        meshes = [
            obj for obj in self.root.children_recursive
            if obj.type == "MESH"
        ]

        if not meshes:
            self.report({"ERROR"}, "Aucun mesh dans le personnage.")
            return {"CANCELLED"}

        self.corners = [
            obj.matrix_world @ Vector(corner)
            for obj in meshes
            for corner in obj.bound_box
        ]

        min_x = min(v.x for v in self.corners)
        max_x = max(v.x for v in self.corners)
        min_z = min(v.z for v in self.corners)
        max_z = max(v.z for v in self.corners)

        self.height = max_z - min_z
        self.half_width = max(abs(min_x), abs(max_x))
        self.min_z = min_z

        if self.height <= 0 or self.half_width <= 0:
            self.report({"ERROR"}, "Dimensions du personnage invalides.")
            return {"CANCELLED"}

        self.positions = {
            "Menton": (0.0, min_z + self.height * 0.92),
            "Pelvis": (0.0, min_z + self.height * 0.52),
        }

        self.area = context.area
        self.area.spaces.active.show_region_ui = False

        self.region = next(
            (r for r in self.area.regions if r.type == "WINDOW"),
            None
        )

        if self.region is None:
            self.area.spaces.active.show_region_ui = True
            self.report({"ERROR"}, "Vue 3D introuvable.")
            return {"CANCELLED"}

        self.rv3d = self.area.spaces.active.region_3d

        with context.temp_override(
            area=self.area,
            region=self.region
        ):
            bpy.ops.view3d.view_axis(type="FRONT")

        self.rv3d.view_perspective = "ORTHO"
        self.rv3d.view_location = (
            0,
            0,
            self.height * 0.50
        )
        self.rv3d.view_distance = max(
            self.height * 1.45,
            self.half_width * 3.5,
            1.5
        )

        self.dragging = None
        self._draw_handle = None
        self.timer = context.window_manager.event_timer_add(
            0.15,
            window=context.window
        )
        self.timer_owner = context.window_manager
        self.saved = False
        self.font_id = 0
        self.custom_font = False

        context.window_manager.modal_handler_add(self)
        self.area.tag_redraw()

        self.report({"INFO"}, "Préparation de la vue orthographique...")
        return {"RUNNING_MODAL"}

    def initialize_placement(self):
        global _ACTIVE_PLACEMENT

        bold_font_path = "C:/Windows/Fonts/arialbd.ttf"

        if os.path.exists(bold_font_path):
            try:
                self.font_id = blf.load(bold_font_path)
                self.custom_font = True
            except Exception:
                self.font_id = 0

        projected_x = []

        for corner in self.corners:
            point = self.screen_position(corner.x, corner.z)
            if point is not None:
                projected_x.append(point.x)

        if not projected_x:
            self.report(
                {"ERROR"},
                "Impossible de calculer la vue du personnage."
            )
            return False

        character_left = min(projected_x)
        character_right = max(projected_x)

        axis_point = self.screen_position(
            0,
            self.min_z + self.height * 0.50
        )

        if axis_point is None:
            self.report({"ERROR"}, "Impossible de calculer l'axe central.")
            return False

        axis_x = axis_point.x
        margin = 45

        ring_offset = max(
            axis_x - character_left,
            character_right - axis_x
        ) + margin

        left_ring_x = axis_x - ring_offset
        right_ring_x = axis_x + ring_offset

        joint_names = (
            "Épaule",
            "Coude",
            "Poignet",
            "Hanche",
            "Genou",
            "Cheville",
        )

        top_reference = self.screen_position(
            0,
            self.min_z + self.height * 0.78
        )

        bottom_reference = self.screen_position(
            0,
            self.min_z + self.height * 0.06
        )

        if top_reference is None or bottom_reference is None:
            self.report(
                {"ERROR"},
                "Impossible de calculer les lignes de repères."
            )
            return False

        top_y = top_reference.y
        bottom_y = bottom_reference.y

        row_spacing = (
            top_y - bottom_y
        ) / (len(joint_names) - 1)

        reference_depth = Vector((
            0.0,
            0.0,
            self.min_z + self.height * 0.50
        ))

        center_row_y = (top_y + bottom_y) / 2

        center_world = region_2d_to_location_3d(
            self.region,
            self.rv3d,
            Vector((right_ring_x, center_row_y)),
            reference_depth
        )

        ring_world_x = abs(center_world.x)

        self.label_positions = {}

        for index, name in enumerate(joint_names):
            row_y = top_y - index * row_spacing

            self.label_positions[name] = (
                left_ring_x - 20,
                row_y
            )

            world_position = region_2d_to_location_3d(
                self.region,
                self.rv3d,
                Vector((right_ring_x, row_y)),
                reference_depth
            )

            self.positions[name] = (
                ring_world_x,
                world_position.z
            )

        self._draw_handle = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_markers,
            (),
            "WINDOW",
            "POST_PIXEL"
        )

        _ACTIVE_PLACEMENT = self

        self.area.tag_redraw()
        self.report(
            {"INFO"},
            "Repères affichés. Déplace les anneaux avec la souris."
        )

        return True

    def screen_position(self, x, z):
        return location_3d_to_region_2d(
            self.region,
            self.rv3d,
            Vector((x, 0.0, z))
        )

    def draw_ring(self, shader, x, y, color):
        points = [
            (
                x + math.cos(i * 2 * math.pi / 48) * 13,
                y + math.sin(i * 2 * math.pi / 48) * 13
            )
            for i in range(49)
        ]

        batch = batch_for_shader(
            shader,
            "LINE_STRIP",
            {"pos": points}
        )
        shader.bind()
        shader.uniform_float("color", color)
        batch.draw(shader)

    def draw_text(self, x, y, label, color, align_right=False):
        blf.size(self.font_id, 18)

        width, text_height = blf.dimensions(
            self.font_id,
            label
        )

        if align_right:
            x -= width

        baseline_y = y - text_height / 2

        blf.position(
            self.font_id,
            x,
            baseline_y,
            0
        )

        blf.color(self.font_id, *color)
        blf.draw(self.font_id, label)

    def button_bounds(self):
        width = 230
        height = 42

        x = (self.region.width - width) / 2
        y = 24

        return (
            x,
            y,
            x + width,
            y + height
        )

    def draw_save_button(self, shader):
        x1, y1, x2, y2 = self.button_bounds()

        vertices = [
            (x1, y1),
            (x2, y1),
            (x2, y2),
            (x1, y1),
            (x2, y2),
            (x1, y2),
        ]

        batch = batch_for_shader(
            shader,
            "TRIS",
            {"pos": vertices}
        )

        shader.bind()
        shader.uniform_float("color", (0.12, 0.32, 0.20, 0.95))
        batch.draw(shader)

        label = "Enregistrer les repères"
        blf.size(self.font_id, 17)

        text_width, text_height = blf.dimensions(
            self.font_id,
            label
        )

        text_x = (x1 + x2 - text_width) / 2
        text_y = (y1 + y2 - text_height) / 2

        blf.position(self.font_id, text_x, text_y, 0)
        blf.color(self.font_id, 1.0, 1.0, 1.0, 1.0)
        blf.draw(self.font_id, label)

    def draw_markers(self):
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")

        gpu.state.blend_set("ALPHA")
        gpu.state.line_width_set(2.5)

        for name in ("Menton", "Pelvis"):
            x, z = self.positions[name]
            point = self.screen_position(x, z)

            if point is not None:
                self.draw_ring(
                    shader,
                    point.x,
                    point.y,
                    self.COLOR_CENTER
                )

                self.draw_text(
                    point.x + 17,
                    point.y,
                    name,
                    self.COLOR_TEXT
                )

        for name, (x, z) in self.positions.items():
            if name in {"Menton", "Pelvis"}:
                continue

            left_point = self.screen_position(-x, z)
            right_point = self.screen_position(x, z)

            if left_point is not None:
                self.draw_ring(
                    shader,
                    left_point.x,
                    left_point.y,
                    self.COLOR_RIGHT
                )

            if right_point is not None:
                self.draw_ring(
                    shader,
                    right_point.x,
                    right_point.y,
                    self.COLOR_LEFT
                )

            label = self.label_positions.get(name)

            if label is not None:
                self.draw_text(
                    label[0],
                    label[1],
                    name,
                    self.COLOR_TEXT,
                    align_right=True
                )

        if not self.saved:
            self.draw_save_button(shader)

        gpu.state.line_width_set(1.0)
        gpu.state.blend_set("NONE")

    def save_positions(self):
        # Enregistrement des coordonnées dans la racine du personnage.
        self.root["autorigstudio_landmarks"] = {
            name: [float(x), float(z)]
            for name, (x, z) in self.positions.items()
        }

        self.root["autorigstudio_landmarks_saved"] = True

        self.saved = True
        self.area.tag_redraw()

    def modal(self, context, event):
        if self._draw_handle is None:
            if event.type == "ESC":
                self.finish()
                return {"CANCELLED"}

            if event.type == "TIMER":
                if self.timer is not None:
                    self.timer_owner.event_timer_remove(self.timer)
                    self.timer = None

                if not self.initialize_placement():
                    self.finish()
                    return {"CANCELLED"}

            return {"RUNNING_MODAL"}

        if event.type == "ESC":
            self.finish()
            self.report({"INFO"}, "Placement annulé.")
            return {"CANCELLED"}

        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            mouse_x = event.mouse_region_x
            mouse_y = event.mouse_region_y

            # Le bouton d'enregistrement est prioritaire.
            x1, y1, x2, y2 = self.button_bounds()

            if (
                not self.saved
                and x1 <= mouse_x <= x2
                and y1 <= mouse_y <= y2
            ):
                self.save_positions()
                self.finish(keep_markers=True)

                self.report(
                    {"INFO"},
                    "Repères enregistrés."
                )
                return {"FINISHED"}

            nearest = 24
            self.dragging = None

            for name, (x, z) in self.positions.items():
                point = self.screen_position(x, z)

                if point is not None:
                    distance = math.hypot(
                        mouse_x - point.x,
                        mouse_y - point.y
                    )

                    if distance < nearest:
                        nearest = distance
                        self.dragging = (name, False)

                if name not in {"Menton", "Pelvis"}:
                    mirror = self.screen_position(-x, z)

                    if mirror is not None:
                        distance = math.hypot(
                            mouse_x - mirror.x,
                            mouse_y - mirror.y
                        )

                        if distance < nearest:
                            nearest = distance
                            self.dragging = (name, True)

            return {"RUNNING_MODAL"}

        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            self.dragging = None
            return {"RUNNING_MODAL"}

        if event.type == "MOUSEMOVE" and self.dragging:
            name, mirrored = self.dragging
            current_x, current_z = self.positions[name]

            reference_x = -current_x if mirrored else current_x

            location = region_2d_to_location_3d(
                self.region,
                self.rv3d,
                Vector((
                    event.mouse_region_x,
                    event.mouse_region_y
                )),
                Vector((reference_x, 0.0, current_z))
            )

            if name in {"Menton", "Pelvis"}:
                self.positions[name] = (0.0, location.z)
            else:
                self.positions[name] = (
                    abs(location.x),
                    location.z
                )

            self.area.tag_redraw()
            return {"RUNNING_MODAL"}

        return {"RUNNING_MODAL"}

    def finish(self, keep_markers=False):
        global _ACTIVE_PLACEMENT

        # Suppression du timer.
        if getattr(self, "timer", None) is not None:
            try:
                self.timer_owner.event_timer_remove(self.timer)
            except (ReferenceError, RuntimeError):
                pass
            self.timer = None

        # Suppression systématique du draw handler.
        if getattr(self, "_draw_handle", None) is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(
                    self._draw_handle,
                    "WINDOW"
                )
            except (ReferenceError, RuntimeError, ValueError):
                pass

            self._draw_handle = None

        # Libération de la police personnalisée.
        if getattr(self, "custom_font", False):
            try:
                blf.unload(self.font_id)
            except Exception:
                pass

            self.custom_font = False

        # Suppression de la référence vers l'opérateur.
        if _ACTIVE_PLACEMENT is self:
            _ACTIVE_PLACEMENT = None

        # Restauration du panneau latéral.
        try:
            if hasattr(self, "area") and self.area:
                self.area.spaces.active.show_region_ui = True
                self.area.tag_redraw()
        except (ReferenceError, RuntimeError):
            pass


def remove_saved_markers():
    """Supprime proprement un éventuel affichage temporaire."""
    global _ACTIVE_PLACEMENT

    placement = _ACTIVE_PLACEMENT

    if placement is None:
        return

    try:
        placement.finish()
    except (ReferenceError, RuntimeError):
        _ACTIVE_PLACEMENT = None


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_OT_PreparePlacement)


def unregister():
    remove_saved_markers()

    try:
        bpy.utils.unregister_class(AUTORIGSTUDIO_OT_PreparePlacement)
    except (RuntimeError, ReferenceError):
        pass
