"""Agent 139 — médias avancés et archivage (logique pure, non branchée).

1215-1223. Aucune suppression/restauration/sync réelle ici : uniquement des
plans vérifiables (dry-run par défaut, approbation explicite pour détruire,
conflits jamais écrasés, aucun chemin absolu ni secret exposé à l'IA).
Miroirs fermés de l'existant : core/assets.py (revoke sans suppression,
fichier partagé par hash), core/snapshots.py (blobs adressés par contenu,
gc prudent, restore global), core/migrations.py (pas à pas, backup
atomique, MIGRATIONS vide, schéma v1), collab/import_bundle.py (zip en
quarantaine, bornes 2000 fichiers / 512 Mio).
"""
import re
from dataclasses import dataclass, field

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CRED_URL = re.compile(r"^[a-z][a-z0-9+.-]*://[^/@\s]+@", re.I)
STORAGE_KINDS = {"copied", "bundle", "snapshot", "quarantine", "external_ref"}
MAX_TRANSFER_FILES = 2000          # miroir collab/import_bundle.py
MAX_TRANSFER_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True)
class Plan:
    status: str            # ok | refuse
    action: str            # dry_run | approved | noop | conflict | none
    items: tuple = ()
    protected: tuple = ()
    reason: str = ""


def _safe_rel(path) -> bool:
    if not isinstance(path, str) or not path or "\\" in path:
        return False
    parts = path.split("/")
    return not (path.startswith("/") or ".." in parts or ":" in parts[0]
                or _CRED_URL.match(path))


def _valid_manifest(manifest) -> bool:
    return isinstance(manifest, dict) and all(
        _safe_rel(p) and isinstance(h, str) and _SHA256.match(h)
        for p, h in manifest.items())


# 1215 — Suppression des ressources inutilisées
def referenced_asset_ids(document: dict) -> set:
    """Assets réellement utilisés (clips, générations IA). Inverse de
    bundle.find_orphans, qui signale les références pendantes."""
    refs = set()
    if not isinstance(document, dict):
        return refs
    for tl in document.get("timelines", []) or []:
        if isinstance(tl, dict):
            for clip in tl.get("clips", []) or []:
                if isinstance(clip, dict) and clip.get("asset"):
                    refs.add(clip["asset"])
    for gen in document.get("ai_generations", []) or []:
        if isinstance(gen, dict) and gen.get("output_asset"):
            refs.add(gen["output_asset"])
    return refs


def plan_unused_cleanup(assets, document, *, other_project_hashes=(),
                        approved=False) -> Plan:
    """Candidats = non référencés ET hash non partagé avec un autre projet
    (assets.py: le fichier copié peut être partagé par hash). Sans
    approbation explicite : dry-run seulement, rien n'est supprimé."""
    refs = referenced_asset_ids(document)
    shared = set(other_project_hashes)
    candidates, protected = [], []
    for a in assets or []:
        if not isinstance(a, dict) or not a.get("asset_id"):
            return Plan("refuse", "none", reason="asset mal formé")
        if a["asset_id"] in refs or a.get("sha256") in shared:
            protected.append(a["asset_id"])
        else:
            candidates.append(a["asset_id"])
    if not approved:
        return Plan("ok", "dry_run", tuple(sorted(candidates)),
                    tuple(sorted(protected)),
                    "rapport seulement : suppression sur approbation")
    return Plan("ok", "approved", tuple(sorted(candidates)),
                tuple(sorted(protected)),
                "suppression autorisée des seuls candidats non protégés")


# 1216 — Historique de localisation des fichiers
def location_history_entry(asset_id: str, storage_kind: str, at: str) -> Plan:
    """Historique sans chemin : type de stockage fermé + horodatage.
    Un chemin absolu ou une URL à identifiant n'entre jamais dans
    l'historique exposé à l'IA (assets.py ne sérialise aucun chemin)."""
    if not asset_id or storage_kind not in STORAGE_KINDS or not at:
        return Plan("refuse", "none",
                    reason="asset/type de stockage/horodatage invalide")
    if "/" in asset_id or "\\" in asset_id or _CRED_URL.match(asset_id):
        return Plan("refuse", "none", reason="chemin ou secret interdit")
    return Plan("ok", "dry_run", (f"{asset_id}:{storage_kind}:{at}",),
                reason="entrée d'historique sans chemin")


# 1217/1218 — Synchronisation et gestion de plusieurs bibliothèques
def plan_library_sync(local: dict, remote: dict) -> Plan:
    """Diff par hash : ajouts des deux côtés, même id/hash différent =
    conflit jamais écrasé, aucune suppression propagée automatiquement."""
    if not _valid_manifest(local) or not _valid_manifest(remote):
        return Plan("refuse", "none", reason="manifeste invalide")
    conflicts = tuple(sorted(p for p in local.keys() & remote.keys()
                               if local[p] != remote[p]))
    if conflicts:
        return Plan("ok", "conflict", conflicts,
                    reason="conflits à trancher par l'utilisateur")
    moves = tuple(sorted([f"push:{p}" for p in local.keys() - remote.keys()]
                         + [f"pull:{p}" for p in remote.keys() - local.keys()]))
    return Plan("ok", "dry_run" if moves else "noop", moves,
                reason="aucune suppression propagée")


