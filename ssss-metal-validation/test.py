import unittest
from preflight import classify,known_user_boundary,USER_BOUNDARY
from gate import failures
CPK="SSSS_CPK_READ resource.cpk bytes=4\nSSSS_CPK_READ localize.cpk bytes=4\n"
BASE={"crt_reached":True,"unavailable_returns":1,"init_returned_success":False,"authorized_platform_provider":False,"gameplay_verified":False,"status":"signal_after_init_failure","exit_code":-6}
NULL="SSSS_LOCAL_UTILS_READY:\n"+CPK+"shader model 3 runs on the GPU renderer only\n"+"\n".join("d3d9: draw %d:"%i for i in range(1,9))+"\nGUEST_MEMORY_FAULT 00000000 4\n"
class Gates(unittest.TestCase):
    def test_null_known(self):self.assertTrue(classify(BASE,NULL)[0])
    def test_wrong_fault(self):self.assertFalse(classify(BASE,NULL.replace("00000000","00000004"))[0])
    def test_blocker(self):self.assertFalse(classify(BASE,NULL+"IMPORT_NOT_READY SteamUser")[0])
    def test_no_sm3(self):self.assertFalse(classify(BASE,NULL.replace("shader model 3 runs on the GPU renderer only",""))[0])
    def test_user_boundary(self):
        r=dict(BASE,status="next_unimplemented_dependency",exit_code=42,next_blocked_import=USER_BOUNDARY)
        s="SSSS_LOCAL_UTILS_READY:\n"+CPK+"SSSS_LOCAL_STORAGE_READY:\nssss.localstorage!FileRead\nssss.localstorage!GetFileCount\nssss.localstorage!GetQuota\nd3d9: present back buffer 4\nIMPORT_NOT_READY "+USER_BOUNDARY+"\nSSSS_POST_CRT_IMPORT_BOUNDARY: "+USER_BOUNDARY+"\n"
        self.assertTrue(known_user_boundary(r,s))
        self.assertTrue(classify(r,s)[0])
        for bad in (s.replace("FileRead","Unknown"),s.replace(CPK,""),s+"GUEST_MEMORY_FAULT 00000000 4\n",s+"IMPORT_NOT_READY another\n",s.replace("SSSS_POST_CRT_IMPORT_BOUNDARY:","other:")):
            self.assertFalse(classify(r,bad)[0])
        self.assertFalse(classify(dict(r,exit_code=-6),s)[0])
        self.assertFalse(classify(dict(r,authorized_platform_provider=True),s)[0])
    def test_real(self):
        pre={"actual_gpu_test_allowed":True,"ios_archive_sha256":"abc"}
        assets={"files":[{"name":n,"bytes":sz,"verified":True} for n,sz in (("resource.cpk",3952789648),("localize.cpk",5287539936))]}
        real={"ios_archive_sha256":"abc","real_metal":True,"changing_nonblack_d3d9_frames_verified":True,"stopped_by_probe":True,"alive_after_frame_hold":True,"authorized_platform_provider":False,"gameplay_verified":False,"menu_verified":False,"distinct_frames":[{"frame":i,"hash":str(i)} for i in range(4)]}
        log="GPU backend: metal\nSSSS_DEVICE_INIT_UNAVAILABLE: false, original caller resumes\n"+CPK
        self.assertEqual(failures(pre,assets,real,log,"abc"),[])
        self.assertTrue(failures(dict(pre,diagnostic_only=True,known_external_boundary=USER_BOUNDARY),assets,real,log,"abc"))
        self.assertTrue(failures(pre,assets,real,log+"GUEST_MEMORY_FAULT 00000000 4","abc"))
        self.assertTrue(failures(pre,assets,real,log,"other"))
        self.assertTrue(failures(pre,assets,dict(real,alive_after_frame_hold=False),log,"abc"))
        self.assertTrue(failures(pre,assets,real,log.replace(CPK,""),"abc"))
if __name__=="__main__":unittest.main(verbosity=2)
