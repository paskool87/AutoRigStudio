
from . import character, placement


def register():
    character.register()
    placement.register()


def unregister():
    placement.unregister()
    character.unregister()
