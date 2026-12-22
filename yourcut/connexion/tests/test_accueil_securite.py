"""Tests sécurité/QA de l'accueil/connexion YourCut (agent 3, 2026-12-21).

Invariants verrouillés (voir docs/connexion/accueil-securite-qa.md) :
- aucun mot de passe dans l'app (ni champ, ni modèle, ni sérialisation) ;
- un e-mail/nom « admin » pré-rempli ou affiché ne donne AUCUN privilège
  local : pas de rôle dans le modèle, pas de scope admin, un état restauré
  avec role/email/is_admin est refusé ;
- le rôle admin, s'il existe un jour, ne peut venir que d'une confirmation
  serveur (scopes renvoyés par le backend, sous-ensemble de la demande) ;
- OAuth PKCE S256 vers le domaine d'auth Quantum unique, codé en dur ;
- continuer sans compte = état déconnecté local, aucun scope, aucun envoi
  (le prototype n'importe aucun module réseau) ;
- aucun secret dans le code des zones accueil/connexion.

Lecture seule sur yourcut/web/ (zone d'une autre équipe) : scans statiques
uniquement, aucun fichier web n'est modifié par ces tests.
"""
import ast
import json
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

from yourcut.connexion import (
    BackendFactice, Compte, DonneeInvalide, EtatConnexion, ServiceConnexion,
    StatutConnexion,
)
from yourcut.connexion.modele import SERVICES_DEFAUT

RACINE = Path(__file__).resolve().parents[3]
T0 = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
DEMANDE = {"yourcut": {"profil:lire", "projets:lire"}}

MOTIFS_SECRET = [
    r"sk-[A-Za-z0-9_-]{16,}",
    r"ghp_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"xox[bap]-[A-Za-z0-9-]{10,}",
    r"client_secret\s*[:=]\s*[\"'][^\"']+[\"']",
]


def _cles_recursives(obj):
    if isinstance(obj, dict):
        for cle, valeur in obj.items():
            yield str(cle).lower()
            yield from _cles_recursives(valeur)
    elif isinstance(obj, (list, tuple)):
        for valeur in obj:
            yield from _cles_recursives(valeur)


def _sources_connexion():
    dossier = RACINE / "yourcut" / "connexion"
    return [p for p in sorted(dossier.glob("*.py"))]


class Horloge:
    def __call__(self):
        return T0


def mock_env_sans_client():
    import os
    from unittest import mock
    return mock.patch.dict(os.environ, {
        "YOURCUT_OAUTH_CLIENT_ID": "",
        "YOURCUT_OAUTH_REDIRECT_URI": "",
        "YOURCUT_PREFILL_EMAIL": "",
    })


def _service(backend=None):
    return ServiceConnexion(backend=backend, horloge=Horloge())


class TestAucunMotDePasseApp(unittest.TestCase):
    def test_modele_sans_champ_mot_de_passe(self):
        # Ni Compte, ni l'état, ni la vue ne portent de mot de passe.
        self.assertEqual(set(Compte.__dataclass_fields__), {"id", "nom_affiche"})
        vue = _service().vue_interface()
        interdites = {"password", "mot_de_passe", "passwd", "pwd"}
        self.assertFalse(interdites & set(_cles_recursives(vue)))

    def test_serialisation_avec_mot_de_passe_refusee(self):
        svc = _service()
        code = svc.demarrer_appairage(DEMANDE)
        svc.confirmer_appairage(code)
        base = svc.etat.vers_dict()
        for cle in ("password", "mot_de_passe", "token", "secret"):
            with self.assertRaises(DonneeInvalide, msg=cle):
                EtatConnexion.depuis_dict({**base, cle: "x"})

    def test_web_sans_champ_mot_de_passe(self):
        html = (RACINE / "yourcut" / "web" / "index.html").read_text(
            encoding="utf-8")
        self.assertNotRegex(html, r'type\s*=\s*"password"')
        self.assertNotIn("current-password", html)
        self.assertNotIn("new-password", html)


