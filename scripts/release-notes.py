#!/usr/bin/env python3
"""Génère les notes d'une pré-release de TEST YourCut — alpha, NON SIGNÉE.

Pourquoi ce script : la pré-release v0.1.0-test a été publiée avec le
modèle brut de docs/release-test-notes.md, placeholders `<…>` compris.
Ce générateur rend ce cas impossible : il ne produit que des notes
complètes, à partir de valeurs réelles passées en arguments, et refuse
toute sortie contenant encore un placeholder.

Honnêteté (skill evidence-based-completion) :
- seules les plateformes dont on fournit l'empreinte SHA256 réelle sont
  annoncées comme présentes ; une plateforme sans empreinte est dite
  ABSENTE de la pré-release, jamais promise ;
- commit de build, run CI et lancement réel sont facultatifs : absents,
  ils sont écrits « non renseigné » / « non vérifié », jamais inventés ;
- alpha + non signé + avertissements SmartScreen/Gatekeeper sont
  toujours présents, pour les plateformes réellement fournies.

Ce script ne publie rien : il écrit des notes (stdout ou --out).
La publication GitHub reste une étape séparée et manuelle.

Exemples :
  scripts/release-notes.py --version 0.1.0-test \
      --linux-sha256 <64 hex> --macos-sha256 <64 hex> \
      --extra-asset yourcut-shorts-phase0.mp4=<64 hex> \
      --out docs/release-notes-v0.1.0-test.md
  scripts/release-notes.py --check docs/release-notes-v0.1.0-test.md
"""
import argparse
import re
import sys

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
RUN_URL_RE = re.compile(
    r"^https://github\.com/[\w.-]+/[\w.-]+/actions/runs/\d+$")
# Placeholder de modèle : <…>, <version>, <sha complet>, etc.
PLACEHOLDER_RE = re.compile(r"<[^<>\n]{0,80}>")

PLATFORMS = {
    "linux": {
        "label": "Linux x86_64",
        "asset": "yourcut-{v}-linux-x86_64.tar.gz",
        "warning": "tarball, aucune signature ; vérifiez l'empreinte SHA256.",
        "verify": "sha256sum -c SHA256SUMS",
    },
    "windows": {
        "label": "Windows x86_64",
        "asset": "yourcut-{v}-windows-x86_64-non-signe.msi",
        "warning": ("pas de certificat Authenticode → avertissement "
                    "SmartScreen (« Informations complémentaires » → "
                    "« Exécuter quand même », uniquement si l'empreinte "
                    "SHA256 ci-dessous correspond)."),
        "verify": None,  # PowerShell, traité à part
    },
    "macos": {
        "label": "macOS arm64",
        "asset": "yourcut-{v}-macos-arm64-non-signe.dmg",
        "warning": ("ni signature ni notarisation → blocage Gatekeeper au "
                    "premier lancement (Réglages Système → Confidentialité "
                    "et sécurité → « Ouvrir quand même », macOS 15+)."),
        "verify": "shasum -a 256 -c SHA256SUMS",
    },
}


def fail(msg):
    print(f"ERREUR release-notes: {msg}", file=sys.stderr)
    sys.exit(1)


def check_no_placeholder(text, where):
    m = PLACEHOLDER_RE.search(text)
    if m:
        fail(f"placeholder {m.group(0)!r} encore présent dans {where} — "
             "remplacer par la valeur réelle du run, ou ne pas publier.")


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", metavar="FICHIER",
                   help="valider des notes existantes, ne rien générer")
    p.add_argument("--version", help="version des notes, ex. 0.1.0-test")
    p.add_argument("--linux-sha256")
    p.add_argument("--windows-sha256")
    p.add_argument("--macos-sha256")
    p.add_argument("--extra-asset", action="append", default=[],
                   metavar="NOM=SHA256",
                   help="asset supplémentaire réel (répétable)")
    p.add_argument("--commit", help="SHA complet (40 hex) du commit construit")
    p.add_argument("--run-url", help="URL du run GitHub Actions")
    p.add_argument("--launch-verified", metavar="TEXTE",
                   help="lancement réel prouvé : plateforme + appareil + date")
    p.add_argument("--out", help="fichier de sortie (défaut : stdout)")
    return p.parse_args(argv)


