import bpy
from ..utils.character import create_character


class AUTORIGSTUDIO_OT_CreateCharacter(bpy.types.Operator):
    bl_idname = "autorigstudio.create_character"
    bl_label = "Créer le personnage"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return any(
            obj.type == "MESH"
            for obj in context.selected_objects
        )

    def execute(self, context):
        meshes = [
            obj for obj in context.selected_objects
            if obj.type == "MESH"
        ]

        try:
            create_character(context, meshes)
        except Exception as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

        self.report(
            {"INFO"},
            f"Personnage créé : {len(meshes)} meshes"
        )
        return {"FINISHED"}


def register():
    bpy.utils.register_class(AUTORIGSTUDIO_OT_CreateCharacter)


def unregister():
    bpy.utils.unregister_class(AUTORIGSTUDIO_OT_CreateCharacter)