import unittest
from control import snapshot,key_code
class InputTests(unittest.TestCase):
    def test_snapshot(self):
        p=snapshot([65],1,(65535,0))
        self.assertEqual(len(p),40)
        self.assertEqual(p[:8],b'\x01\x01\x01\x00\xff\xff\x00\x00')
        self.assertEqual(p[8+65//8],2)
    def test_empty_and_mapping(self):
        self.assertEqual(snapshot(),b'\x01'+bytes(39))
        self.assertEqual(key_code('a'),65)
        self.assertEqual(key_code('Left'),37)
        self.assertIsNone(key_code('Super_L'))
    def test_invalid(self):
        for args in [([0],0,None),([],1,None),([],0,(-1,0))]:
            with self.assertRaises(ValueError):snapshot(*args)
if __name__=='__main__':unittest.main()