def validate_notes(text, where):
    """Contrôles minimaux d'honnêteté sur des notes prêtes à publier."""
    check_no_placeholder(text, where)
    # Placeholders textuels sans chevrons : même refus, jamais publiés.
    m = re.search(r"\b(TODO|FIXME|XXX|À REMPLIR|A REMPLIR)\b", text, re.I)
    if m:
        fail(f"{where} : placeholder textuel {m.group(0)!r} encore présent — "
             "remplacer par la valeur réelle du run, ou ne pas publier.")
    low = text.lower()
    for needle, why in [
        ("alpha", "le statut alpha doit être dit"),
        ("non sign", "le caractère non signé doit être dit"),
        ("sha256", "les empreintes SHA256 doivent être présentes"),
        ("pas une version stable", "ne pas présenter l'alpha comme stable"),
    ]:
        if needle not in low:
            fail(f"{where} : « {needle} » absent — {why}.")
    if not re.search(r"\b[0-9a-f]{64}\b", text):
        fail(f"{where} : aucune empreinte SHA256 complète (64 hex).")
    # Un asset annoncé présent doit porter SON empreinte sur sa ligne
    # SHA256SUMS et son avertissement non signé propre à la plateforme.
    # Un MSI sans SmartScreen/Get-FileHash/empreinte appariée ne passe pas :
    # c'est exactement l'annonce Windows malhonnête à empêcher.
    for ext, needles in [
        (".msi", [("smartscreen", "avertissement SmartScreen du MSI non signé"),
                  ("authenticode", "absence de certificat Authenticode du MSI"),
                  ("get-filehash", "commande de vérification Windows Get-FileHash")]),
        (".dmg", [("gatekeeper", "avertissement Gatekeeper du DMG non signé"),
                  ("notarisation", "absence de notarisation du DMG")]),
        (".tar.gz", []),
        # Assets supplémentaires et autres canaux : même règle, une
        # empreinte appariée par fichier annoncé (mp4 de test compris).
        (".mp4", []), (".zip", []), (".deb", []), (".rpm", []),
        (".appimage", []), (".flatpak", []),
    ]:
        assets = set(re.findall(r"[\w.-]+" + re.escape(ext) + r"\b",
                                text, re.I))
        for asset in assets:
            if not re.search(r"\b[0-9a-f]{64}\s+" + re.escape(asset) + r"\b", text):
                fail(f"{where} : asset {asset} annoncé sans empreinte "
                     "SHA256 appariée (ligne « <64 hex>  <asset> » requise, "
                     "recopiée depuis l'asset réel).")
            for needle, why in needles:
                if needle not in low:
                    fail(f"{where} : {asset} annoncé mais « {needle} » "
                         f"absent — {why} doit être dit.")
    # Lignes SHA256SUMS : ni asset en double, ni même empreinte recopiée
    # pour deux assets distincts (copier-coller d'une autre plateforme).
    seen_assets, seen_digests = set(), {}
    for digest, asset in re.findall(
            r"^([0-9a-f]{64})\s+([\w.-]+)\s*$", text, re.M):
        if asset in seen_assets:
            fail(f"{where} : asset {asset} en double dans les empreintes.")
        if digest in seen_digests:
            fail(f"{where} : même empreinte SHA256 pour "
                 f"{seen_digests[digest]} et {asset} — recopier chaque "
                 "empreinte depuis son asset réel.")
        seen_assets.add(asset)
        seen_digests[digest] = asset
    # Cohérence version du titre / version des assets yourcut-X.Y.Z-* :
    # des notes 0.2.0 ne doivent pas annoncer les installeurs 0.1.0.
    title = re.search(r"^#.*?\b(\d+\.\d+\.\d+)(?:-[0-9A-Za-z.-]+)?\b",
                      text, re.M)
    if title:
        for asset_version in set(re.findall(
                r"\byourcut-(\d+\.\d+\.\d+)-", text)):
            if asset_version != title.group(1):
                fail(f"{where} : titre en {title.group(1)} mais asset "
                     f"yourcut-{asset_version}-* annoncé — notes et "
                     "installeurs de versions différentes.")


