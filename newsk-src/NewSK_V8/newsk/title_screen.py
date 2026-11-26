"""Two independent reference regions from the supplied NewSK title screenshot."""
import base64
import zlib
import cv2
import numpy as np

REGIONS = ((48,45,300,180,24,14),
           (510,610,260,45,52,9))
DATA = (
    'eJwtUFmOxTAIkzpdw74kaZ5UvfvfctLR+AeEARs8Vci9XKIE+1noHx6mF/2sK+helmW//hjmCDPb9R0Ct+IGb1kk3KTxTFBP8zPrAUizLdMVLxJWVGJA3JZt3UFHhvvBbEYohAjricQmjzQzZgUXEwehGaplNGqtYAbV5KgaYsXAs3973RtLpRqYSa5BZ83PuHtsCYBXiKofr3UN648KC009FaCGxVDeU/K5HTX66DI3JEuvdxW8swVddSLZpovJuTqjWP1OidGyjc/ovd/DfD5A1X4BmWEUzA==',
    'eJw9kYmKxCAQRGE22rftnWSY///O7QzLPrAapQqxTIBIGJC7t/qPF2H6Ys8OCcTLHwmAICMCiKlrKephFzNziVMEIrUqMdWE2UzUcqr3kpHvfq8ml9qpbne3Zn5t2TA+vZYyaQ6T3bbKYktHh8Yrz7S9Yuvd2eQsto1bwX2UU4rJ1PfQ6iyDNuiR3Bdd+B7vVa2P0VVkC3elPWGn8+csO98yh/IuS2mAQMKr+EhoZI6ttUUid+1dajxs511HISszMrDiEnIUyKKqg2hGT/iZs9FTGFYlZthIchR6ZZiD2zWuAYoSpeXohJ+qBUNKeFlEvstCCY7XQRzzgSLDkcFwPZ8Rgo8+oSfyRz5+Xkj/sPwCLeUXKA==',
)
REFS = tuple(np.frombuffer(zlib.decompress(base64.b64decode(s)),dtype=np.uint8).reshape(r[5],r[4])
             for s,r in zip(DATA,REGIONS))


def is_title_screen(img):
    if img is None or img.shape[:2] != (720,1280):
        return False
    for (x,y,w,h,ww,hh),ref,threshold in zip(REGIONS,REFS,(.85,.77)):
        patch = cv2.cvtColor(img[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
        desc = cv2.resize(patch,(ww,hh),interpolation=cv2.INTER_AREA)//8
        if desc.std() < 1:
            return False
        score = float(cv2.matchTemplate(desc.astype(np.float32),ref.astype(np.float32),cv2.TM_CCOEFF_NORMED)[0,0])
        if not np.isfinite(score) or score < threshold:
            return False
    return True
