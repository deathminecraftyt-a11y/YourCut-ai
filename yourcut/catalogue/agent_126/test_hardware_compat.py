import unittest
from .hardware_compat import classify_capture, classify_gpu, classify_storage

class T(unittest.TestCase):
    def test_capture_via_obs_only(self):
        for k in ("capture_card","pro_camera","usb_microphone","audio_interface"):
            self.assertEqual(classify_capture(k, via_obs_scene=True).status,"codee_non_prouvee")
            self.assertEqual(classify_capture(k, via_obs_scene=False).status,"a_creer")
        self.assertEqual(classify_capture("drone", via_obs_scene=True).status,"refuse")
    def test_nvidia_fallback_not_proof(self):
        v=classify_gpu("NVIDIA", {"hevc_nvenc","libx265"})
        self.assertEqual((v.status,v.route),("codee_non_prouvee","nvenc_fallback"))
        self.assertEqual(classify_gpu("nvidia", {"libx265"}).route,"software")
    def test_amd_excluded(self):
        v=classify_gpu("amd", {"hevc_amf","hevc_vaapi"})
        self.assertEqual((v.status,v.route),("a_creer","software"))
    def test_unknown_gpu_software(self):
        self.assertEqual(classify_gpu("acme", set()).status,"refuse")
    def test_network_and_nas(self):
        for p in (r"\\nas\media\a.mp4","smb://nas/media","nfs://nas/export"):
            self.assertEqual(classify_storage(p).status,"a_creer",p)
    def test_credentials_in_url_refused(self):
        self.assertEqual(classify_storage("smb://user:pass@nas/x").status,"refuse")
        self.assertEqual(classify_storage("").status,"refuse")
        self.assertEqual(classify_storage("/home/u/a.mp4").status,"codee_non_prouvee")
if __name__=="__main__": unittest.main()
