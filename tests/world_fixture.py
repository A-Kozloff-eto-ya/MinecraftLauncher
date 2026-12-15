"""Minimal compressed Minecraft level metadata for persistence tests."""
import gzip
import struct


def level_data(title="Village", payload=b""):
    name = title.encode("utf-8")
    return gzip.compress(
        b"\x0a\x00\x00\x0a\x00\x04Data"
        + b"\x08\x00\x09LevelName" + struct.pack(">H", len(name)) + name
        + b"\x07\x00\x07Payload" + struct.pack(">i", len(payload)) + payload
        + b"\x00\x00", mtime=0)


def playable_level():
    """Unpopulated 1.20.1 world. The client generates the terrain on first entry."""
    def string(value):
        data = value.encode("utf-8")
        return struct.pack(">H", len(data)) + data

    def tag(name, value):
        if isinstance(value, dict):
            kind, body = 10, b"".join(tag(k, v) for k, v in value.items()) + b"\0"
        elif isinstance(value, str):
            kind, body = 8, string(value)
        elif isinstance(value, bool):
            kind, body = 1, bytes([value])
        elif name in ("seed", "LastPlayed"):
            kind, body = 4, struct.pack(">q", value)
        else:
            kind, body = 3, struct.pack(">i", value)
        return bytes([kind]) + string(name) + body

    dimensions = {}
    for name, preset in (("overworld", "overworld"), ("the_nether", "nether"), ("the_end", "end")):
        biome = (dict(type="minecraft:the_end") if preset == "end" else
                 dict(type="minecraft:multi_noise", preset="minecraft:" + preset))
        dimensions["minecraft:" + name] = dict(type="minecraft:" + name, generator=dict(
            type="minecraft:noise", settings="minecraft:" + preset, biome_source=biome))
    data = dict(LevelName="QA World", DataVersion=3465, version=19133, LastPlayed=1,
                Version=dict(Name="1.20.1", Id=3465, Series="main", Snapshot=False),
                GameType=1, hardcore=False, initialized=False, allowCommands=True,
                WorldGenSettings=dict(seed=42, generate_features=False, bonus_chest=False, dimensions=dimensions))
    return gzip.compress(tag("", {"Data": data}), mtime=0)