class TestEmailAdminSansPrivilege(unittest.TestCase):
    def test_aucun_scope_admin_dans_le_registre(self):
        for service in SERVICES_DEFAUT:
            for scope in service.scopes_autorises:
                self.assertNotIn("admin", scope, f"{service.id}:{scope}")

    def test_demander_un_scope_admin_refuse_en_bloc(self):
        svc = _service()
        for demande in ({"yourcut": {"admin:tout"}},
                        {"yourcut": {"profil:lire", "admin:lire"}},
                        {"quantum-mcp": {"admin:executer"}}):
            with self.assertRaises(DonneeInvalide, msg=str(demande)):
                svc.demarrer_appairage(demande)
            self.assertIs(svc.etat.statut, StatutConnexion.DECONNECTE)

    def test_compte_nomme_admin_ne_donne_rien_de_plus(self):
        # Même si le backend confirme un compte au nom/id « admin », seuls
        # les scopes demandés et accordés valent ; aucun rôle local.
        backend = BackendFactice(compte=Compte("admin", "admin@exemple.fr"))
        svc = _service(backend=backend)
        code = svc.demarrer_appairage(DEMANDE)
        svc.confirmer_appairage(code)
        self.assertTrue(svc.a_scope("yourcut", "projets:lire"))
        for scope in ("admin:tout", "admin:lire", "projets:ecrire",
                      "publication:publier"):
            self.assertFalse(svc.a_scope("yourcut", scope), scope)
        vue = svc.vue_interface()
        self.assertFalse(
            {"role", "roles", "admin", "is_admin", "email", "courriel"}
            & set(_cles_recursives(vue)))
        self.assertNotIn("admin@exemple.fr", json.dumps(
            svc.etat.vers_dict()["octrois"]))

    def test_etat_restaure_avec_role_ou_email_refuse(self):
        svc = _service()
        code = svc.demarrer_appairage(DEMANDE)
        svc.confirmer_appairage(code)
        base = svc.etat.vers_dict()
        variantes = [
            {**base, "role": "admin"},
            {**base, "is_admin": True},
            {**base, "email": "admin@exemple.fr"},
            {**base, "compte": {**base["compte"], "role": "admin"}},
            {**base, "compte": {**base["compte"],
                                "email": "admin@exemple.fr"}},
            {**base, "octrois": {"yourcut": {
                **base["octrois"]["yourcut"], "scopes": ["admin:tout"]}}},
        ]
        for variante in variantes:
            with self.assertRaises(DonneeInvalide, msg=str(variante)[:90]):
                EtatConnexion.depuis_dict(variante)

    def test_backend_renvoyant_admin_refuse_sans_acces(self):
        # Le serveur ne peut pas non plus injecter un privilège non demandé :
        # scope admin supplémentaire = confirmation refusée en bloc.
        backend = BackendFactice(
            octrois_supplementaires={"yourcut": {"admin:tout"}})
        svc = _service(backend=backend)
        code = svc.demarrer_appairage(DEMANDE)
        with self.assertRaises(DonneeInvalide):
            svc.confirmer_appairage(code)
        self.assertFalse(svc.a_scope("yourcut", "profil:lire"))


class TestContinuerSansCompteLocal(unittest.TestCase):
    def test_deconnecte_aucun_scope_aucun_compte(self):
        svc = _service(backend=BackendFactice(panne=True))
        vue = svc.vue_interface()  # consultation locale, backend en panne
        self.assertEqual(vue["statut"], "deconnecte")
        self.assertIsNone(vue["compte"])
        for service in SERVICES_DEFAUT:
            for scope in service.scopes_autorises:
                self.assertFalse(svc.a_scope(service.id, scope))
        self.assertTrue(all(s["scopes_accordes"] == []
                            for s in vue["services"]))

    def test_prototype_sans_module_reseau(self):
        # « Continuer sans compte, sans envoi » : modèle/accueil/
        # service n'importent ni socket, ni HTTP, ni client réseau.
        # Seul client_natif.py (tâche 2/13) fait du réseau, vers
        # l'issuer épinglé uniquement — vérifié ci-dessous.
        interdits = {"socket", "urllib", "http", "requests", "httpx",
                     "aiohttp", "websocket", "websockets", "ftplib",
                     "smtplib", "subprocess"}
        for chemin in _sources_connexion():
            if chemin.name == "client_natif.py":
                source = chemin.read_text(encoding="utf-8")
                self.assertIn('url.startswith(ISSUER + "/")', source)
                self.assertNotIn("subprocess", source)
                continue
            if chemin.name == "coffre_os.py":
                # Seul subprocess toléré : CLI du coffre OS épinglés
                # (secret-tool/security, secret par stdin), aucun
                # module réseau, aucun shell.
                source = chemin.read_text(encoding="utf-8")
                self.assertIn('"secret-tool"', source)
                self.assertIn('"security"', source)
                self.assertNotIn("shell=True", source)
                arbre = ast.parse(source)
                for noeud in ast.walk(arbre):
                    noms = []
                    if isinstance(noeud, ast.Import):
                        noms = [a.name.split(".")[0]
                                for a in noeud.names]
                    elif isinstance(noeud, ast.ImportFrom) \
                            and noeud.module:
                        noms = [noeud.module.split(".")[0]]
                    for nom in noms:
                        self.assertNotIn(
                            nom, interdits - {"subprocess"},
                            f"coffre_os.py: import {nom}")
                continue
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            for noeud in ast.walk(arbre):
                noms = []
                if isinstance(noeud, ast.Import):
                    noms = [a.name.split(".")[0] for a in noeud.names]
                elif isinstance(noeud, ast.ImportFrom) and noeud.module:
                    noms = [noeud.module.split(".")[0]]
                for nom in noms:
                    self.assertNotIn(nom, interdits,
                                     f"{chemin.name}: import {nom}")


