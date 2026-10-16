"""Build the licensed Rowan realistic-human vertical slice with Blender.

This is an offline authoring tool. It never runs in the Web monitor and never
reads Company state. Inputs are the official Blender Human Base Meshes bundle
and Quaternius Universal Animation Library Standard GLB.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import bpy
from mathutils import Vector


REQUIRED_ACTIONS = {
    "Idle_Loop": "Office_Idle",
    "Walk_Loop": "Office_Walk",
    "Sitting_Enter": "Office_Sit",
    "Sitting_Exit": "Office_Stand",
    # Presentation-only hand motion. It does not claim a canonical activity.
    "Driving_Loop": "Office_Type",
}


def material(name: str, color: tuple[float, float, float, float], roughness: float = 0.72):
    value = bpy.data.materials.new(name)
    value.diffuse_color = color
    value.use_nodes = True
    principled = value.node_tree.nodes.get("Principled BSDF")
    principled.inputs["Base Color"].default_value = color
    principled.inputs["Roughness"].default_value = roughness
    return value


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for collection in list(bpy.data.collections):
        if collection.users == 0:
            bpy.data.collections.remove(collection)


def append_human(source_blend: Path) -> list[bpy.types.Object]:
    directory = f"{source_blend}/Collection/"
    bpy.ops.wm.append(directory=directory, filename="Body Male - Realistic")
    objects = list(bpy.context.selected_objects)
    if not objects:
        raise RuntimeError("Blender Human Base Meshes collection was not appended")
    # The asset library stores this collection beside other catalog assets.
    # Recenter it without changing source geometry or canonical Employee data.
    body = next(obj for obj in objects if obj.name == "GEO-body_male_realistic")
    center_x = body.location.x
    for obj in objects:
        obj.location.x -= center_x
        for modifier in list(obj.modifiers):
            if modifier.type == "MULTIRES":
                obj.modifiers.remove(modifier)
    return objects


def import_animation_actions(source_glb: Path) -> None:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(source_glb))
    imported = [obj for obj in bpy.data.objects if obj not in before]
    if not any(obj.type == "ARMATURE" for obj in imported):
        raise RuntimeError("Quaternius animation GLB did not contain an armature")
    for obj in imported:
        bpy.data.objects.remove(obj, do_unlink=True)


def create_human_rig() -> bpy.types.Object:
    """Create a compact humanoid rig fitted to the CC0 A-pose base mesh.

    Bone names mirror the Quaternius universal rig, so its provider-independent
    clips can be retargeted without shipping the source mannequin.
    """
    armature_data = bpy.data.armatures.new("OfficeHumanRig")
    armature = bpy.data.objects.new("OfficeHumanRig", armature_data)
    bpy.context.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    armature.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    definitions = {
        "root": ((0, 0, 0.02), (0, 0, 0.14), None),
        "pelvis": ((0, 0, 0.78), (0, 0, 0.94), "root"),
        "spine_01": ((0, 0, 0.94), (0, 0, 1.10), "pelvis"),
        "spine_02": ((0, 0, 1.10), (0, 0, 1.26), "spine_01"),
        "spine_03": ((0, 0, 1.26), (0, 0, 1.40), "spine_02"),
        "neck_01": ((0, 0, 1.40), (0, 0, 1.51), "spine_03"),
        "Head": ((0, 0, 1.51), (0, 0, 1.70), "neck_01"),
        "clavicle_l": ((0.02, 0, 1.39), (0.17, 0, 1.40), "spine_03"),
        "upperarm_l": ((0.17, 0, 1.40), (0.30, 0, 1.16), "clavicle_l"),
        "lowerarm_l": ((0.30, 0, 1.16), (0.39, 0, 0.91), "upperarm_l"),
        "hand_l": ((0.39, 0, 0.91), (0.43, -0.01, 0.75), "lowerarm_l"),
        "clavicle_r": ((-0.02, 0, 1.39), (-0.17, 0, 1.40), "spine_03"),
        "upperarm_r": ((-0.17, 0, 1.40), (-0.30, 0, 1.16), "clavicle_r"),
        "lowerarm_r": ((-0.30, 0, 1.16), (-0.39, 0, 0.91), "upperarm_r"),
        "hand_r": ((-0.39, 0, 0.91), (-0.43, -0.01, 0.75), "lowerarm_r"),
        "thigh_l": ((0.105, 0, 0.84), (0.105, 0, 0.47), "pelvis"),
        "calf_l": ((0.105, 0, 0.47), (0.105, 0, 0.10), "thigh_l"),
        "foot_l": ((0.105, 0, 0.10), (0.105, -0.15, 0.045), "calf_l"),
        "ball_l": ((0.105, -0.15, 0.045), (0.105, -0.22, 0.035), "foot_l"),
        "thigh_r": ((-0.105, 0, 0.84), (-0.105, 0, 0.47), "pelvis"),
        "calf_r": ((-0.105, 0, 0.47), (-0.105, 0, 0.10), "thigh_r"),
        "foot_r": ((-0.105, 0, 0.10), (-0.105, -0.15, 0.045), "calf_r"),
        "ball_r": ((-0.105, -0.15, 0.045), (-0.105, -0.22, 0.035), "foot_r"),
    }
    for side, sign in (("l", 1), ("r", -1)):
        hand_x = 0.43 * sign
        finger_spreads = {"index": -0.035, "middle": -0.012,
                          "ring": 0.012, "pinky": 0.035}
        for finger, spread in finger_spreads.items():
            parent = f"hand_{side}"
            head = (hand_x, spread, 0.76)
            for segment in range(1, 4):
                tail = (hand_x + 0.006 * sign, spread, 0.76 - 0.035 * segment)
                name = f"{finger}_0{segment}_{side}"
                definitions[name] = (head, tail, parent)
                parent, head = name, tail
            definitions[f"{finger}_04_leaf_{side}"] = (
                head, (head[0], head[1], head[2] - 0.015), parent)
        parent = f"hand_{side}"
        head = (0.405 * sign, -0.04, 0.79)
        for segment in range(1, 4):
            tail = (head[0] + 0.018 * sign, head[1] - 0.012, head[2] - 0.018)
            name = f"thumb_0{segment}_{side}"
            definitions[name] = (head, tail, parent)
            parent, head = name, tail
        definitions[f"thumb_04_leaf_{side}"] = (
            head, (head[0] + 0.008 * sign, head[1], head[2] - 0.008), parent)
        ball_name = f"ball_{side}"
        ball_head = definitions[ball_name][1]
        definitions[f"ball_leaf_{side}"] = (
            ball_head, (ball_head[0], ball_head[1] - 0.035, ball_head[2]), ball_name)
    created = {}
    for name, (head, tail, parent_name) in definitions.items():
        bone = armature_data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent_name:
            bone.parent = created[parent_name]
        created[name] = bone
    bpy.ops.object.mode_set(mode="OBJECT")
    return armature


def assign_office_materials(body: bpy.types.Object) -> None:
    materials = [
        material("Skin_Warm", (0.46, 0.245, 0.15, 1.0), 0.78),
        material("Shirt_DeepBlue", (0.055, 0.13, 0.19, 1.0), 0.62),
        material("Trousers_Charcoal", (0.035, 0.048, 0.055, 1.0), 0.78),
        material("Shoes_Leather", (0.025, 0.02, 0.018, 1.0), 0.48),
    ]
    for value in materials:
        body.data.materials.append(value)
    for polygon in body.data.polygons:
        center = polygon.center
        if center.z < 0.14:
            polygon.material_index = 3
        elif center.z < 0.91 and abs(center.x) < 0.24:
            polygon.material_index = 2
        elif center.z < 1.46 and abs(center.x) < 0.34:
            polygon.material_index = 1
        else:
            polygon.material_index = 0


def bind_human(objects: list[bpy.types.Object], armature: bpy.types.Object) -> None:
    body = next(obj for obj in objects if obj.name == "GEO-body_male_realistic")
    assign_office_materials(body)
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    armature.select_set(True)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    body.name = "Rowan_Body"
    for eye in (obj for obj in objects if obj is not body):
        world_matrix = eye.matrix_world.copy()
        eye.data.materials.clear()
        eye.data.materials.append(material(f"{eye.name}_Material", (0.09, 0.13, 0.15, 1.0), 0.28))
        eye.parent = armature
        eye.parent_type = "BONE"
        eye.parent_bone = "Head"
        eye.matrix_world = world_matrix


def author_office_actions(armature: bpy.types.Object) -> list[str]:
    """Author small target-rest clips after validating the source catalog.

    The Quaternius armature is a T-pose while the realistic base is an A-pose.
    Copying absolute source rotations makes the Web character visibly incorrect.
    The vertical slice therefore keeps the shared CC0 rig vocabulary but authors
    conservative Office-local motion on the fitted rest pose.
    """
    for source_name in REQUIRED_ACTIONS:
        if bpy.data.actions.get(source_name) is None:
            raise RuntimeError(f"Quaternius action missing: {source_name}")
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)
    if armature.animation_data is None:
        armature.animation_data_create()
    animated = ["pelvis", "spine_02", "neck_01", "Head",
                "upperarm_l", "lowerarm_l", "upperarm_r", "lowerarm_r",
                "thigh_l", "calf_l", "thigh_r", "calf_r"]

    def make(name, frames):
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        armature.animation_data.action = action
        for frame, rotations, locations in frames:
            bpy.context.scene.frame_set(frame)
            for bone_name in animated:
                bone = armature.pose.bones[bone_name]
                bone.rotation_mode = "XYZ"
                bone.rotation_euler = (0, 0, 0)
                bone.location = (0, 0, 0)
            for bone_name, rotation in rotations.items():
                armature.pose.bones[bone_name].rotation_euler = rotation
            for bone_name, location in locations.items():
                armature.pose.bones[bone_name].location = location
            for bone_name in animated:
                bone = armature.pose.bones[bone_name]
                bone.keyframe_insert("rotation_euler", frame=frame, group=bone_name)
                bone.keyframe_insert("location", frame=frame, group=bone_name)
        return action

    idle_neutral = ({}, {})
    make("Office_Idle", [
        (1, *idle_neutral),
        (30, {"spine_02": (0, 0.012, 0.018), "Head": (0, -0.012, -0.012)}, {}),
        (60, *idle_neutral),
    ])
    make("Office_Walk", [
        (1, {"thigh_l": (0.42, 0, 0), "thigh_r": (-0.42, 0, 0),
             "upperarm_l": (-0.30, 0, 0), "upperarm_r": (0.30, 0, 0)}, {}),
        (9, {"calf_l": (0.38, 0, 0), "spine_02": (0, 0, 0.018)}, {}),
        (17, {"thigh_l": (-0.42, 0, 0), "thigh_r": (0.42, 0, 0),
              "upperarm_l": (0.30, 0, 0), "upperarm_r": (-0.30, 0, 0)}, {}),
        (25, {"calf_r": (0.38, 0, 0), "spine_02": (0, 0, -0.018)}, {}),
        (33, {"thigh_l": (0.42, 0, 0), "thigh_r": (-0.42, 0, 0),
              "upperarm_l": (-0.30, 0, 0), "upperarm_r": (0.30, 0, 0)}, {}),
    ])
    seated = {
        "thigh_l": (-1.02, 0, 0), "thigh_r": (-1.02, 0, 0),
        "calf_l": (1.05, 0, 0), "calf_r": (1.05, 0, 0),
        "spine_02": (0.10, 0, 0),
    }
    make("Office_Sit", [(1, {}, {}), (32, seated, {"pelvis": (0, 0.10, -0.38)})])
    make("Office_Stand", [(1, seated, {"pelvis": (0, 0.10, -0.38)}), (25, {}, {})])
    typing = {"upperarm_l": (-0.38, 0.10, -0.10),
              "upperarm_r": (-0.38, -0.10, 0.10),
              "lowerarm_l": (-0.72, 0, 0), "lowerarm_r": (-0.72, 0, 0)}
    typing_alt = dict(typing)
    typing_alt.update({"lowerarm_l": (-0.64, 0, 0.04),
                       "lowerarm_r": (-0.80, 0, -0.04)})
    make("Office_Type", [(1, typing, {}), (20, typing_alt, {}), (40, typing, {})])
    kept = list(REQUIRED_ACTIONS.values())
    armature.animation_data.action = None
    return kept


def export_glb(output: Path, objects: list[bpy.types.Object], armature: bpy.types.Object) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in [*objects, armature]:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = armature
    print("OFFICE_ASSET_SELECTED " + ",".join(sorted(obj.name for obj in bpy.context.selected_objects)))
    bpy.ops.export_scene.gltf(
        filepath=str(output),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_skins=True,
        export_morph=False,
        export_materials="EXPORT",
        export_yup=True,
    )


def render_preview(output: Path, armature: bpy.types.Object) -> None:
    scene = bpy.context.scene
    armature.animation_data.action = bpy.data.actions.get("Office_Idle")
    scene.frame_set(18)
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output)
    scene.world.color = (0.035, 0.045, 0.055)
    bpy.ops.mesh.primitive_plane_add(size=8, location=(0, 0, -0.01))
    floor = bpy.context.object
    floor.data.materials.append(material("PreviewFloor", (0.16, 0.17, 0.17, 1.0), 0.88))
    bpy.ops.object.camera_add(location=(3.0, -5.2, 2.35))
    camera = bpy.context.object
    direction = Vector((0, 0, 0.9)) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 58
    scene.camera = camera
    bpy.ops.object.light_add(type="AREA", location=(-2.5, -2.8, 4.5))
    key = bpy.context.object
    key.data.energy = 900
    key.data.shape = "DISK"
    key.data.size = 4.0
    key.rotation_euler = (0.45, 0, -0.45)
    bpy.ops.object.light_add(type="AREA", location=(2.7, 1.5, 2.8))
    fill = bpy.context.object
    fill.data.energy = 500
    fill.data.color = (0.48, 0.63, 1.0)
    fill.data.size = 3.0
    fill.rotation_euler = (-0.8, 0, 2.4)
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(write_still=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--human-blend", type=Path, required=True)
    parser.add_argument("--animation-glb", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preview", type=Path)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None
    args = parser.parse_args(argv)
    clear_scene()
    human_objects = append_human(args.human_blend)
    import_animation_actions(args.animation_glb)
    rig = create_human_rig()
    bind_human(human_objects, rig)
    actions = author_office_actions(rig)
    export_glb(args.output, human_objects, rig)
    if args.preview:
        render_preview(args.preview, rig)
    body = bpy.data.objects["Rowan_Body"]
    print(f"OFFICE_ASSET body_vertices={len(body.data.vertices)} actions={','.join(actions)} output={args.output}")


if __name__ == "__main__":
    main()
