"""Read-only visual primitives retained from V7.15; no input or automation code."""

from pathlib import Path

import json

import cv2

import numpy as np
from .sale_notice import exclusive_sale_shortage

ROOT=Path(__file__).resolve().parents[1]

_config=json.loads((ROOT/'vision_config.json').read_text(encoding='utf-8'))

POS=_config['positions']

REGISTER_ROWS=_config['register_rows']

REGISTER_COLS=_config['register_cols']

REG_RIGHT=_config['register_right']

T={p.stem:cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_COLOR) for p in (ROOT/'templates').glob('*.png')}

if not T or any(v is None for v in T.values()): raise RuntimeError('인식 이미지가 없거나 손상되었습니다.')

def seen(img,name):
 if name=='fusion_no_heroes':
  return seen(img,'fusion_no_heroes_header') and match_template(img,name)
 if name=='strength_shortage':
  return seen(img,'strength_shortage_header') and match_template(img,name)
 return match_template(img,name)

def match_template(img,name):
 x,y=POS[name]; y-=32; t=T[name]; h,w=t.shape[:2]; m=2 if name=='strength_empty' else 10
 region=img[max(0,y-m):min(720,y+h+m),max(0,x-m):min(1280,x+w+m)]
 if region.shape[0]<h or region.shape[1]<w:return False
 score,loc=cv2.minMaxLoc(cv2.matchTemplate(region,t,cv2.TM_CCOEFF_NORMED))[1::2]
 if score<.88:return False
 # Normalized correlation alone also recognizes dimmed pages behind a modal.
 # Compare the template's brighter pixels at the best match before accepting it.
 patch=region[loc[1]:loc[1]+h,loc[0]:loc[0]+w]
 mask=np.max(t,axis=2)>120
 if np.any(mask):
  reference=float(np.mean(t[mask]))
  if reference>0 and float(np.mean(patch[mask]))/reference<.55:return False
 return True

# The shipped, real shop fixture is also a reference for the exact offer.
# Only its fixed button title is used; animated banners and ruby balance are excluded.
_soul_shop_image=cv2.imdecode(np.frombuffer((ROOT/'tests'/'fixtures'/'20261124-153538.png').read_bytes(),np.uint8),cv2.IMREAD_COLOR)
_soul_shop_label=_soul_shop_image[500:532,786:952].copy()
del _soul_shop_image

def soul_shop_offer(img):
 region=img[494:538,780:958]
 if region.shape[0]<32 or region.shape[1]<166:return False
 score=float(cv2.matchTemplate(region,_soul_shop_label,cv2.TM_CCOEFF_NORMED).max())
 return score>=.90 and shop_tab_active(img,0)

def soul_first_purchase(img):
 # The first purchase prompt uses a smaller rendering of the same Korean
 # title, and a separate purple purchase button. Both must be visible.
 title=T['soul_purchase']
 search=(cv2.cvtColor(img[530:586,320:980],cv2.COLOR_BGR2GRAY)>155).astype(np.float32)
 gray=cv2.cvtColor(title,cv2.COLOR_BGR2GRAY)
 best=0.
 for width in range(165,261,5):
  height=round(gray.shape[0]*width/gray.shape[1])
  mask=(cv2.resize(gray,(width,height),interpolation=cv2.INTER_AREA)>155).astype(np.float32)
  if mask.std()>.05:
   best=max(best,float(cv2.matchTemplate(search,mask,cv2.TM_CCOEFF_NORMED).max()))
 if best<.72:return False
 # The first-purchase button template includes the ordinary hero price.
 # Check only the right-hand word "구매", not its price.
 button=T['purchase_button']
 word=button[12:46,150:225]
 region=img[639:692,795:902]
 if region.shape[0]<word.shape[0] or region.shape[1]<word.shape[1]:return False
 return float(cv2.matchTemplate(region,word,cv2.TM_CCOEFF_NORMED).max())>=.84

def shop_tab_active(img,tab):
 # The selected blue strip is independent of the similar inactive tab text.
 if not seen(img,'shop'): return False
 vals=[]
 for x in (685,803,919):
  patch=img[123:137,x+4:x+25].astype(np.int16)
  b,g,r=cv2.split(patch)
  vals.append(float(np.mean((b>r+45)&(b>125)&(g>65))))
 return vals[tab]>.8 and all(v<.2 for i,v in enumerate(vals) if i!=tab)

def strength_five_material(img):
 # Android 1280x720: 5-star material lamp, not the target grade dropdown.
 # Require the visible adjacent grade label; inspect only the lamp interior.
 label=img[489:520,727:774]
 if label.shape[:2]!=(31,47) or float(np.mean(np.min(label,axis=2)>145))<.035:
  return None
 p=img[498:511,696:709].astype(np.int16)
 b,g,r=cv2.split(p)
 if float(np.mean((b>125)&(g>90)&(b>r+30)))>.45:return True
 if float(p.mean())<45 and float(np.mean((b>125)&(g>90)))<.10:return False
 return None

def strength_status(img):
 if seen(img,'strength_shortage'): return 'shortage'
 if not seen(img,'strength') or not seen(img,'four_star'): return 'unknown'
 empty=seen(img,'strength_empty')
 ready=seen(img,'strength_ready')
 disabled=seen(img,'strength_disabled')
 if empty and disabled and not ready: return 'empty'
 if not empty and ready and not disabled: return 'ready'
 if not empty and disabled and not ready: return 'no_material'
 return 'unknown'

