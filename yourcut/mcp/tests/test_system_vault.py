import unittest

from yourcut.mcp.system_vault import SystemVault, VaultError


class FakeRunner:
    """Simule secret-tool/security : secret par stdin, jamais argv."""

    def __init__(self):
        self.store = {}
        self.calls = []

    def __call__(self, argv, stdin_text):
        self.calls.append((list(argv), stdin_text))
        cmd = argv[0]
        if cmd == "secret-tool":
            action = argv[1]
            account = argv[argv.index("account") + 1]
            if action == "store":
                self.store[account] = stdin_text.strip()
                return 0, ""
            if action == "lookup":
                return (0, self.store[account] + "\n") if account in self.store else (1, "")
            if action == "clear":
                return (0, "") if self.store.pop(account, None) else (1, "")
        if cmd == "security":
            action = argv[1]
            account = argv[argv.index("-a") + 1]
            if action == "add-generic-password":
                self.store[account] = stdin_text.strip()
                return 0, ""
            if action == "find-generic-password":
                return (0, self.store[account] + "\n") if account in self.store else (44, "")
            if action == "delete-generic-password":
                return (0, "") if self.store.pop(account, None) else (44, "")
        return 1, ""


def linux_vault(runner):
    return SystemVault(platform="linux", runner=runner,
                       which=lambda name: "/usr/bin/" + name)


class SystemVaultTests(unittest.TestCase):
    def test_roundtrip_linux_secret_jamais_en_argv(self):
        runner = FakeRunner()
        vault = linux_vault(runner)
        self.assertEqual(vault.backend_name(), "secret-service")
        vault.store("device-token", "jeton-tres-secret")
        self.assertEqual(vault.load("device-token"), "jeton-tres-secret")
        for argv, _stdin in runner.calls:
            self.assertNotIn("jeton-tres-secret", " ".join(argv))
        self.assertTrue(vault.delete("device-token"))
        self.assertIsNone(vault.load("device-token"))
        self.assertFalse(vault.delete("device-token"))

    def test_roundtrip_macos(self):
        runner = FakeRunner()
        vault = SystemVault(platform="darwin", runner=runner,
                            which=lambda name: "/usr/bin/security")
        self.assertEqual(vault.backend_name(), "macos-keychain")
        vault.store("device-token", "abc")
        self.assertEqual(vault.load("device-token"), "abc")
        for argv, _stdin in runner.calls:
            self.assertNotIn("abc", argv)

    def test_fail_closed_sans_coffre(self):
        vault = SystemVault(platform="linux", runner=FakeRunner(),
                            which=lambda name: None)
        self.assertIsNone(vault.backend_name())
        for fn in (lambda: vault.store("a", "x"),
                   lambda: vault.load("a"),
                   lambda: vault.delete("a")):
            with self.assertRaises(VaultError) as cm:
                fn()
            self.assertEqual(cm.exception.code, "vault_unavailable")

    def test_plateforme_inconnue_fail_closed(self):
        vault = SystemVault(platform="plan9", runner=FakeRunner(),
                            which=lambda name: "/bin/x")
        self.assertIsNone(vault.backend_name())

    def test_entrees_invalides(self):
        vault = linux_vault(FakeRunner())
        for fn in (lambda: vault.store("../evil", "x"),
                   lambda: vault.store("ok", ""),
                   lambda: vault.store("ok", "a\nb"),
                   lambda: vault.load("avec espace")):
            with self.assertRaises(VaultError):
                fn()

    def test_echec_store_code_sans_secret(self):
        vault = SystemVault(platform="linux",
                            runner=lambda argv, stdin: (1, ""),
                            which=lambda name: "/usr/bin/secret-tool")
        with self.assertRaises(VaultError) as cm:
            vault.store("device-token", "ne-doit-pas-fuiter")
        self.assertEqual(cm.exception.code, "vault_store_failed")
        self.assertNotIn("ne-doit-pas-fuiter", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
