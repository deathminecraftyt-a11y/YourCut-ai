import unittest
from yourcut.catalogue.agent_121.security import (
    totp_code, verify_totp, SessionRegistry, PermissionMatrix, validate_local_storage)

class TestSecurity121(unittest.TestCase):
    def test_totp_rfc6238_vector(self):
        # RFC 6238 SHA-1, secret "12345678901234567890", T=59 -> 94287082 (8 chiffres)
        self.assertEqual(totp_code(b"12345678901234567890", at=59, digits=8), "94287082")
        code = totp_code(b"12345678901234567890", at=59)
        self.assertTrue(verify_totp(b"12345678901234567890", code, at=59))
        self.assertFalse(verify_totp(b"12345678901234567890", "000000", at=59) and code == "000000")
        self.assertFalse(verify_totp(b"12345678901234567890", "abc", at=59))
    def test_sessions_remote_logout(self):
        r = SessionRegistry(); r.create("s1", "u1", "pc", 0); r.create("s2", "u1", "tel", 0)
        self.assertEqual(len(r.list_for_user("u1", 10)), 2)
        self.assertTrue(r.revoke("s2", 20)); self.assertFalse(r.is_valid("s2", 21))
        self.assertFalse(r.revoke("s2", 22))
        self.assertEqual(r.revoke_all_except("u1", "s1", 30), 0)
        self.assertFalse(r.is_valid("s1", 31 * 86400))
    def test_permissions_user_and_project(self):
        m = PermissionMatrix(); m.set_global("u1", "viewer"); m.set_project("p1", "u1", "editor")
        self.assertTrue(m.can("u1", "read")); self.assertFalse(m.can("u1", "write"))
        self.assertTrue(m.can("u1", "write", "p1")); self.assertFalse(m.can("u1", "admin", "p1"))
        self.assertFalse(m.can("inconnu", "read")); self.assertFalse(m.can("u1", "shell"))
    def test_local_storage_descriptor(self):
        self.assertEqual(validate_local_storage({"mode": "local_encrypted"})["encrypted"], True)
        with self.assertRaises(ValueError): validate_local_storage({"mode": "local", "path": "/etc"})
        with self.assertRaises(ValueError): validate_local_storage({"mode": "??"})

if __name__ == "__main__":
    unittest.main()