def sale_shortage(img):
 # Header and grade-independent end of message; verify the actual OK button.
 return exclusive_sale_shortage(img) or all(seen(img,n) for n in ('sale_shortage_header','sale_shortage_body','sale_shortage_ok'))

def sale_page(img):
 return seen(img,'sale_title') and not sale_shortage(img) and not any(seen(img,n) for n in ('sale_confirm','sale_done','sale_done_alt'))

def active_sale(img,category):
 if not sale_page(img): return False
 scores=[float(img[118:127,x:x+10,0].mean()) for x in (630,785,940,1090)]
 return scores[category]>140 and all(v<100 for i,v in enumerate(scores) if i!=category)

def sale_selection(img):
 # The first slot and gold amount must agree. The blue Sell button is also
 # displayed when empty, so its color alone is not evidence of a selection.
 empty=seen(img,'ex_empty'); zero=seen(img,'sale_zero')
 if empty and zero: return 'empty'
 if not empty and not zero and seen(img,'ex_sale_active'): return 'selected'
 return 'unknown'

def reg_red_at(img,x,y):
 # Exact red notification badge color; only inspect the top-left badge region.
 region=img[max(0,y-32-8):min(720,y-32+9),max(0,x-8):min(1280,x+9)]
 hsv=cv2.cvtColor(region,cv2.COLOR_BGR2HSV)
 mask=cv2.inRange(hsv,(0,175,150),(12,255,255))|cv2.inRange(hsv,(170,175,150),(179,255,255))
 n,_,stats,centers=cv2.connectedComponentsWithStats(mask)
 for (xx,yy,w,h,area),c in zip(stats[1:],centers[1:]):
  if 9<=w<=15 and 9<=h<=15 and 70<=area<=150 and abs(c[0]-8)<=4 and abs(c[1]-8)<=4: return True
 return False

def reg_grid(img):
 return [(x,y) for y in (245,359,473,587) for x in (254,362,471,579,688,797) if reg_red_at(img,x,y)]

def reg_active(img,x,y,axis):
 # Blue selected strip; verify at a text-free strip edge.
 if axis=='left': reg=img[y-32-17:y-32-12,51:67]
 else: reg=img[211-32:217-32,x-42:x-30]
 b,g,r=cv2.split(reg.astype(np.float32))
 return float(np.mean((b>r+28)&(b>100)))>.6

def reg_header_empty(img,i):
 x,y=POS['reg_empty_header']; t=T['reg_empty_header']; h,w=t.shape[:2]
 # Row heights are 140 pixels in the supplied layout.
 y=y-32+140*i
 region=img[y-5:y+h+5,x-5:x+w+5]
 return cv2.minMaxLoc(cv2.matchTemplate(region,t,cv2.TM_CCOEFF_NORMED))[1]>=.82

def reg_empty_dots(img):
 return [i for i,(x,y) in enumerate(REG_RIGHT) if reg_red_at(img,x,y) and reg_header_empty(img,i)]

def reg_selected(img,i):
 y=(230+140*i)-32
 region=img[y:y+5,905:1217].astype(np.float32)
 b,g,r=cv2.split(region)
 return float(np.mean((b>150)&(g>110)&(b>r+40)))>.35

def reg_grid_selected(img,dx,dy):
 # Card top edge, independent of the equipment icon.
 y=dy-11-32; region=img[y:y+5,dx-7:dx+78].astype(np.float32)
 b,g,r=cv2.split(region)
 return float(np.mean((b>150)&(g>105)&(b>r+40)))>.25

def reg_candidate_selected(img):
 # First right-hand candidate is highlighted in the supplied registration screen.
 region=img[186-32:191-32,653:1220].astype(np.float32)
 b,g,r=cv2.split(region)
 return float(np.mean((b>150)&(g>110)&(b>r+40)))>.35

def reg_context_matches(img,ri,ci):
 return (seen(img,'account_title') and seen(img,'reg_equipment_tab')
     and reg_active(img,140,REGISTER_ROWS[ri],'left')
     and reg_active(img,REGISTER_COLS[ci],196,'top'))

def reg_slot_filled(img,i):
 # A red badge can mean a replacement is available even in an occupied slot.
 # Require positive occupied-slot controls, not just absence of empty text.
 return (seen(img,'account_title') and reg_selected(img,i)
     and not reg_header_empty(img,i)
     and (seen(img,'reg_remove_action') or seen(img,'reg_replace_action')))


def strength_grade_option(img):
 # Only the actual 4성 text is matched, and only below the visible grade selector.
 # Do not assume menu row order or select a grade by a blind coordinate.
 t=cv2.cvtColor(T['four_star'][10:34,22:64],cv2.COLOR_BGR2GRAY)
 region=cv2.cvtColor(img[171:390,490:660],cv2.COLOR_BGR2GRAY)
 _,score,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(region,t,cv2.TM_CCOEFF_NORMED))
 if score<.90:return []
 patch=region[y:y+t.shape[0],x:x+t.shape[1]]
 mask=t>140
 if not mask.any() or patch[mask].mean()<t[mask].mean()*.75:return []
 return [490+x+t.shape[1]//2,171+y+t.shape[0]//2]
