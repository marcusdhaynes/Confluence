import unittest
from gamepad import sdl_report,FocusGate
from handheld import settings,MODES
from desktop import Options
class HandheldTests(unittest.TestCase):
    def test_standard_controller(self):
        r=sdl_report({'A':True,'BACK':True,'DPAD_UP':True},{'LEFTY':-32768,'RIGHTX':100,'TRIGGERLEFT':32768},True)
        self.assertEqual(r.buttons,4097);self.assertEqual(r.ly,32767);self.assertEqual(r.rx,0);self.assertEqual(r.left_trigger,255)
        self.assertEqual(len(r.encode()),40)
    def test_neutral_arm(self):
        g=FocusGate();g.arm();pressed=sdl_report({'A':True},{})
        self.assertEqual(g.sample(pressed).buttons,0)
        g.sample(sdl_report({},{}));self.assertEqual(g.sample(pressed).buttons,4096)
        g.release();self.assertEqual(g.sample(pressed).buttons,0)
    def test_options(self):
        values=['192.168.1.2:45455','host.der','a'*64,'','',MODES[2],True,True]
        o=settings(values,Options,'native');self.assertTrue(o.fullscreen and o.av_sync);self.assertEqual(o.gamepad,'0')
        values[5]=MODES[0]
        with self.assertRaises(ValueError):settings(values,Options,'native')
if __name__=='__main__':unittest.main()
