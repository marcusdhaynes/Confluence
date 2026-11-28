import unittest
import shutil
import subprocess
from sync import Timeline,TimedQueue,pack_video,unpack_video,pack_audio,unpack_audio
from audio import pack
from codec import encoder_command,h264_units
from media import capture_args
import io

class SyncTests(unittest.TestCase):
    def test_wire_and_legacy_rejection(self):
        self.assertEqual(unpack_video(pack_video(b'frame',100)),(100,b'frame'))
        self.assertEqual(unpack_audio(pack_audio(pack(1,b'opus'),100)),(100,1,b'opus'))
        with self.assertRaises(ValueError):unpack_video(b'legacy')
        with self.assertRaises(ValueError):unpack_audio(pack(1,b'legacy'))
    def test_shared_timeline_drift_and_jitter_bounds(self):
        timeline=Timeline()
        for i in range(250):
            at=100000000+i*20000
            now=1000+i*.020001+(0.030 if i%7==0 else 0)
            timeline.observe(at,'audio',now)
            timeline.observe(at,'video',now+.005)
        self.assertTrue(.060<=timeline.delay<=.160)
        self.assertAlmostEqual(timeline.due(105000000)-timeline.due(104980000),.020,places=6)
        self.assertLess(abs(timeline.due(105000000)-1005),.3)
    def test_queue_covers_maximum_delay(self):
        from sync import VIDEO_QUEUE_LIMIT,AUDIO_QUEUE_LIMIT
        self.assertGreater(VIDEO_QUEUE_LIMIT/60,.160)
        self.assertGreater(AUDIO_QUEUE_LIMIT*.020,.160)
    def test_queue_lateness_reorder_and_capacity(self):
        timeline=Timeline();timeline.observe(1000000,'video',10)
        q=TimedQueue(3)
        for at in (1010000,1000000,1030000,1020000):q.push(at,at)
        self.assertEqual(q.dropped,1)
        self.assertIsNone(q.pop(timeline,10.01))
        self.assertEqual(q.pop(timeline,10.115,latest=True),(1030000,1030000))
        q.push(1010000,'late');self.assertIsNone(q.pop(timeline,10.2))
        q.push(1040000,'stale');self.assertIsNone(q.pop(timeline,10.4))
    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_real_timestamp_decoder(self):
        from timed_view import VideoDecoder
        for encoder,fmt in [('libx264','h264'),('mjpeg','mjpeg')]:
            cmd=encoder_command(capture_args('synthetic',30,320),encoder,1500)
            cmd[-3:-3]=['-frames:v','1']
            raw=subprocess.run(cmd,check=True,capture_output=True,timeout=15).stdout
            if fmt=='h264':raw=next(h264_units(io.BytesIO(raw)))
            decoder=VideoDecoder(fmt,320,240)
            output=list(decoder.decode(1234567,raw))
            self.assertEqual(len(output),1)
            at,(w,h,rgb)=output[0]
            self.assertEqual(at,1234567);self.assertEqual(len(rgb),w*h*3)
if __name__=='__main__':unittest.main()
