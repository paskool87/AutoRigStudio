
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
        if not self.poll(context):
            self.report({"ERROR"}, "Sélectionne la racine du personnage.")
            return {"CANCELLED"}

        self.root = context.active_object
        self.root.location = (0, 0, 0)

        meshes = [
            obj for obj in self.root.children_recursive
            if obj.type == "MESH"
        ]

        if not meshes:
            self.report({"ERROR"}, "Aucun mesh dans le personnage.")
            return {"CANCELLED"}

        corners = [
            obj.matrix_world @ Vector(corner)
            for obj in meshes
            for corner in obj.bound_box
        ]

        min_x = min(v.x for v in corners)
        max_x = max(v.x for v in corners)
        min_z = min(v.z for v in corners)
        max_z = max(v.z for v in corners)

        height = max_z - min_z
        half_width = max(abs(min_x), abs(max_x))

        if height <= 0 or half_width <= 0:
            self.report({"ERROR"}, "Dimensions du personnage invalides.")
            return {"CANCELLED"}

        # Repères centraux.
        self.positions = {
            "Menton": (0.0, min_z + height * 0.92),
            "Pelvis": (0.0, min_z + height * 0.52),
        }

        area = context.area
        area.spaces.active.show_region_ui = False

        self.region = next(
            (r for r in area.regions if r.type == "WINDOW"),
            None
        )

        if self.region is None:
            return {"CANCELLED"}

        self.rv3d = area.spaces.active.region_3d

        with context.temp_override(area=area, region=self.region):
            bpy.ops.view3d.view_axis(type="FRONT")

        self.rv3d.view_perspective = "ORTHO"
        self.rv3d.view_location = (0, 0, height * 0.50)
        self.rv3d.view_distance = max(
            height * 1.45,
            half_width * 3.5,
            1.5
        )

        self.area = area
        self.dragging = None
        self._draw_handle = None

        # Police blanche en gras.
        self.font_id = 0
        self.custom_font = False

        bold_font_path = "C:/Windows/Fonts/arialbd.ttf"

        if os.path.exists(bold_font_path):
            try:
                self.font_id = blf.load(bold_font_path)
                self.custom_font = True
            except Exception:
                self.font_id = 0

        # Limites horizontales du personnage à l'écran.
        projected_x = []

        for corner in corners:
            point = self.screen_position(corner.x, corner.z)
            if point is not None:
                projected_x.append(point.x)

        if not projected_x:
            self.report({"ERROR"}, "Impossible de calculer la vue du personnage.")
            return {"CANCELLED"}

        character_left = min(projected_x)
        character_right = max(projected_x)

        axis_point = self.screen_position(
            0,
            min_z + height * 0.50
        )

        if axis_point is None:
            self.report({"ERROR"}, "Impossible de calculer l'axe central.")
            return {"CANCELLED"}

        axis_x = axis_point.x

        # Colonnes d'anneaux symétriques.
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

        # Définition des six lignes à l'écran.
        top_reference = self.screen_position(
            0,
            min_z + height * 0.78
        )

        bottom_reference = self.screen_position(
            0,
            min_z + height * 0.06
        )

        if top_reference is None or bottom_reference is None:
            self.report({"ERROR"}, "Impossible de calculer les lignes de repères.")
            return {"CANCELLED"}

        top_y = top_reference.y
        bottom_y = bottom_reference.y

        row_spacing = (
            top_y - bottom_y
        ) / (len(joint_names) - 1)

        # Profondeur du plan frontal du personnage.
        reference_depth = Vector((
            0.0,
            0.0,
            min_z + height * 0.50
        ))

        center_row_y = (top_y + bottom_y) / 2

        center_world = region_2d_to_location_3d(
            self.region,
            self.rv3d,
            Vector((right_ring_x, center_row_y)),
            reference_depth
        )

        # Coordonnée horizontale unique pour les six anneaux.
        ring_world_x = abs(center_world.x)

        self.label_positions = {}

        for index, name in enumerate(joint_names):

            # Coordonnée de référence commune au texte et à l'anneau.
            row_y = top_y - index * row_spacing

            # Position du nom sur cette ligne.
            self.label_positions[name] = (
                left_ring_x - 20,
                row_y
            )

            # Conversion de cette même ligne en position 3D.
            world_position = region_2d_to_location_3d(
                self.region,
                self.rv3d,
                Vector((right_ring_x, row_y)),
                reference_depth
            )

            # On conserve uniquement X et Z dans le plan frontal Y = 0.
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

        context.window_manager.modal_handler_add(self)
        area.tag_redraw()

        self.report({"INFO"}, "Placement actif. Échap pour terminer.")
        return {"RUNNING_MODAL"}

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

        batch = batch_for_shader(shader, "LINE_STRIP", {"pos": points})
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

        # Centre vertical du texte placé sur la ligne de référence.
        baseline_y = y - text_height / 2

        blf.position(
            self.font_id,
            x,
            baseline_y,
            0
        )

        blf.color(self.font_id, *color)
        blf.draw(self.font_id, label)

    def draw_markers(self):
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")

        gpu.state.blend_set("ALPHA")
        gpu.state.line_width_set(2.5)

        # Menton et Pelvis restent au centre.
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

        # Anneaux articulaires en miroir.
        for name, (x, z) in self.positions.items():
            if name in {"Menton", "Pelvis"}:
                continue

            left_point = self.screen_position(-x, z)
            right_point = self.screen_position(x, z)

            # Gauche de l'écran = droite anatomique.
            if left_point is not None:
                self.draw_ring(
                    shader,
                    left_point.x,
                    left_point.y,
                    self.COLOR_RIGHT
                )

            # Droite de l'écran = gauche anatomique.
            if right_point is not None:
                self.draw_ring(
                    shader,
                    right_point.x,
                    right_point.y,
                    self.COLOR_LEFT
                )

            # Une seule colonne de noms blancs en gras.
            label = self.label_positions.get(name)

            if label is not None:
                self.draw_text(
                    label[0],
                    label[1],
                    name,
                    self.COLOR_TEXT,
                    align_right=True
                )

        gpu.state.line_width_set(1.0)
        gpu.state.blend_set("NONE")

    def modal(self, context, event):
        if event.type == "ESC":
            self.finish()
            self.report({"INFO"}, "Placement terminé.")
            return {"FINISHED"}

        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            mouse_x = event.mouse_region_x
            mouse_y = event.mouse_region_y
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

    def finish(self):
        if self._draw_handle:
            bpy.types.SpaceView3D.draw_handler_remove(
                self._draw_handle,
                "WINDOW"
            )
            self._draw_handle = None

        if self.custom_font:
            try:
                blf.unload(self.font_id)
            except Exception:
                pass

        self.area.tag_redraw()


class AUTORIGSTUDIO_PT_Main(bpy.types.Panel):
    bl_label = "AutoRig Studio"
    bl_idname = "AUTORIGSTUDIO_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AutoRig Studio"

    def draw(self, context):
        layout = self.layout

        layout.label(text="Préparation du personnage")
        layout.operator(
            "autorigstudio.create_character",
            text="Créer le personnage",
            icon="ARMATURE_DATA"
        )

        layout.separator()
        layout.label(text="Placement anatomique")

        row = layout.row()
        row.enabled = AUTORIGSTUDIO_OT_PreparePlacement.poll(context)
        row.operator(
            "autorigstudio.prepare_placement",
            text="Placer les repères",
            icon="EMPTY_AXIS"
        )

        if not AUTORIGSTUDIO_OT_PreparePlacement.poll(context):
            layout.label(
                text="Sélectionne AutoRig_Character",
                icon="INFO"
            )


classes = (
    AUTORIGSTUDIO_OT_PreparePlacement,
    AUTORIGSTUDIO_PT_Main,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
