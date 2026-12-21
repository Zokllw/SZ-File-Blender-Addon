import numpy as np

from scfile.consts import Factor, FileSignature, McsaModel, McsaUnits
from scfile.core import FileDecoder, ModelContent
from scfile.enums import ByteOrder, F, FileFormat
from scfile.structures.animation import AnimationClip
from scfile.structures.flags import Flag
from scfile.structures.mesh import LocalBoneId, ModelMesh, SkeletonBoneId
from scfile.structures.skeleton import SkeletonBone

from .exceptions import McsaBoneLinksError, McsaVersionUnsupported
from .io import McsaFileIO
from .versions import SUPPORTED_VERSIONS, VERSION_FLAGS, version_features


class McsaDecoder(FileDecoder[ModelContent], McsaFileIO):
    format = FileFormat.MCSA
    order = ByteOrder.LITTLE
    signature = FileSignature.MCSA

    _content = ModelContent

    def to_obj(self):
        from scfile.formats.obj.encoder import ObjEncoder

        return self.convert_to(ObjEncoder)

    def to_glb(self):
        from scfile.formats.glb.encoder import GlbEncoder

        return self.convert_to(GlbEncoder)

    def to_dae(self):
        from scfile.formats.dae.encoder import DaeEncoder

        return self.convert_to(DaeEncoder)

    def to_ms3d(self):
        from scfile.formats.ms3d.encoder import Ms3dEncoder

        return self.convert_to(Ms3dEncoder)

    def parse(self):
        self._parse_header()
        self._parse_meshes()

        if self.data.flags[Flag.SKELETON] and self.options.parse_skeleton:
            self._parse_skeleton()

            if self.options.parse_animation and not self.is_eof():
                self._parse_animation()

    def _feature(self, name: str) -> bool:
        return bool(getattr(self, "_features", {}).get(name, False))

    def _parse_header(self):
        self._parse_version()
        self._parse_flags()
        self._parse_scales()

    def _parse_version(self):
        self.data.version = self._readb(F.F32)

        if self.data.version not in SUPPORTED_VERSIONS:
            raise McsaVersionUnsupported(self.path, self.data.version)

        self._features = {name: False for name in version_features(self.data.version)}

    def _parse_flags(self):
        flags_count = VERSION_FLAGS.get(self.data.version)

        if not flags_count:
            raise McsaVersionUnsupported(self.path, self.data.version)

        for name in version_features(self.data.version):
            self._features[name] = bool(self._readb(F.BOOL))

        # Old flag enum is still used by the bundled encoders.
        self.data.flags[Flag.SKELETON] = self._feature("skeleton")
        self.data.flags[Flag.UV] = self._feature("uv")
        self.data.flags[Flag.NORMALS] = self._feature("normals")

    def _parse_scales(self):
        self.data.scene.scale.position = self._readb(F.F32)

        if self._feature("uv"):
            self.data.scene.scale.texture = self._readb(F.F32)

        if self._feature("uv2"):
            self._uv2_scale = self._readb(F.F32)
        else:
            self._uv2_scale = 1.0

    def _parse_meshes(self):
        self.data.scene.count.meshes = self._readb(F.I32)

        for _ in range(self.data.scene.count.meshes):
            self._parse_mesh()

    def _skip_vertices(self, mesh: ModelMesh, units: int):
        self.read(mesh.count.vertices * units)

    def _parse_mesh(self):
        mesh = ModelMesh()

        # Name & Material
        mesh.name = self._readutf8()
        mesh.material = self._readutf8()

        # Skeleton bone indexes
        if self._feature("skeleton"):
            mesh.count.links = self._readb(F.U8)
            mesh.count.bones = self._readb(F.U8)

            # Local bones mapping
            for index in range(mesh.count.bones):
                mesh.bones[LocalBoneId(index)] = SkeletonBoneId(self._readb(F.U8))

        # Geometry counts
        mesh.count.vertices = self._readcount("vertices")

        polygon_quads = False
        if self.data.version >= 12.0:
            polygon_quads = bool(self._readb(F.BOOL))

        mesh.count.polygons = self._readcount("polygons")

        # Blend shape mapping (version >= 15)
        channel_ids = self._parse_blend_shape_mapping(mesh)

        # ? Not exported
        if self._feature("uv"):
            self.data.scene.scale.filtering = self._readb(F.F32)

        # Default bounds (stored in old origin fields)
        if self.data.version >= 10.0:
            mesh.origin.rotation = self._readarray(F.F32, 3)
            mesh.origin.position = self._readarray(F.F32, 3)

        # Default radius
        if self.data.version >= 11.0:
            mesh.origin.scale = self._readb(F.F32)

        # Geometric vertices
        self._parse_positions(mesh)

        # Texture coordinates (atlas)
        if self._feature("uv"):
            self._parse_textures(mesh)

        # Texture coordinates (AO / second UV set)
        if self._feature("uv2"):
            self._skip_vertices(mesh, units=McsaUnits.TEXTURES * 2)

        # Vertex normals
        if self._feature("normals"):
            self._parse_normals(mesh)

        # Vertex tangents (not exported)
        if self._feature("tangents"):
            self._skip_vertices(mesh, units=McsaUnits.TANGENTS)

        # Vertex colors (not exported)
        if self._feature("colors"):
            self._skip_vertices(mesh, units=4)

        # Vertex links
        if self._feature("skeleton"):
            self._parse_links(mesh)

        # Blend shape base vertex map
        if channel_ids is not None:
            mesh._blend_vertex_map = self._readarray(F.U16, mesh.count.vertices)

        # Polygon faces
        mesh.polygons = self._readpolygons(mesh.count.polygons, polygon_quads)
        if polygon_quads:
            mesh.count.polygons *= 2

        # Blend shape deltas (skipped: old encoders don't support shape keys)
        if channel_ids is not None:
            self._parse_blend_shapes(mesh, channel_ids)

        self.data.scene.meshes.append(mesh)

    def _parse_blend_shape_mapping(self, mesh: ModelMesh):
        if self.data.version < 15.0:
            return None

        has_blend_shapes = bool(self._readb(F.BOOL))
        if not has_blend_shapes:
            return None

        count = self._readb(F.U8)
        return self._readarray(F.I16, count)

    def _parse_blend_shapes(self, mesh: ModelMesh, channel_ids):
        # Reference string (e.g. hash)
        self._readutf8()

        count = self._readb(F.U8)
        vertices = self._readb(F.U16)

        # Shape names
        for _ in range(count):
            self._readutf8()

        if len(channel_ids) != count:
            raise McsaBoneLinksError(self.path, count)

        # Deltas: shape[base vertex][xyz + padding]
        total = count * vertices * 4
        if total:
            self._readarray(F.U8, total)

    def _parse_positions(self, mesh: ModelMesh):
        mesh.positions = self._readvertex(
            fmt=F.I16,
            factor=Factor.I16,
            units=McsaUnits.POSITIONS,
            count=mesh.count.vertices,
            scale=self.data.scene.scale.position,
        )[:, :3]

    def _parse_textures(self, mesh: ModelMesh):
        mesh.textures = self._readvertex(
            fmt=F.I16,
            factor=Factor.I16,
            units=McsaUnits.TEXTURES,
            count=mesh.count.vertices,
            scale=self.data.scene.scale.texture,
        )

    def _parse_normals(self, mesh: ModelMesh):
        normals = self._readvertex(
            fmt=F.I8,
            factor=Factor.I8,
            units=McsaUnits.NORMALS,
            count=mesh.count.vertices,
        )[:, :3]
        norm = np.linalg.norm(normals, axis=1, keepdims=True)
        mesh.normals = np.divide(normals, norm, out=np.zeros_like(normals), where=norm != 0)

    def _parse_links(self, mesh: ModelMesh):
        match mesh.count.links:
            case 0:
                pass
            case 1 | 2:
                self._parse_packed_links(mesh)
            case 3 | 4:
                self._parse_plain_links(mesh)
            case _:
                raise McsaBoneLinksError(self.path, mesh.count.links)

    def _parse_packed_links(self, mesh: ModelMesh):
        if self.options.parse_skeleton:
            links = self._readpackedlinks(mesh.count.vertices, mesh.bones)
            mesh.links_ids, mesh.links_weights = links

        else:
            self._skip_vertices(mesh, units=4)

    def _parse_plain_links(self, mesh: ModelMesh):
        if self.options.parse_skeleton:
            links = self._readplainlinks(mesh.count.vertices, mesh.bones)
            mesh.links_ids, mesh.links_weights = links

        else:
            self._skip_vertices(mesh, units=8)

    def _parse_skeleton(self):
        self.data.scene.count.bones = self._readb(F.U8)

        for index in range(self.data.scene.count.bones):
            self._parse_bone(index)

        if self.data.version >= 15.0:
            channels = self._readb(F.U16)
            self.morph_channels = [self._readutf8() for _ in range(channels)]
            self.data.scene.animation.morph_channels = self.morph_channels

    def _parse_bone(self, index: int):
        bone = SkeletonBone()

        bone.id = index
        bone.name = self._readutf8()

        # ? Bone is root if parent_id points to itself
        # ? self-reference would cause invalid recursion
        parent_id = self._readb(F.U8)
        bone.parent_id = parent_id if parent_id != index else McsaModel.ROOT_BONE_ID

        bone.position, bone.rotation = self._readbone()

        self.data.scene.skeleton.bones.append(bone)

    def _parse_animation(self):
        self.data.scene.count.clips = self._readb(F.I32)

        for _ in range(self.data.scene.count.clips):
            self._parse_clip()

    def _parse_clip(self):
        clip = AnimationClip()

        clip.name = self._readutf8()
        clip.frames = self._readb(F.U32)
        clip.rate = self._readb(F.F32)

        bones = self.data.scene.count.bones

        if self.data.version >= 15.0:
            channels = self._readb(F.U16)
            units = McsaUnits.FRAMES
            frame_size = bones * units + channels

            raw = self._readarray(F.U16, clip.frames * frame_size).reshape(clip.frames, frame_size)
            transforms = raw[:, : bones * units].copy().view(F.I16).reshape(clip.frames, bones, units)

            data = transforms.astype(F.F32)
            data[:, :, :4] *= np.float32(1.0 / Factor.I16)
            data[:, :, 4:7] *= np.float32(self.data.scene.scale.position / Factor.I16)
            clip.transforms = data
        else:
            clip.transforms = self._readclip(clip.frames, bones)

        self.data.scene.animation.clips.append(clip)
