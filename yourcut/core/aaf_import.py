"""Import AAF (id 53) : parseur CFB + modèle objet AAF bornés, stdlib.

Lit un fichier AAF réel (conteneur Compound File Binary, objets en
structured storage selon l'AAF Low-Level Container Specification :
chaque objet est un storage dont le CLSID est l'AUID de classe, avec
un flux ``properties``) et en extrait la composition de premier
niveau au format timeline normalisé de ``interchange_import``
(pistes/clips en millisecondes, média par nom de fichier du locator,
pertes explicites). Aucune essence embarquée n'est extraite, aucun
chemin n'est suivi : le locator ne sert qu'à nommer le média à
relinker sur un asset existant du bundle.

Bornes dures partout (taille, secteurs, entrées, objets, profondeur,
clips) : un AAF hostile ou tronqué donne ``AafImportError`` typée,
jamais une boucle ni une timeline inventée.
"""
from __future__ import annotations

import struct
from typing import Any
from urllib.parse import unquote

__all__ = ["AafImportError", "parse_aaf", "is_aaf"]

_CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
_MAX_BYTES = 16 * 1024 * 1024
_MAX_ENTRIES = 200_000
_MAX_OBJECTS = 50_000
_MAX_CLIPS = 10_000
_END = 0xFFFFFFFE
_FREE = 0xFFFFFFFF


class AafImportError(ValueError):
    """Refus typé : ``code`` stable + message FR sans chemin."""


def is_aaf(raw: bytes) -> bool:
    return raw[:8] == _CFB_MAGIC


# ---------------------------------------------------------------------------
# Conteneur CFB (MS-CFB) : FAT, mini-FAT, répertoire
# ---------------------------------------------------------------------------

