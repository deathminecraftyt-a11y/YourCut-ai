import unittest
from .collab_roles import (ROLES, can, assign_role, create_comment,
                          resolve_comment, CollabRoleError)

class RbacTests(unittest.TestCase):
    def test_six_roles(self):
        self.assertEqual(len(ROLES), 6)
    def test_admin_tout_lecteur_lecture_seule(self):
        self.assertTrue(can("administrateur", "roles.manage"))
        self.assertTrue(can("lecteur", "project.read"))
        self.assertFalse(can("lecteur", "timeline.edit"))
        self.assertFalse(can("lecteur", "comment.create"))
    def test_specialites(self):
        self.assertTrue(can("monteur", "timeline.edit"))
        self.assertFalse(can("monteur", "color.edit"))
        self.assertTrue(can("coloriste", "color.edit"))
        self.assertFalse(can("coloriste", "audio.edit"))
        self.assertTrue(can("ingenieur_son", "audio.edit"))
        self.assertTrue(can("editeur", "project.write"))
        self.assertFalse(can("editeur", "roles.manage"))
    def test_fail_closed(self):
        self.assertFalse(can("inconnu", "project.read"))
        self.assertFalse(can("administrateur", "shell.run"))
    def test_assign_admin_seul(self):
        self.assertEqual(assign_role("administrateur", "monteur"), "monteur")
        with self.assertRaises(CollabRoleError):
            assign_role("editeur", "administrateur")
    def test_commentaires(self):
        c = create_comment("monteur", comment_id="c1", project_id="p1",
                           author_id="u1", text="  couper ici  ", anchor_frame=48)
        self.assertEqual(c.text, "couper ici")
        with self.assertRaises(CollabRoleError):
            create_comment("lecteur", comment_id="c2", project_id="p1",
                           author_id="u2", text="x")
        with self.assertRaises(CollabRoleError):
            resolve_comment("coloriste", c, "u9")
        resolve_comment("editeur", c, "u9")
        self.assertTrue(c.resolved)
    def test_commentaire_invalide(self):
        with self.assertRaises(CollabRoleError):
            create_comment("editeur", comment_id="c3", project_id="p1",
                           author_id="u1", text="x" * 2001)
        with self.assertRaises(CollabRoleError):
            create_comment("editeur", comment_id="../x", project_id="p1",
                           author_id="u1", text="ok")

if __name__ == "__main__":
    unittest.main()
