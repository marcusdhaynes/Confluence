import os
import unittest
from gpu_control import fit,translate,TextureDisplay
class GPUControlTests(unittest.TestCase):
    def test_geometry_and_keys(self):
        self.assertEqual(fit((1000,1000),(1920,1080)),(0,219,1000,562))
        self.assertEqual(translate('left ctrl'),17)
        self.assertEqual(translate('a'),65)
        self.assertEqual(translate('['),219)
        self.assertEqual(translate('page down'),34)
        self.assertIsNone(fit((0,100),(100,100)))
    def test_real_sdl_texture_upload_and_reuse(self):
        os.environ['SDL_VIDEODRIVER']='dummy'
        os.environ['SDL_AUDIODRIVER']='dummy'
        display=TextureDisplay(accelerated=False,size=(320,240))
        try:
            self.assertEqual(display.frame((160,90,bytes([220,20,40])*160*90)),(0,30,320,180))
            original=display.texture
            display.frame((160,90,bytes([20,220,40])*160*90))
            self.assertIs(display.texture,original)
            display.frame((80,60,bytes(80*60*3)))
            self.assertIsNot(display.texture,original)
        finally:display.close()
if __name__=='__main__':unittest.main()