def generate(args):
    if not args.version or not VERSION_RE.match(args.version):
        fail(f"version invalide: {args.version!r} (X.Y.Z[-suffixe] requis)")
    # Le nom d'asset suit la version numérique des installeurs (0.1.0),
    # même si les notes portent un suffixe de test (0.1.0-test).
    asset_version = args.version.split("-", 1)[0]

    present, absent = {}, []
    for key, spec in PLATFORMS.items():
        digest = getattr(args, f"{key}_sha256")
        if digest is None:
            absent.append(spec["label"])
            continue
        digest = digest.lower()
        if not SHA256_RE.match(digest):
            fail(f"--{key}-sha256 invalide: {digest!r} (64 hex requis, "
                 "copier l'empreinte réelle de l'asset publié)")
        present[key] = (spec, spec["asset"].format(v=asset_version), digest)
    if not present:
        fail("aucune plateforme fournie : donner au moins un "
             "--<plateforme>-sha256 réel, sinon il n'y a rien à annoncer.")

    extras = []
    for item in args.extra_asset:
        name, sep, digest = item.partition("=")
        if not sep or not name or "/" in name or not SHA256_RE.match(digest.lower()):
            fail(f"--extra-asset invalide: {item!r} (NOM=SHA256 64 hex)")
        check_no_placeholder(name, "--extra-asset")
        extras.append((name, digest.lower()))

    if args.commit and not COMMIT_RE.match(args.commit.lower()):
        fail(f"--commit invalide: {args.commit!r} (SHA complet 40 hex, "
             "pas un préfixe)")
    if args.run_url and not RUN_URL_RE.match(args.run_url):
        fail(f"--run-url invalide: {args.run_url!r} "
             "(https://github.com/<owner>/<repo>/actions/runs/<id>)")
    if args.launch_verified:
        check_no_placeholder(args.launch_verified, "--launch-verified")

    lines = []
    lines.append(f"# YourCut AI by Quantum {args.version} — alpha de test, NON SIGNÉE")
    lines.append("")
    lines.append("**Ceci est une alpha de test, pas une version stable.** Elle sert à")
    lines.append("vérifier que les installeurs se construisent et s'installent. Ne montez")
    lines.append("pas un projet irremplaçable uniquement dans YourCut : gardez vos médias")
    lines.append("originaux et une copie de vos projets ailleurs.")
    lines.append("")
    lines.append("**Installeurs non signés :**")
    lines.append("")
    for spec, _asset, _digest in present.values():
        lines.append(f"- **{spec['label']}** : {spec['warning']}")
    for label in absent:
        lines.append(f"- **{label}** : **absent de cette pré-release** — aucun "
                     "installeur pour cette plateforme ici, ne le cherchez pas "
                     "ailleurs ; il sera annoncé quand il existera réellement.")
    lines.append("")
    lines.append("Ne récupérez ces fichiers que depuis cette page du dépôt officiel")
    lines.append("`deathminecraftyt-a11y/YourCut-ai`, et vérifiez toujours l'empreinte")
    lines.append("SHA256 avant d'installer (voir plus bas).")
    lines.append("")
    lines.append("**Ce qui est dedans** : les trois applications Montage, Effets et Audio")
    lines.append("(base FilmCraft/EffectCraft/SoundCraft modifiée, voir `NOTICE` et")
    lines.append("`docs/MODIFICATIONS-CRAFT.md`), leurs CLI (`yourcut-montage-cli`,")
    lines.append("`yourcut-effets-cli`, `yourcut-audio-cli`), le logo Y Nova Cut et la")
    lines.append("documentation des licences (`LICENSE`, `NOTICE`, `LICENSES/`).")
    lines.append("")
    lines.append("**Limites connues de cette alpha (honnêtes) :**")
    lines.append("")
    lines.append("- Écrans, noms internes et comportements hérités de la base technique")
    lines.append("  peuvent encore apparaître ; le style Quantum n'est pas fini partout.")
    lines.append("- Le serveur MCP local sait lire un projet ; les écritures par IA")
    lines.append("  approuvées de bout en bout ne sont pas encore prouvées dans")
    lines.append("  l'installeur, et le branchement au MCP Quantum unique n'est pas")
    lines.append("  annoncé comme disponible dans cette pré-release.")
    lines.append("- Les moteurs externes (FFmpeg, Blender, MLT, OBS…) sont des processus")
    lines.append("  séparés, optionnels selon le module, et tous ne sont pas prouvés de")
    lines.append("  bout en bout.")
    lines.append("- Interface tablette/téléphone non prouvée sur appareil réel.")
    lines.append("- Aucune capture d'écran dans ces notes : nous publierons de vraies")
    lines.append("  captures des écrans réels, pas des maquettes.")
    lines.append("")
    lines.append("**Preuves de ce build** :")
    lines.append("")
    if args.commit:
        lines.append(f"- Commit construit : `{args.commit.lower()}`")
    else:
        lines.append("- Commit construit : non renseigné dans ces notes "
                     "(ne pas deviner : vérifier le tag et le run).")
    if args.run_url:
        lines.append(f"- Run GitHub Actions « Release test » : {args.run_url} "
                     f"(déclenché manuellement, version {asset_version})")
    else:
        lines.append("- Run GitHub Actions « Release test » : non renseigné "
                     "dans ces notes.")
    lines.append("- Preuve CI par plateforme : binaires GUI+CLI produits, CLI")
    lines.append("  principal répond (`--version` ou `--help`). Le GUI n'est pas")
    lines.append("  lancé en CI (pas d'écran) : le lancement réel se vérifie sur")
    lines.append("  appareil.")
    if args.launch_verified:
        lines.append(f"- Lancement réel vérifié : {args.launch_verified}")
    else:
        lines.append("- Lancement réel vérifié : **non vérifié** sur appareil "
                     "réel à la publication de ces notes.")
    lines.append("")
    lines.append("### Assets de cette pré-release")
    lines.append("")
    lines.append("| Plateforme | Asset |")
    lines.append("|---|---|")
    for spec, asset, _digest in present.values():
        lines.append(f"| {spec['label']} | `{asset}` |")
    for label in absent:
        lines.append(f"| {label} | absent de cette pré-release |")
    for name, _digest in extras:
        lines.append(f"| Asset supplémentaire | `{name}` |")
    lines.append("")
    lines.append("### Empreintes SHA256")
    lines.append("")
    lines.append("```text")
    for _spec, asset, digest in present.values():
        lines.append(f"{digest}  {asset}")
    for name, digest in extras:
        lines.append(f"{digest}  {name}")
    lines.append("```")
    lines.append("")
    lines.append("Vérifier avant d'installer :")
    lines.append("")
    for key, (spec, asset, _digest) in present.items():
        if key == "windows":
            lines.append("```powershell")
            lines.append("# Windows (comparer avec la ligne ci-dessus)")
            lines.append(f"Get-FileHash .\\{asset} -Algorithm SHA256")
            lines.append("```")
        else:
            lines.append("```sh")
            lines.append(f"# {spec['label']}")
            lines.append(spec["verify"])
            lines.append("```")
        lines.append("")
    lines.append("Si l'empreinte ne correspond pas : ne pas installer, re-télécharger")
    lines.append("depuis cette page, et signaler le problème.")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    args = parse_args(argv)
    if args.check:
        try:
            with open(args.check, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            fail(f"lecture {args.check} impossible: {exc}")
        validate_notes(text, args.check)
        print(f"OK {args.check} : aucun placeholder, alpha/non signé/"
              "SHA256 présents.")
        return 0
    text = generate(args)
    validate_notes(text, "notes générées")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"Notes écrites dans {args.out} (rien n'est publié).")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