class TestOAuthPkceDomaineUnique(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (RACINE / "yourcut" / "web" / "app.js").read_text(
            encoding="utf-8")
        cls.html = (RACINE / "yourcut" / "web" / "index.html").read_text(
            encoding="utf-8")

    def test_issuer_unique_code_en_dur_https(self):
        hotes = set(re.findall(r"([a-z0-9-]+\.vercel\.app)", self.js + self.html))
        # Issuer unique + les deux origines PWA officielles (redirects
        # exactes du manifeste), aucun autre hôte vercel.
        self.assertEqual(hotes, {"quantum-mcp-nlox.vercel.app",
                                 "yourcut-web.vercel.app",
                                 "yourcut-web-nlox.vercel.app"})
        self.assertIn('issuer: "https://quantum-mcp-nlox.vercel.app"', self.js)
        self.assertIn(
            'resource: "https://quantum-mcp-nlox.vercel.app/mcp"', self.js)
        # Le domaine est affiché à l'utilisateur avant redirection.
        self.assertIn("quantum-mcp-nlox.vercel.app", self.html)
        # Aucune redirection d'auth en HTTP clair.
        self.assertNotRegex(self.js, r"http://quantum")

    def test_pkce_s256_obligatoire_pas_plain(self):
        self.assertIn('code_challenge_method", "S256"', self.js)
        self.assertIn("code_challenge", self.js)
        self.assertIn("code_verifier", self.js)
        self.assertNotRegex(self.js, r'code_challenge_method",\s*"plain"')
        # state + iss validés fail-closed (anti-CSRF / anti-mix-up).
        self.assertIn("validateCallback", self.js)

    def test_pas_de_client_secret_ni_full(self):
        self.assertNotRegex(self.js, r"client_secret")
        self.assertNotIn("quantum:full", re.sub(
            r"/\*.*?\*/", "", self.js, flags=re.S).replace(
            '"quantum:" + service', ""))

    def test_bouton_oauth_html_desactive_client_epingle(self):
        # HTML livre le bouton désactivé, JS ne l'active
        # que via l'allowlist issuer + clientId officiel épinglés.
        self.assertRegex(self.html, r'id="oauth-open"[^>]*disabled')
        self.assertIn('clientId: "yourcut-web"', self.js)
        self.assertNotIn("clientId: null", self.js)


class TestAucunSecretCode(unittest.TestCase):
    def test_scan_secrets_zones_accueil_connexion(self):
        cibles = _sources_connexion() + [
            RACINE / "yourcut" / "web" / "index.html",
            RACINE / "yourcut" / "web" / "app.js",
        ]
        for chemin in cibles:
            texte = chemin.read_text(encoding="utf-8")
            for motif in MOTIFS_SECRET:
                self.assertNotRegex(texte, motif,
                                    f"{chemin.name}: motif {motif}")

    def test_aucun_email_livre_en_dur_dans_le_produit(self):
        # Corrigé le 2026-12-21 : plus aucun e-mail d'admin (ni aucun
        # e-mail) codé en dur dans le package connexion livré à tous.
        # Le pré-remplissage ne vient que d'une config locale de
        # l'appareil (env/choix persisté/saisie), sans privilège.
        for chemin in _sources_connexion():
            emails = re.findall(
                r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
                chemin.read_text(encoding="utf-8"))
            self.assertEqual(emails, [], f"{chemin.name}: {emails}")
        import yourcut.connexion.accueil as accueil
        self.assertFalse(hasattr(accueil, "EMAIL_SUGGERE"))
        with mock_env_sans_client():
            self.assertEqual(
                accueil.AccueilNatif.premier_lancement().email_prefill,
                "")

class TestAccueilNatifAdversarial(unittest.TestCase):
    """Cas adversariaux sur accueil.py (agent 2), au-delà de test_accueil."""

    def _accueil(self):
        from yourcut.connexion.accueil import AccueilNatif
        return AccueilNatif.premier_lancement()

    def test_prefill_ne_connecte_pas_et_reste_modifiable(self):
        a = self._accueil()
        vue = a.vue_accueil()
        self.assertTrue(vue["email_modifiable"])
        self.assertFalse(vue["est_admin"])
        self.assertEqual(vue["domaine_auth"], "quantum-mcp-nlox.vercel.app")
        self.assertIn("continuer_sans_compte", vue["actions"])
        # Aucune clé mot de passe/code/token dans la vue d'accueil.
        self.assertFalse(
            {"password", "mot_de_passe", "code", "token", "role"}
            & set(_cles_recursives(vue)))

    def test_local_sans_compte_aucun_envoi_ni_role(self):
        a = self._accueil()
        a.continuer_sans_compte()
        self.assertFalse(a.est_admin)
        self.assertFalse(a.afficher_ecran_accueil)
        d = a.vers_dict()
        self.assertEqual(set(d), {"schema", "choix", "email_prefill"})
        self.assertEqual(d["choix"], "local")

    def test_whoami_admin_sans_email_suggere_reste_serveur(self):
        # Admin confirmé pour un AUTRE e-mail que le suggéré : le rôle
        # vient du payload serveur, pas de l'adresse pré-remplie.
        a = self._accueil()
        intention = a.demarrer_connexion(
            client_id="yourcut-natif-test",
            redirect_uri="http://127.0.0.1:8765/callback")
        a.recevoir_retour_oauth(
            state=intention["state"],
            iss="https://quantum-mcp-nlox.vercel.app")
        a.confirmer_whoami({"authenticated": True,
                            "email": "autre@exemple.fr", "role": "admin"})
        self.assertTrue(a.est_admin)
        a.deconnecter()
        self.assertFalse(a.est_admin)

    def test_whoami_sans_flux_navigateur_refuse(self):
        # Corrigé le 2026-12-21 : confirmer_whoami() depuis INCONNU,
        # sans demarrer_connexion()/retour OAuth validé, est refusé.
        # Côté appelant, le payload doit en outre venir d'une réponse
        # TLS authentifiée du domaine épinglé.
        from yourcut.connexion.modele import TransitionInterdite
        a = self._accueil()
        with self.assertRaises(TransitionInterdite):
            a.confirmer_whoami({"authenticated": True,
                                "email": "x@exemple.fr", "role": "admin"})
        self.assertFalse(a.est_admin)

    def test_intention_oauth_pkce_complete(self):
        # Corrigé le 2026-12-21 : intention OAuth 2.1 + PKCE S256
        # complète (state, redirect_uri, client_id, scopes bornés),
        # URL /authorize sur l'issuer épinglé, verifier jamais émis.
        a = self._accueil()
        intention = a.demarrer_connexion(
            client_id="yourcut-natif-test",
            redirect_uri="http://127.0.0.1:8765/callback")
        self.assertEqual(intention.get("code_challenge_method"), "S256")
        self.assertTrue(intention.get("state"))
        self.assertTrue(intention.get("code_challenge"))
        self.assertNotIn("code_verifier", intention)
        self.assertEqual(intention.get("client_id"),
                         "yourcut-natif-test")
        self.assertEqual(intention.get("redirect_uri"),
                         "http://127.0.0.1:8765/callback")
        self.assertTrue(intention["url"].endswith("/authorize"))
        self.assertIn("code_challenge_method=S256",
                      intention["url_complete"])
        # Lot local : sans config, défaut officiel yourcut-natif ;
        # override dev invalide = refus fermé, aucun flux.
        from yourcut.connexion import DonneeInvalide
        b = self._accueil()
        with mock_env_sans_client():
            intention_b = b.demarrer_connexion(
                redirect_uri="http://127.0.0.1:8765/callback")
        self.assertEqual(intention_b["client_id"], "yourcut-natif")
        c = self._accueil()
        with self.assertRaises(DonneeInvalide):
            c.demarrer_connexion(
                client_id="mauvais id!",
                redirect_uri="http://127.0.0.1:8765/callback")
        self.assertFalse(c.en_attente_navigateur)


if __name__ == "__main__":
    unittest.main()