class _Cfb:
    def __init__(self, raw: bytes):
        if len(raw) > _MAX_BYTES:
            raise AafImportError("AAF au-delà du plafond 16 Mio.")
        if not is_aaf(raw) or len(raw) < 512:
            raise AafImportError(
                "AAF illisible : signature CFB absente ou fichier "
                "tronqué.")
        self.raw = raw
        (minor, major, byte_order, sector_shift, mini_shift) = \
            struct.unpack_from("<HHHHH", raw, 24)
        if byte_order != 0xFFFE or major not in (3, 4) \
                or sector_shift not in (9, 12) or mini_shift != 6:
            raise AafImportError(
                "AAF illisible : en-tête CFB hors spécification "
                f"(version {major}, secteurs 2^{sector_shift}).")
        self.sector_size = 1 << sector_shift
        self.mini_size = 1 << mini_shift
        (num_dir, num_fat, first_dir, _txn, mini_cutoff,
         first_minifat, num_minifat, first_difat, num_difat) = \
            struct.unpack_from("<IIIIIIIII", raw, 40)
        self.mini_cutoff = mini_cutoff or 4096
        difat = list(struct.unpack_from("<109I", raw, 76))
        seen_difat = set()
        nxt = first_difat
        for _ in range(min(num_difat, 4096)):
            if nxt >= _END or nxt in seen_difat:
                break
            seen_difat.add(nxt)
            sector = self._sector(nxt)
            entries = struct.unpack(
                f"<{self.sector_size // 4}I", sector)
            difat.extend(entries[:-1])
            nxt = entries[-1]
        self.fat: list[int] = []
        for sid in difat:
            if sid >= _END:
                continue
            sector = self._sector(sid)
            self.fat.extend(struct.unpack(
                f"<{self.sector_size // 4}I", sector))
            if len(self.fat) > _MAX_ENTRIES * 4:
                raise AafImportError("AAF illisible : FAT démesurée.")
        if not self.fat:
            raise AafImportError("AAF illisible : aucune FAT.")
        self.minifat: list[int] = []
        for sid in self._chain(first_minifat, self.fat,
                               limit=num_minifat or None):
            sector = self._sector(sid)
            self.minifat.extend(struct.unpack(
                f"<{self.sector_size // 4}I", sector))
        self.entries: list[dict[str, Any]] = []
        for sid in self._chain(first_dir, self.fat,
                               limit=num_dir or None):
            sector = self._sector(sid)
            for off in range(0, self.sector_size, 128):
                self.entries.append(
                    self._dir_entry(sector[off:off + 128]))
                if len(self.entries) > _MAX_ENTRIES:
                    raise AafImportError(
                        "AAF illisible : répertoire démesuré.")
        roots = [e for e in self.entries if e["type"] == 5]
        if len(roots) != 1:
            raise AafImportError(
                "AAF illisible : racine CFB introuvable ou ambiguë.")
        self.root = roots[0]
        self._mini_stream = self._read_chain(
            self.root["start"], self.root["size"], mini=False)
        # Enfants par parcours de l'arbre rouge-noir de chaque storage
        # (left/right/child) ; borné et sans cycle.
        for entry in self.entries:
            entry["children"] = []
        for entry in self.entries:
            if entry["type"] in (1, 5) and entry["child"] < _END:
                stack, seen = [entry["child"]], set()
                while stack:
                    idx = stack.pop()
                    if idx >= len(self.entries) or idx in seen:
                        continue
                    seen.add(idx)
                    child = self.entries[idx]
                    if child["type"] in (1, 2):
                        entry["children"].append(child)
                    for key in ("left", "right"):
                        if child[key] < _END:
                            stack.append(child[key])
                    if len(seen) > _MAX_ENTRIES:
                        raise AafImportError(
                            "AAF illisible : arbre de répertoire "
                            "démesuré.")

    def _sector(self, sid: int) -> bytes:
        start = (sid + 1) * self.sector_size
        sector = self.raw[start:start + self.sector_size]
        if len(sector) != self.sector_size:
            raise AafImportError(
                "AAF tronqué : secteur hors fichier.")
        return sector

    @staticmethod
    def _chain(first: int, table: list[int],
               limit: int | None = None) -> list[int]:
        chain, seen, sid = [], set(), first
        while sid < _END:
            if sid in seen or sid >= len(table):
                raise AafImportError(
                    "AAF illisible : chaîne de secteurs cyclique "
                    "ou hors table.")
            seen.add(sid)
            chain.append(sid)
            if limit is not None and len(chain) > limit:
                raise AafImportError(
                    "AAF illisible : chaîne plus longue que "
                    "l'en-tête ne l'annonce.")
            if len(chain) > _MAX_ENTRIES:
                raise AafImportError(
                    "AAF illisible : chaîne de secteurs démesurée.")
            sid = table[sid]
        return chain

    def _read_chain(self, first: int, size: int, *,
                    mini: bool) -> bytes:
        if size < 0 or size > _MAX_BYTES:
            raise AafImportError("AAF illisible : flux démesuré.")
        if size == 0:
            return b""
        out = bytearray()
        if mini:
            for sid in self._chain(first, self.minifat):
                start = sid * self.mini_size
                out += self._mini_stream[start:start + self.mini_size]
                if len(out) >= size:
                    break
        else:
            for sid in self._chain(first, self.fat):
                out += self._sector(sid)
                if len(out) >= size:
                    break
        if len(out) < size:
            raise AafImportError("AAF tronqué : flux incomplet.")
        return bytes(out[:size])

    @staticmethod
    def _dir_entry(raw: bytes) -> dict[str, Any]:
        name_len = struct.unpack_from("<H", raw, 64)[0]
        name = ""
        if 2 <= name_len <= 64:
            name = raw[:name_len - 2].decode("utf-16le", "replace")
        left, right, child = struct.unpack_from("<III", raw, 68)
        start = struct.unpack_from("<I", raw, 116)[0]
        size = struct.unpack_from("<Q", raw, 120)[0]
        return {"name": name, "type": raw[66], "left": left,
                "right": right, "child": child,
                "clsid": raw[80:96], "start": start,
                "size": size, "children": []}

    def stream(self, entry: dict) -> bytes:
        return self._read_chain(
            entry["start"], entry["size"],
            mini=entry["size"] < self.mini_cutoff)


