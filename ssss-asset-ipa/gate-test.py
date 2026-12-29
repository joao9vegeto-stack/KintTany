import unittest
from gate import failures
class Gate(unittest.TestCase):
    def setUp(self):
        self.a={"files":[{"name":"resource.cpk","bytes":3952789648,"verified":True},{"name":"localize.cpk","bytes":5287539936,"verified":True}]}
        self.r={"crt_reached":True,"unavailable_returns":1,"init_returned_success":False,"authorized_platform_provider":False,"gameplay_verified":False,"status":"timeout_after_init_failure","timed_out":True,"exit_code":None}
        self.s="SSSS_LOCAL_UTILS_READY:\nSSSS_CPK_READ resource.cpk bytes=2048\n"
    def test_explicit_diagnostic_gate(self):self.assertEqual(failures(self.a,self.r,self.s),[])
    def test_known_crash(self):self.assertTrue(failures(self.a,self.r,self.s+"IMPORT_NOT_READY"))
    def test_no_read(self):self.assertTrue(failures(self.a,self.r,"SSSS_LOCAL_UTILS_READY:"))
    def test_no_data(self):self.assertTrue(failures({},self.r,self.s))
    def test_shutdown(self):self.assertTrue(failures(self.a,self.r,self.s+"SSSS_LOCAL_SHUTDOWN:"))
    def test_missing_window(self):self.r["timed_out"]=False;self.assertTrue(failures(self.a,self.r,self.s))
if __name__=="__main__":unittest.main(verbosity=2)
