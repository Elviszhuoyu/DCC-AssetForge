"""Read-only FBX slot hints and source-name matching for disk imports."""

import re
import struct


FBX_BINARY_MAGIC = b"Kaydara FBX Binary  \x00\x1a\x00"
_REQUIRED_TEXTURES = ("base_color", "normal", "packed_arm")
_NODE_LIMIT = 20000
_MAX_PROPERTY_BYTES = 1024


def _tokens(value):
    return tuple(re.findall(r"[^\W_]+", value.casefold()))


def texture_set_names(stem, source_main, suffixes):
    """Return a stable group id and display label using the original input name."""
    remainder = re.sub(r"(?i)^t[ _.-]+", "", stem)
    for suffix in sorted(suffixes, key=lambda value: len(_tokens(value)), reverse=True):
        ending = r"[ _.-]+".join(re.escape(part) for part in _tokens(suffix))
        if ending:
            match = re.search(r"(?:^|[ _.-]+)" + ending + r"$", remainder, re.IGNORECASE)
            if match:
                remainder = remainder[:match.start()]
                break
    source_tokens = _tokens(source_main)
    pieces = re.findall(r"[^\W_]+", remainder)
    if source_tokens and _tokens(remainder)[:len(source_tokens)] == source_tokens:
        pieces = pieces[len(source_tokens):]
    while pieces and pieces[0].isdigit():
        pieces.pop(0)
    return "_".join(part.casefold() for part in pieces), "_".join(pieces) or "默认贴图组"


def asset_name_parts(name):
    """Remove an existing standard output prefix from a source basename."""
    return re.sub(r"(?i)^(?:sm|mi|m|t)[ _.-]+", "", name)


def match_slot_groups(slot_names, groups, source_main, overrides):
    """Return only unique slot-to-group matches. A group maps to one automatic slot."""
    proposals = {}
    source = _tokens(asset_name_parts(source_main))
    for slot in slot_names:
        if slot in overrides:
            proposals[slot] = (overrides[slot], "manual") if overrides[slot] in groups else (None, "unmatched")
            continue
        tokens = _tokens(asset_name_parts(slot))
        if source and tokens[:len(source)] == source:
            tokens = tokens[len(source):]
        while tokens and tokens[0].isdigit():
            tokens = tokens[1:]
        exact = "_".join(tokens)
        if exact in groups:
            proposals[slot] = (exact, "matched")
            continue
        candidates = []
        for group in groups:
            parts = _tokens(group)
            if parts and any(tokens[index:index + len(parts)] == parts for index in range(len(tokens))):
                candidates.append(group)
        if len(candidates) == 1:
            proposals[slot] = (candidates[0], "matched")
        elif len(candidates) > 1:
            proposals[slot] = (None, "ambiguous")
        elif len(slot_names) == 1 and len(groups) == 1:
            proposals[slot] = (next(iter(groups)), "matched")
        else:
            proposals[slot] = (None, "unmatched")

    counts = {}
    for group, status in proposals.values():
        if status == "matched":
            counts[group] = counts.get(group, 0) + 1
    manually_claimed = {group for group, status in proposals.values() if status == "manual"}
    for slot, (group, status) in proposals.items():
        if status == "matched" and (counts[group] > 1 or group in manually_claimed):
            proposals[slot] = (None, "ambiguous")
    return proposals


def required_texture_usages():
    return _REQUIRED_TEXTURES


def _read_exact(stream, length):
    value = stream.read(length)
    if len(value) != length:
        raise ValueError("Truncated FBX structure")
    return value


def _node_ranges(stream, layout, limit):
    for _ in range(_NODE_LIMIT):
        if stream.tell() + layout.size > limit:
            return
        end, count, prop_bytes, size = layout.unpack(_read_exact(stream, layout.size))
        if not end:
            return
        props = stream.tell() + size
        if not size or end > limit or props + prop_bytes > end:
            raise ValueError("Invalid FBX node offsets")
        name = _read_exact(stream, size)
        yield name, count, props + prop_bytes, end
        stream.seek(end)
    raise ValueError("FBX has too many metadata nodes")


def _properties(stream, count, property_end):
    if count < 3:
        return ()
    values = []
    for _ in range(3):
        kind = _read_exact(stream, 1)
        if kind in (b"I", b"L"):
            fmt = "<i" if kind == b"I" else "<q"
            values.append(struct.unpack(fmt, _read_exact(stream, struct.calcsize(fmt)))[0])
        elif kind == b"S":
            size = struct.unpack("<I", _read_exact(stream, 4))[0]
            if size > _MAX_PROPERTY_BYTES or stream.tell() + size > property_end:
                raise ValueError("Invalid FBX string property")
            values.append(_read_exact(stream, size))
        else:
            return ()
        if stream.tell() > property_end:
            raise ValueError("Invalid FBX property bounds")
    return tuple(values)


def _object_name(raw):
    return raw.split(b"\x00\x01", 1)[0].decode("utf-8").rsplit("::", 1)[-1]


def read_fbx_slot_hints(path, file_length):
    """Return material names linked to static FBX mesh models, or None if unsure.

    This skips geometry by seeking over node offsets. Only the saved FBX links are
    read here. The real import's slots are authoritative before anything is saved.
    """
    models = set()
    materials = {}
    connections = []
    try:
        with path.open("rb") as stream:
            if _read_exact(stream, len(FBX_BINARY_MAGIC)) != FBX_BINARY_MAGIC:
                return None
            version = struct.unpack("<I", _read_exact(stream, 4))[0]
            if not 7000 <= version < 8000:
                return None
            layout = struct.Struct("<QQQB" if version >= 7500 else "<IIIB")
            for section, _, first_child, end in _node_ranges(stream, layout, file_length):
                if section not in (b"Objects", b"Connections"):
                    continue
                stream.seek(first_child)
                for kind, count, property_end, _ in _node_ranges(stream, layout, end):
                    relevant = (b"Model", b"Material", b"Deformer") if section == b"Objects" else (b"C",)
                    if kind not in relevant:
                        continue
                    properties = _properties(stream, count, property_end)
                    if len(properties) != 3:
                        continue
                    first, second, third = properties
                    if section == b"Connections":
                        if first == b"OO" and isinstance(second, int) and isinstance(third, int):
                            connections.append((second, third))
                    elif isinstance(first, int) and isinstance(second, bytes):
                        if (kind == b"Model" and third == b"LodGroup") or (kind == b"Deformer" and third == b"Skin"):
                            return None
                        if kind == b"Model" and third == b"Mesh":
                            name = _object_name(second).upper()
                            if not name.startswith(("UCX_", "MCDCX_", "UBX_", "UCP_", "USP_", "SOCKET_")):
                                models.add(first)
                        if kind == b"Material":
                            materials[first] = _object_name(second)
    except (ValueError, UnicodeError, struct.error):
        return None
    linked = dict.fromkeys(child for child, parent in connections if parent in models and child in materials)
    names = tuple(materials[material] for material in linked)
    if not names or any(not name for name in names) or len({name.casefold() for name in names}) != len(names):
        return None
    return names