# ---------------------------------------------------------------------------
# Objets AAF (structured storage)
# ---------------------------------------------------------------------------

def _ul(b: bytes) -> bytes:
    """AUID d'un label SMPTE (même transformation que FilmCraft)."""
    return bytes([b[11], b[10], b[9], b[8], b[13], b[12], b[15],
                  b[14]]) + b[:8]


def _class(xx: int) -> bytes:
    return _ul(bytes([0x06, 0x0E, 0x2B, 0x34, 0x02, 0x06, 0x01, 0x01,
                      0x0D, 0x01, 0x01, 0x01, 0x01, 0x01, xx, 0x00]))


_CLS = {name: _class(xx) for name, xx in {
    "filler": 0x09, "operation_group": 0x0A, "nested_scope": 0x0B,
    "selector": 0x0E, "sequence": 0x0F, "source_clip": 0x11,
    "timecode": 0x14, "transition": 0x17, "content": 0x18,
    "header": 0x2F, "network_locator": 0x32, "composition": 0x35,
    "master": 0x36, "source": 0x37, "event_slot": 0x39,
    "timeline_slot": 0x3B}.items()}
_DDEF = {
    "picture": _ul(bytes.fromhex(
        "060e2b34040101010103020201000000")),
    "sound": _ul(bytes.fromhex(
        "060e2b34040101010103020202000000")),
    "timecode": _ul(bytes.fromhex(
        "060e2b34040101010103020101000000")),
}
# Définitions legacy (GUID pré-SMPTE) lues comme leurs équivalents.
def _guid(d1: int, d2: int, d3: int, d4: bytes) -> bytes:
    return (struct.pack("<IHH", d1, d2, d3) + d4)


_DDEF_LEGACY = {
    _guid(0x6F3C8CE1, 0x6CEF, 0x11D2,
          bytes.fromhex("807d006008143e6f")): "picture",
    _guid(0x78E1EBE1, 0x6CEF, 0x11D2,
          bytes.fromhex("807d006008143e6f")): "sound",
    _guid(0x7F275E81, 0x77E5, 0x11D2,
          bytes.fromhex("807d006008143e6f")): "timecode",
}
_USAGE_TOP = _ul(bytes.fromhex(
    "060e2b34040101010d01010201010700"))


class _Obj:
    __slots__ = ("cls", "props")

    def __init__(self, cls: bytes):
        self.cls = cls
        self.props: dict[int, Any] = {}

    def data(self, pid: int) -> bytes | None:
        value = self.props.get(pid)
        return value if isinstance(value, bytes) else None

    def objs(self, pid: int) -> list["_Obj"]:
        value = self.props.get(pid)
        if isinstance(value, _Obj):
            return [value]
        return value if isinstance(value, list) else []

    def obj(self, pid: int) -> "_Obj | None":
        found = self.objs(pid)
        return found[0] if found else None

    def string(self, pid: int) -> str | None:
        raw = self.data(pid)
        return _utf16(raw) if raw is not None else None

    def integer(self, pid: int) -> int | None:
        raw = self.data(pid)
        if raw is None or len(raw) < 4:
            return None
        if len(raw) >= 8:
            return struct.unpack_from("<q", raw)[0]
        return struct.unpack_from("<i", raw)[0]

    def u32(self, pid: int) -> int | None:
        raw = self.data(pid)
        return struct.unpack_from("<I", raw)[0] \
            if raw is not None and len(raw) >= 4 else None

    def rational(self, pid: int) -> float | None:
        raw = self.data(pid)
        if raw is None or len(raw) < 8:
            return None
        num, den = struct.unpack_from("<ii", raw)
        return num / den if den else None


def _utf16(raw: bytes) -> str:
    return raw.decode("utf-16le", "replace").rstrip("\x00")


