"""Fast threshold recognition of the actual summon-result capacity counter.
Only the fixed header is inspected; no OCR/API call or extra screenshot.
Glyph masks are derived from actual hero/accessory diagnostic screenshots.
Unknown/occluded counters must not authorize a further repeat purchase.
"""
import base64
import cv2
import numpy as np

def unpack(s,w,h):
    return np.unpackbits(np.frombuffer(base64.b64decode(s),np.uint8))[:w*h].reshape(h,w).astype(bool)

LABEL=unpack('AAAAAAAAAAAAAAAAAAA+AQACA/AAfY8wDA/wAGOT4Dwf4EDnZsHGP4DBzM2D/n8ABNmfB/x+AAAxPgfz/gAMY8wP4GAMGAEYH8DAAD+AMD+H4AB/AAB/GGAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=',55,16)
MAIL=unpack('AAAAAAAAAAAAAAAAAAAAAAAAABeavz+z0A/m/890/AO5u7OsKgAAAEBAxAAD92c3XAAA3Vnd1kAAOHZXN+AAAMABjAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==',50,16)
ONE=[unpack(s,12,20) for s in ('APA/D//P/P8PAPAPAPAPAPAPAPAPAPAPAPAPAPAP','AMA/D///8PAPAPAPAPAPAPA/A/APAPAPAPAPAPAP')]
ZERO=[np.unpackbits(np.frombuffer(bytes.fromhex(s),np.uint8)).reshape(20,12).astype(bool)
      for s in ('1f87fe f0fe07 e07e07 e07e07 e07e07 e07e07 e07e07 e07e07 e07f0f 7fe3fc',
                '0f03fc 79ef0f e07c03 c03c03 c03c03 c03c03 c03c03 c03e07 e07606 3fe1f8')]
SLASH=[unpack(s,12,20) for s in ('AHAfAeAeAeA4A4D4DwDwDwHwHAHAfAeAeA+A+A4A','AHAHAHAfAeAeAcA4A4B4DwDwHwHAHAfAeAeA+A4A')]
OTHER=[unpack(s,12,20) for s in ('H4f+cP8H4HwHAHAHAOAeA8B4DwHAHAeAeA8A////','P4f+8P4H4HQHAHAPAeA8A8APAHAHgHwH4H8P/+P8','A8A4BwDgHgHAPAOAf8f+8P4H4H4H4H4H4H8Pf+P8','H4f+cP4H4H4H4H4H4H8Pf/P+AeAcA8A4AwDgHgHA')]

def overlap(a,b):
    return float((a&b).sum())/max(1,int((a|b).sum()))

def shape(m):
    y,x=np.where(m)
    return cv2.resize(m[y.min():y.max()+1,x.min():x.max()+1].astype(np.float32),(12,20),interpolation=cv2.INTER_AREA)>.35

def digit(g):
    one=max(overlap(g,k) for k in ONE)
    zero=max(overlap(g,k) for k in ZERO)
    other=max(overlap(g,k) for k in OTHER)
    if other>=.70 and other-max(one,zero)>=.08:return 'other'
    if one>=.70 and one-max(zero,other)>=.10:return '1'
    if zero>=.70 and zero-max(one,other)>=.10:return '0'
    if max(one,zero)<.58:return 'other'
    return '?'

def threshold(glyphs):
    if len(glyphs)==1:return 'low'
    if len(glyphs)>=3:return 'high'
    a,b=map(digit,glyphs)
    if a=='1' and b in ('0','1'):return 'low'
    if a=='other' or (a=='1' and b=='other'):return 'high'
    return 'unknown'

def parse_slots(img,soul=False):
    if img is None or img.shape!=(720,1280,3):return 'unknown'
    p=img[28:60,5:115].astype(np.int16)
    lab=cv2.resize(((p.min(2)>105)&(p.max(2)-p.min(2)<75)).astype(np.float32),(55,16),interpolation=cv2.INTER_AREA)>.25
    if overlap(lab,LABEL)<.67:
        if soul:
            p=img[:80,5:255].astype(np.int16)
            mail=cv2.resize(((p.min(2)>120)&(p.max(2)-p.min(2)<65)).astype(np.float32),(50,16),interpolation=cv2.INTER_AREA)>.25
            if overlap(mail,MAIL)>=.44:return 'mail'
        return 'unknown'
    p=img[29:60,120:246].astype(np.int16);b,g,r=cv2.split(p)
    m=(r-b>20)&(g-b>8)&(r>95)
    xs=np.flatnonzero(m.sum(0)>=2)
    if not len(xs):return 'unknown'
    groups=np.split(xs,np.flatnonzero(np.diff(xs)>1)+1)
    glyphs=[]
    for a in groups:
        if not 4<=len(a)<=13:return 'unknown'
        z=m[:,a];h=np.count_nonzero(z.any(1));area=int(z.sum())
        if not 15<=h<=24 or not 26<=area<=155:return 'unknown'
        glyphs.append(shape(z))
    slash=[i for i,g in enumerate(glyphs) if max(overlap(g,k) for k in SLASH)>=.67]
    if len(slash)!=1:return 'unknown'
    i=slash[0]
    if not (1<=i<=4 and 2<=len(groups)-i-1<=4):return 'unknown'
    if groups[i][0]-groups[i-1][-1]<5 or groups[i+1][0]-groups[i][-1]<5:return 'unknown'
    return threshold(glyphs[:i])
