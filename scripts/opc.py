"""Read preset names from OrcaSlicer's compiled vendor profiles (.opc files).

Since 2.5, OrcaSlicer ships each vendor of resources/profiles as a single
binary file, <vendor>.opc, instead of a <vendor>.json index and a <vendor>/
folder of JSON presets (that folder, when present, now only holds pictures and
bed models). The format is not documented: this module only reads what the
portable build needs, from what was observed in OrcaSlicer 2.5.3:

  * the file starts with the bytes "ZCRO";
  * a string is its length as a little-endian 64-bit integer, then UTF-8 bytes;
  * the index lists each preset as its name followed by its sub_path
    ("machine/...json", "process/...json" or "filament/...json");
  * a printer model is stored as its name (twice), its model id, one byte,
    its family, then two lists (a 64-bit count, then that many strings):
    its nozzle diameters and its default materials.

read() returns None when the file does not look like that, so that callers
can skip their checks instead of failing on a format change.
"""

import struct

MAGIC = b"ZCRO"
PRESET_TYPES = ("machine", "process", "filament")


class OpcFile:
    def __init__(self, data):
        self.data = data
        # preset name -> sub_path
        self.presets = {}
        for i in range(len(data) - 8):
            name = self._string(i)
            if name is None:
                continue
            sub_path = self._string(name[1])
            if sub_path and sub_path[0].endswith(".json") and sub_path[0].split("/")[0] in PRESET_TYPES:
                self.presets.setdefault(name[0], sub_path[0])

    def _string(self, pos, max_len=300):
        """(text, end position) of the string stored at pos, or None."""
        if pos + 8 > len(self.data):
            return None
        length = struct.unpack_from("<Q", self.data, pos)[0]
        end = pos + 8 + length
        if not 0 < length < max_len or end > len(self.data):
            return None
        try:
            text = self.data[pos + 8:end].decode("utf-8")
        except UnicodeDecodeError:
            return None
        return (text, end) if text.isprintable() else None

    def _string_list(self, pos):
        if pos + 8 > len(self.data):
            return None
        count = struct.unpack_from("<Q", self.data, pos)[0]
        if count > 1000:
            return None
        pos += 8
        items = []
        for _ in range(count):
            item = self._string(pos)
            if item is None:
                return None
            items.append(item[0])
            pos = item[1]
        return items, pos

    def names(self, preset_type):
        return {n for n, p in self.presets.items() if p.split("/")[0] == preset_type}

    def model(self, name):
        """{"nozzles": [...], "default_materials": [...]} for a printer model, or None."""
        encoded = name.encode("utf-8")
        record = struct.pack("<Q", len(encoded)) + encoded
        pos = self.data.find(record + record)
        if pos < 0:
            return None
        pos += 2 * len(record)
        model_id = self._string(pos)
        if model_id is None:
            return None
        family = self._string(model_id[1] + 1)
        if family is None:
            return None
        nozzles = self._string_list(family[1])
        if nozzles is None or not all(n.replace(".", "", 1).isdigit() for n in nozzles[0]):
            return None
        materials = self._string_list(nozzles[1])
        if materials is None:
            return None
        return {"nozzles": nozzles[0], "default_materials": materials[0]}


def read(path):
    """The OpcFile at path, or None if it is not in the expected format."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(MAGIC):
        return None
    opc = OpcFile(data)
    return opc if opc.presets else None