class _Reader:
    def __init__(self, cfb: _Cfb):
        self.cfb = cfb
        self.count = 0

    def read(self, entry: dict, depth: int = 0) -> _Obj:
        self.count += 1
        if self.count > _MAX_OBJECTS or depth > 64:
            raise AafImportError(
                "AAF illisible : trop d'objets ou imbrication "
                "démesurée.")
        obj = _Obj(entry["clsid"])
        children = {c["name"]: c for c in entry["children"]}
        props_entry = children.get("properties")
        if props_entry is None or props_entry["type"] != 2:
            return obj
        raw = self.cfb.stream(props_entry)
        if len(raw) < 4 or raw[0] != 0x4C:
            raise AafImportError(
                "AAF illisible : flux properties hors format "
                "(byte order).")
        count = struct.unpack_from("<H", raw, 2)[0]
        head = 4 + count * 6
        if head > len(raw):
            raise AafImportError(
                "AAF tronqué : table des propriétés incomplète.")
        entries = [struct.unpack_from("<HHH", raw, 4 + i * 6)
                   for i in range(count)]
        pos = head
        for pid, form, length in entries:
            value = raw[pos:pos + length]
            if len(value) != length:
                raise AafImportError(
                    "AAF tronqué : valeur de propriété incomplète.")
            pos += length
            obj.props[pid] = self._value(
                entry, children, form, value, depth)
        return obj

    def _value(self, entry, children, form, value, depth):
        if form == 0x82:                      # data
            return bytes(value)
        if form == 0x22:                      # strong reference
            child = children.get(_utf16(value))
            return self.read(child, depth + 1) if child else None
        if form in (0x32, 0x3A):              # strong vector / set
            return self._collection(children, _utf16(value), depth)
        if form == 0x02:                      # weak reference
            if len(value) < 5:
                return None
            key_size = value[4]
            return ("weak", bytes(value[5:5 + key_size]))
        if form in (0x12, 0x1A):              # weak vector / set
            return ("weak_collection", _utf16(value))
        if form == 0x42:                      # data stream
            name = _utf16(value[1:]) if value else ""
            stream = children.get(name)
            return ("stream", self.cfb.stream(stream)
                    if stream is not None and stream["type"] == 2
                    else b"")
        return ("unknown_form", form)

    def _collection(self, children, name, depth):
        prefix = name + "{"
        members = {}
        for child_name, child in children.items():
            if child_name.startswith(prefix) \
                    and child_name.endswith("}") \
                    and child["type"] == 1:
                key = child_name[len(prefix):-1]
                try:
                    members[int(key, 16)] = child
                except ValueError:
                    continue
        order = sorted(members)
        index = children.get(name + " index")
        if index is not None and index["type"] == 2:
            raw = self.cfb.stream(index)
            if len(raw) >= 4:
                count = struct.unpack_from("<I", raw)[0]
                # Vecteur : count, first/last free, puis clés u32.
                # Set : en-tête plus long ; on ne retient l'ordre
                # d'index que s'il couvre exactement les membres.
                keys = []
                for off in (12, 4):
                    keys = [struct.unpack_from("<I", raw, off + i * 4)[0]
                            for i in range(count)
                            if off + i * 4 + 4 <= len(raw)]
                    if len(keys) == count and set(keys) == set(members):
                        order = keys
                        break
        return [self.read(members[k], depth + 1) for k in order]


# ---------------------------------------------------------------------------
# Extraction composition -> timeline normalisée
# ---------------------------------------------------------------------------

def _data_def(obj: _Obj) -> str | None:
    value = obj.props.get(0x0201)
    if isinstance(value, tuple) and value and value[0] == "weak":
        key = value[1]
        for name, auid in _DDEF.items():
            if key == auid:
                return name
        return _DDEF_LEGACY.get(key)
    return None


def _locator_name(mob: _Obj) -> str | None:
    """Nom de fichier du locator d'essence d'un SourceMob."""
    essence = mob.obj(0x4701)
    if essence is None:
        return None
    for locator in essence.objs(0x2F01):
        url = locator.string(0x4001)
        if url:
            name = unquote(url.replace("\\", "/").rstrip("/"))
            return name.rsplit("/", 1)[-1] or None
    return None


