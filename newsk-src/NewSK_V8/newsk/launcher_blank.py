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


# Fixed regions from the actual 01:59:28 diagnostic. Do not compare the clock,
# download indicator, or changing banner content.
_LAUNCHER_REGIONS=(
 ((100,110,1180,560),(24,10),'eJylkt0KgCAMRvVGM0jt9/0ftW2muaVBBOdC1B2+Tb1Rs9XR6mAIWr8T8mWPKGAyanPZwCVzi55qQhuu06aUDMhC4JrbKpXKsDBFsjxItjsV7y48PVXtSohUIhIctZvikrWO1PLsTv/P46m27fk4n1iEnfdihkG+fimHz0MjkpF6/wfbdNcpzOQYUQ7lsH8CrwQWwg=='),
 ((378,54,902,99),(32,5),'eJy1j8kOhSAMAG/uFBShVIm8F+P//6IlmrjE5WQyh5I0M8WI1HwJ1SnqxEJGGlxdMcQ0lVPlugMbFg7PB20UNoIHr5MwWVTFGPzg2kDm1+PfU+jMInzmrsL+rpUoC6cyCzHEufV+LRiU+UmFO14r7I8GmV/Ub5yXvH5kBqnWHEc='),
 ((1193,616,1235,658),(12,12),'eJxtjtEOwyAIRZ9YM2wRrbbabv//m7vK1pllyYkh3CNQhapQWWhfaJsb+QdHRXr6EXaZNpkQJffFvqNZlB9Zn5viBbvn1ZExCmd+C2dq9eY5MoE2dqbe99HdahSA4kgKIARu6/Iy2RBLQYlyZAXrPMFZu3N2B1Fwt2BOnwNH4WCjI+tYamZNCjBE+0ntKs9Hb5psRRLWOwFz4Gfh0WkC0+WEARxgd1r61xmjixenAxix'),
 ((1232,570,1278,616),(12,12),'eJxt0F0LgyAUBuCL2SJWMdjUtjai72CCBpW1///Ddswl5gbvhZ7z4FErcmAP9JtXikqCaIRI6N1iJDI01f/DM8Vo6N1jtTZ12QYLT6fG19uKKmOzmeFlYLJvxzqQK2PPr6HrUM1kF0meL6KYRTHVR9tQc7fGh+7Qnt99Cac5Bp6Q6NMUy8fu4swiW5L9E4wh+9gMjNPFWwyzDXZy8uD3gIFx6pCrFWDwhx/pWCYx'),
)
def launcher_distances(img):
    if img is None or img.shape!=(720,1280,3):return (999.,)*4
    distances=[]
    for (x,y,X,Y),size,data in _LAUNCHER_REGIONS:
        ref=np.frombuffer(zlib.decompress(base64.b64decode(data)),np.uint8).reshape(size[1],size[0],3)
        sample=cv2.resize(img[y:Y,x:X],size,interpolation=cv2.INTER_AREA)//4
        distances.append(float(np.abs(sample.astype(np.int16)-ref.astype(np.int16)).mean()))
    return tuple(distances)

def launcher_panel(img):
    bg,search,close,corner=launcher_distances(img)
    return bg<=1.2 and search<=2.0 and close<=2.0 and corner<=2.5

def launcher_search(img):
    bg,search,_,_=launcher_distances(img)
    return bg<=1.2 and search<=2.0
