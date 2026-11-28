"""Bounded typed native media pipe demultiplexer."""
import struct
from codec import MAX_FRAME
from viewer import read_exact
from audio import FLAG,MAX_BODY,unpack

def packets(pipe,audio=None):
    """Drain interleaved audio without feeding it to the video decoder."""
    while True:
        first=pipe.read(1)
        if not first:return
        word,=struct.unpack('>I',first+read_exact(pipe,3))
        if word&FLAG:
            n=word&~FLAG
            if not 8<n<=MAX_BODY:raise ValueError('Invalid native audio size')
            body=read_exact(pipe,n);unpack(body)
            if audio is not None:audio(body)
            continue
        if not 0<word<=MAX_FRAME:raise ValueError('Invalid encoded frame size')
        yield read_exact(pipe,word)
