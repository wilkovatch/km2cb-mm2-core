import math

from scene import Scene
from .file_io import BinaryFileHelper
from .pkg_writer import PKGGroups
from . import report

# MM2 keeps the geometry of the objects in static tables of about 4096 slots, without checking the limit (midtown2.exe
# 0x4632c0): past it the game overwrites the variables after them and crashes while loading the objects (at 0x4a48d8).
# Each different object name takes 6 slots (the object and its shadow, mask, nonrandom, refl and opaque variants, used
# even if missing), the instances of the same object share them. Some slots are left to the props and vehicles
GEOMETRY_SLOTS = 4096
SLOTS_PER_OBJECT = 6
RESERVED_GEOMETRY_SLOTS = 512
MAX_OBJECTS = (GEOMETRY_SLOTS - RESERVED_GEOMETRY_SLOTS) // SLOTS_PER_OBJECT

# The flags of an INST record, the high byte of its modifiers (midtown2.exe 0x4656f0, the low byte is the paint job).
# The game doesn't read the other bits
INST_LANDMARK = 1 << 0  # visible from every angle, with a bound if there is one
INST_BANGER = 1 << 1  # a banger instead of a static instance, checked before the landmark flag
INST_SIMPLE_COLLISION = 1 << 2  # no wheel collision, read only with the landmark flag
INST_MULTIROOM = 1 << 5  # placed in the rooms next to its own that its sphere touches (see multiroom.py), only without the landmark flag


def inst_modifiers(paint_job, flags):
    return paint_job | (flags << 8)


class INSTWriter:
    def __init__(self, scene: Scene, filepath):
        self.scene = scene
        self.filepath = filepath

    def written_room(self, block, name):
        # whether the block of an instance is a room of the PSDL: else its record would be in room 0, which crashes the
        # game, so it is left out
        if self.scene.block_index(block) >= 0:
            return True
        report.error('the INST object ' + name + ' is in the block ' + str(block) + ', which is not a room of the PSDL, '
                     + 'it is left out (room 0 crashes the game)', element=report.element_name(name))
        return False

    def process_inst_elem(self, obj):
        pr = obj.properties
        if not self.written_room(obj.block, pr.get("original_name") or pr["object"]):
            return
        rot = obj.euler()
        scalex = obj.scale[0]
        scalez = obj.scale[2] #TODO: fix name (this is the vertical)
        scaley = obj.scale[1]
        origo = obj.position
        iblock = obj.block
        obj_name = pr["object"]
        flags = int(pr.get("flags", 0))
        axes = obj.axes()
        self.export_elem(rot, scalex, scaley, scalez, origo, iblock, obj_name, flags, axes)

    def process_pkg_group(self, group):
        # the pkg is in coordinates relative to its pivot
        if not self.written_room(group.block, group.stem):
            return
        self.export_elem([0, 0, 0], 1, 1, 1, group.pivot, group.block, group.stem, inst_modifiers(0, INST_LANDMARK))

    def export_elem(self, rot, scalex, scaley, scalez, origo, iblock, obj_name, flags, axes=None):
        file = self.file
        self.object_names.add(obj_name.lower())
        rx = rot[0]
        rz = rot[1]
        ry = rot[2]
        if ry == 0:
            ry = 0.0000000001  # else MM2 crashes for some reason
        ib = self.scene.block_index(iblock)
        file.write_uint16(ib + 1)
        file.write_uint16(flags)
        simple_axes = axes is not None and abs(axes[2][0] + axes[0][2]) < 1e-6 and abs(axes[2][2] - axes[0][0]) < 1e-6 and abs(axes[0][1]) < 1e-6 and abs(axes[2][1]) < 1e-6 and all(
            abs(a - b) < 1e-6 for a, b in zip(axes[1], (0, 1, 0))) and abs(sum(v*v for v in axes[0])-1) < 1e-6 and abs(sum(v*v for v in axes[2])-1) < 1e-6
        if simple_axes:
            file.write_byte(len(obj_name) + 129)
            file.write_zero_terminated_string(obj_name)
            file.write_float(axes[0][0])
            file.write_float(axes[0][2] if abs(axes[0][2]) > 1e-12 else -1e-10)
        elif axes is not None:
            file.write_byte(len(obj_name) + 1)
            file.write_zero_terminated_string(obj_name)
            for axis in axes:
                for value in axis:
                    file.write_float(value)
        elif (abs(1.0 - scalex) < 0.0001 and
            abs(1.0 - scaley) < 0.0001 and
            abs(1.0 - scalez) < 0.0001 and
            abs(rx) < 0.0002 and
                abs(rz) < 0.0002):
            file.write_byte(len(obj_name) + 129)
            file.write_zero_terminated_string(obj_name)
            file.write_float(math.cos(ry))
            file.write_float(-math.sin(ry))
        else:
            r11 = (math.cos(ry) * math.cos(rz) * scalex)
            r12 = (math.sin(rz) * scalex)
            r13 = (-math.sin(ry) * math.cos(rz) * scalex)
            r21 = (-math.cos(ry) * math.sin(rz) * scalez)
            r22 = (math.cos(rz) * scalez)
            r23 = (math.sin(ry) * math.sin(rz) * scalez)
            r31 = (math.sin(ry) * scaley)
            r32 = 0
            r33 = (math.cos(ry) * scaley)
            xaxis = [r11, r12, r13]
            yaxis = [r21, r22, r23]
            zaxis = [r31, r32, r33]
            file.write_byte(len(obj_name) + 1)
            file.write_zero_terminated_string(obj_name)
            file.write_float(xaxis[0])
            file.write_float(xaxis[1])
            file.write_float(xaxis[2])
            file.write_float(yaxis[0])
            file.write_float(yaxis[1])
            file.write_float(yaxis[2])
            file.write_float(zaxis[0])
            file.write_float(zaxis[1])
            file.write_float(zaxis[2])
        file.write_vec3(origo)

    def write(self):
        self.file = BinaryFileHelper(self.filepath.replace(".psdl", ".inst"), 'wb')
        self.object_names = set()
        for obj in self.scene.parts:
            typ = obj.type
            if typ == "INST":
                self.process_inst_elem(obj)
        for group in PKGGroups(self.scene, self.filepath).groups:
            self.process_pkg_group(group)
        self.file.close()
        if len(self.object_names) > MAX_OBJECTS:
            report.warning("the INST file has " + str(len(self.object_names)) + " different objects, more than "
                  + str(MAX_OBJECTS) + ": the game will likely crash while loading them (merge or reuse meshes, "
                  + "or export fewer elements to PKG)")
        print("INST exported!")
