
from . import character, placement, debug_geometry, skeleton, weighting


def register():
    character.register()
    placement.register()
    debug_geometry.register()
    skeleton.register()
    weighting.register()


def unregister():
    weighting.unregister()
    skeleton.unregister()
    debug_geometry.unregister()
    placement.unregister()
    character.unregister()
