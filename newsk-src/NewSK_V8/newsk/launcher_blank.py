"""Recognize the actual MEmu empty launcher background, without using time/status pixels."""
import base64
import zlib
import cv2
import numpy as np

_DATA='eNqdletuwyAMheMfS0i7AIFm2rS9/3POl5pxCbSrdBQhAt8xjnGCmaKB4wI/GxwraV/AzuByLSSvckm6wJIm0YZ6I72zIvNvK+ngp18Ksu8rdyksCj7s5v4KB72YH7iUFvkRxC4YiKZIS07Yz/SMReIL0J6l5Y9pMjUulUU6Aknz1oUbCKVai5MjaPDKr4PvwSuL6gg536lLzu8FH1WVRZsinMQ6dJqiMT80/Ng5QuLTheI63+ZX+A/jd7wRB7jm5fyHYf49pygy3/6/fgbJQf6uDQH5bplkwL4wsBjXv+dMtvyg49796t1fKRLcLuSPCymuIHnAhikfK5/HLdGMOlsV8KF8gaBkBpd9b/B1vVvctJbE2s7P9s+UdsQKXPgI/LySBU4G7s+4LG8Utmn+rt+ZpQ4Pbe+4N/IA4X7BzklKVZRb1H+ZjqzeWbFGFH8dfFL//AUKBjYj'
REF=np.frombuffer(zlib.decompress(base64.b64decode(_DATA)),np.uint8).reshape(18,32,3)

def blank_launcher(img):
    if img is None or img.shape!=(720,1280,3):return False
    patch=img[40:710]
    if float(np.mean(np.max(patch,axis=2)>150))>.002:return False
    desc=cv2.resize(patch,(32,18),interpolation=cv2.INTER_AREA)//4
    diff=np.abs(desc.astype(np.int16)-REF.astype(np.int16))
    return float(diff.mean())<=1.0 and float(np.mean(diff>4))<=.02