def parse_aaf(raw: bytes) -> dict[str, Any]:
    """Parse un AAF ; retourne la timeline normalisée + pertes.

    ``{name, tracks: [{name, kind, clips: [{name, media, start_ms,
    duration_ms, source_in_ms, speed}]}], losses, clip_count,
    duration_ms, mob_count}`` — même forme que les parseurs
    OTIO/EDL/FCPXML de ``interchange_import``.
    """
    cfb = _Cfb(raw)
    reader = _Reader(cfb)
    root = reader.read(cfb.root)
    header = root.obj(0x0002)
    if header is None or header.cls != _CLS["header"]:
        # Repli : storage Header-* direct sous la racine.
        header = None
        for child in cfb.root["children"]:
            if child["name"].startswith("Header") \
                    and child["type"] == 1:
                header = reader.read(child)
                break
    if header is None:
        raise AafImportError(
            "AAF illisible : en-tête (Header) introuvable, ce "
            "conteneur CFB n'est pas un AAF.")
    content = header.obj(0x3B03)
    if content is None:
        raise AafImportError(
            "AAF illisible : ContentStorage introuvable.")
    mobs = content.objs(0x1901)
    if not mobs:
        raise AafImportError("AAF sans aucun mob : rien à importer.")
    by_id: dict[bytes, _Obj] = {}
    for mob in mobs:
        mob_id = mob.data(0x4401)
        if mob_id:
            by_id[mob_id[:32]] = mob
    compositions = [m for m in mobs if m.cls == _CLS["composition"]]
    if not compositions:
        raise AafImportError(
            "AAF sans CompositionMob : aucune timeline à importer.")
    top = [m for m in compositions
           if (m.data(0x4408) or b"")[:16] == _USAGE_TOP]
    composition = (top or compositions)[0]
    losses: list[str] = []
    if len(compositions) > 1:
        losses.append(
            f"{len(compositions) - 1} composition(s) imbriquée(s) "
            "non importée(s) comme timeline séparée (clips qui les "
            "référencent nommés par leur mob).")

    def media_for(source_id, slot_id=None, seen=frozenset()):
        """(nom, média, offset source unités, edit rate source).

        Chaîne Composition -> MasterMob -> SourceMob : le
        ``start_time`` de chaque maillon s'additionne (handles du
        master inclus), dans l'edit rate du slot référencé.
        """
        mob = by_id.get(source_id or b"")
        if mob is None or id(mob) in seen:
            return None, None, 0, None
        seen = seen | {id(mob)}
        name = mob.string(0x4402)
        media = _locator_name(mob)
        slots = mob.objs(0x4403)
        slot = next((s for s in slots
                     if slot_id is not None
                     and s.u32(0x4801) == slot_id), None) \
            or (slots[0] if slots else None)
        rate = slot.rational(0x4B01) if slot is not None else None
        if media is not None or slot is None:
            return name, media, 0, rate
        segment = slot.obj(0x4803)
        for clip in _source_clips(segment, losses, depth=0):
            sub_name, sub_media, sub_offset, sub_rate = media_for(
                clip.data(0x1101), clip.u32(0x1102), seen)
            if sub_media:
                return (name or sub_name, sub_media,
                        (clip.integer(0x1201) or 0) + sub_offset,
                        rate or sub_rate)
        return name, media, 0, rate

    tracks, clip_total, duration_ms = [], 0, 0
    for slot in composition.objs(0x4403):
        if slot.cls not in (_CLS["timeline_slot"],
                            _CLS["event_slot"]):
            continue
        segment = slot.obj(0x4803)
        if segment is None:
            continue
        rate = slot.rational(0x4B01) or slot.rational(0x4901)
        kind_def = _data_def(segment)
        if kind_def == "timecode" or segment.cls == _CLS["timecode"]:
            tc_obj = segment
            if segment.cls == _CLS["sequence"]:
                tc_obj = next(
                    (c for c in segment.objs(0x1001)
                     if c.cls == _CLS["timecode"]), segment)
            tc = tc_obj.integer(0x1501)
            fps = tc_obj.u32(0x1502)
            losses.append(
                f"Piste timecode non importée comme piste "
                f"(départ {tc}, {fps} ips).")
            continue
        if not rate or rate <= 0:
            losses.append(
                f"Slot {slot.string(0x4802) or slot.u32(0x4801)} "
                "sans edit rate : piste ignorée.")
            continue
        origin = slot.integer(0x4B02) or 0
        clips, cursor = [], origin
        components = segment.objs(0x1001) \
            if segment.cls == _CLS["sequence"] else [segment]
        for component in components:
            length = component.integer(0x0202) or 0
            if component.cls == _CLS["filler"]:
                cursor += length
                continue
            if component.cls == _CLS["transition"]:
                losses.append(
                    "Transition AAF non convertie (durée "
                    f"{length} unités) : coupe franche à sa place.")
                continue
            for clip in _source_clips(component, losses, depth=0):
                clip_len = length or clip.integer(0x0202) or 0
                if clip_len <= 0:
                    losses.append("Clip AAF de durée nulle ignoré.")
                    continue
                name, media, extra_offset, source_rate = media_for(
                    clip.data(0x1101), clip.u32(0x1102))
                start_ms = round(cursor * 1000 / rate)
                dur_ms = round(clip_len * 1000 / rate)
                source_in = (clip.integer(0x1201) or 0) + extra_offset
                rate_in = source_rate or rate
                clips.append({
                    "name": (name or media or "Clip AAF")[:200],
                    "media": media,
                    "start_ms": max(0, start_ms),
                    "duration_ms": dur_ms,
                    "source_in_ms": max(
                        0, round(source_in * 1000 / rate_in)),
                    "speed": 1.0})
                clip_total += 1
                if clip_total > _MAX_CLIPS:
                    raise AafImportError(
                        "AAF : plus de 10000 clips, refusé.")
                duration_ms = max(duration_ms, start_ms + dur_ms)
                cursor += clip_len
                break
            else:
                if length:
                    cursor += length
        track_kind = {"sound": "Audio", "picture": "Video"}.get(
            kind_def or "", "Video")
        if clips and kind_def is None:
            # Déduire du premier clip résolu si le segment ne déclare
            # pas sa définition de données.
            track_kind = "Audio" if any(
                (c["media"] or "").lower().endswith(
                    (".wav", ".aif", ".aiff", ".mp3", ".flac"))
                for c in clips) else "Video"
        tracks.append({
            "name": (slot.string(0x4802)
                     or f"Piste {slot.u32(0x4801) or len(tracks) + 1}"
                     )[:200],
            "kind": track_kind, "clips": clips,
            "edit_rate": rate})
    if clip_total == 0:
        raise AafImportError(
            "AAF : aucun clip importable dans la composition.")
    return {
        "name": (composition.string(0x4402)
                 or "Import AAF")[:200],
        "tracks": tracks, "losses": losses[:100],
        "clip_count": clip_total, "duration_ms": duration_ms,
        "mob_count": len(mobs)}


def _source_clips(component: _Obj | None, losses: list[str],
                  depth: int) -> list[_Obj]:
    """SourceClips d'un composant (OperationGroup/Selector déballés)."""
    if component is None or depth > 16:
        return []
    if component.cls == _CLS["source_clip"]:
        return [component]
    if component.cls == _CLS["operation_group"]:
        out = []
        for segment in component.objs(0x0B02):
            out.extend(_source_clips(segment, losses, depth + 1))
        return out
    if component.cls == _CLS["selector"]:
        selected = component.obj(0x0F01)
        return _source_clips(selected, losses, depth + 1)
    if component.cls == _CLS["sequence"]:
        out = []
        for sub in component.objs(0x1001):
            out.extend(_source_clips(sub, losses, depth + 1))
        return out
    if component.cls == _CLS["nested_scope"]:
        losses.append("NestedScope AAF non déballé : clips ignorés.")
    return []