def validate_libraries(libraries) -> Plan:
    """Plusieurs bibliothèques : ids uniques, un asset dans une seule
    bibliothèque (miroir du scoping project_id d'assets.py)."""
    seen_ids, seen_assets = set(), set()
    for lib in libraries or []:
        if not isinstance(lib, dict) or not lib.get("library_id"):
            return Plan("refuse", "none", reason="bibliothèque mal formée")
        if lib["library_id"] in seen_ids:
            return Plan("refuse", "none", reason="library_id en double")
        seen_ids.add(lib["library_id"])
        for asset_id in lib.get("asset_ids", []) or []:
            if asset_id in seen_assets:
                return Plan("refuse", "none",
                            reason=f"asset dans deux bibliothèques: {asset_id}")
            seen_assets.add(asset_id)
    if not seen_ids:
        return Plan("refuse", "none", reason="aucune bibliothèque")
    return Plan("ok", "dry_run", tuple(sorted(seen_ids)))


# 1219/1220 — Sauvegarde incrémentale / différentielle
def plan_backup(current: dict, reference: dict, *, mode: str) -> Plan:
    """Incrémentale : diff vs sauvegarde précédente. Différentielle : diff
    vs dernière complète. Même calcul, référence différente — le mode est
    fermé pour ne jamais confondre les deux chaînes de restauration."""
    if mode not in ("incremental", "differential"):
        return Plan("refuse", "none", reason="mode de sauvegarde inconnu")
    if not _valid_manifest(current) or not _valid_manifest(reference):
        return Plan("refuse", "none", reason="manifeste invalide")
    changed = tuple(sorted(p for p, h in current.items()
                             if reference.get(p) != h))
    return Plan("ok", "dry_run" if changed else "noop", changed,
                reason=f"{mode}: seuls les fichiers modifiés sont copiés")


# 1221 — Restauration sélective
def plan_selective_restore(manifest: dict, selected) -> Plan:
    """Sélection strictement incluse dans le manifeste vérifié par hash ;
    inconnu ou vide = refus (snapshots.restore ne restaure que tout)."""
    if not _valid_manifest(manifest):
        return Plan("refuse", "none", reason="manifeste invalide")
    chosen = tuple(sorted(set(selected or ())))
    if not chosen:
        return Plan("refuse", "none", reason="sélection vide")
    unknown = [p for p in chosen if p not in manifest]
    if unknown:
        return Plan("refuse", "none", tuple(unknown),
                    reason="fichier absent du manifeste")
    return Plan("ok", "dry_run", chosen,
                reason="hash de chaque fichier revérifié avant écriture")


# 1222 — Migration des projets
def classify_migration(from_version, to_version, registered) -> Plan:
    """Miroir migrations.py : pas à pas, jamais de saut, fichier plus
    récent refusé, maillon manquant refusé (MIGRATIONS vide, v1 courant)."""
    if not all(isinstance(v, int) and v >= 1
               for v in (from_version, to_version)):
        return Plan("refuse", "none", reason="version invalide")
    if from_version > to_version:
        return Plan("refuse", "none",
                    reason="projet plus récent que le build : refusé intact")
    if from_version == to_version:
        return Plan("ok", "noop", reason="déjà à la version cible")
    steps = tuple(range(from_version, to_version))
    missing = [v for v in steps if v not in set(registered or ())]
    if missing:
        return Plan("refuse", "none", tuple(str(v) for v in missing),
                    reason="chaîne de migration incomplète")
    return Plan("ok", "dry_run", tuple(f"v{v}->v{v+1}" for v in steps),
                reason="backup atomique avant migration")


# 1223 — Transfert de projets entre ordinateurs
def validate_transfer_manifest(entries) -> Plan:
    """Manifeste d'export symétrique de l'import en quarantaine existant :
    chemins relatifs sûrs, hash sha256, doublons refusés, bornes collab."""
    entries = list(entries or [])
    if not entries or len(entries) > MAX_TRANSFER_FILES:
        return Plan("refuse", "none", reason="nombre de fichiers hors bornes")
    seen, total = set(), 0
    for e in entries:
        if not isinstance(e, dict) or not _safe_rel(e.get("path")) \
                or not _SHA256.match(str(e.get("sha256", ""))) \
                or not isinstance(e.get("size"), int) or e["size"] < 0:
            return Plan("refuse", "none", reason="entrée de transfert invalide")
        if e["path"] in seen:
            return Plan("refuse", "none", reason="chemin en double")
        seen.add(e["path"])
        total += e["size"]
    if total > MAX_TRANSFER_BYTES:
        return Plan("refuse", "none", reason="transfert trop gros")
    return Plan("ok", "dry_run", tuple(sorted(seen)),
                reason="import en quarantaine + hash revérifiés à l'arrivée")
