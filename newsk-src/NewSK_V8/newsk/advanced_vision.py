"""Visual predicates for the 8.1 workflows. All coordinates are Android pixels."""
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from . import vision_core as v

ROOT = Path(__file__).resolve().parents[1]
META = json.loads((ROOT/'advanced_templates.json').read_text(encoding='utf8'))
T = {k: cv2.imdecode(np.frombuffer((ROOT/'advanced_templates'/f'{k}.png').read_bytes(),np.uint8),1) for k in META}
GEM_COLS = (296, 424, 549, 673, 797, 922)


def locate(img, name, region=None, threshold=.88):
    x,y,w,h = META[name]['box']
    bounds = region or META[name]['search'] or [max(0,x-7),max(0,y-7),min(1280,x+w+7),min(720,y+h+7)]
    l,t,r,b = bounds; patch=img[t:b,l:r]; template=T[name]
    if patch.shape[0]<h or patch.shape[1]<w:return None
    _,score,_,pos=cv2.minMaxLoc(cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED))
    if score<threshold:return None
    px,py=pos; match=patch[py:py+h,px:px+w]
    bright=np.max(template,axis=2)>150
    if bright.any() and float(match[bright].mean())<float(template[bright].mean())*.72:return None
    return [l+px+w//2,t+py+h//2]


def has(img,name):return locate(img,name) is not None


def token(img, box):
    x,y,w,h=box
    patch=img[max(0,y):min(720,y+h),max(0,x):min(1280,x+w)]
    if not patch.size:return ''
    gray=cv2.cvtColor(cv2.resize(patch,(48,16)),cv2.COLOR_BGR2GRAY)
    return hashlib.sha256((gray//24).tobytes()).hexdigest()[:16]


def gem_page_signature(img):
    # Area averaging suppresses sparkle, text antialiasing and tiny scroll bounce.
    patch = cv2.cvtColor(img[200:605,238:1228], cv2.COLOR_BGR2GRAY)
    return cv2.resize(patch, (48,20), interpolation=cv2.INTER_AREA).tobytes().hex()


def awaken_list_signature(img, material=False):
    # Compare only the scrollable inventory, not the animated surrounding UI.
    patch = img[145:600,650:1225] if material else img[190:610,235:995]
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray,(48,28),interpolation=cv2.INTER_AREA).tobytes().hex()


def scroll_text_signature(img, boxes):
    # Limit comparison to card text columns. Ignore icon sparkle and panels.
    strips=[]
    for x,y,w,h in boxes:
        patch=img[y:y+h,x:x+w]
        gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
        strips.append(cv2.resize(gray,(36,40),interpolation=cv2.INTER_AREA))
    return np.concatenate(strips,axis=1).tobytes().hex()


def blue(img, box):
    x,y,w,h=box;p=img[y:y+h,x:x+w].astype(float)
    if not p.size:return False
    b,g,r=cv2.split(p)
    return float(np.mean((b>155)&(g>110)&(b>r+45)))>.30


def gem_warning_ignore(img):
    # The round lamp at the left of the warning-ignore switch is dark when off,
    # and illuminated cyan when on. Inspect its interior, not the blue frame.
    p=img[103:122,1081:1100].astype(float)
    if p.shape[:2]!=(19,19):
        return None
    b,g,r=cv2.split(p)
    if float(np.mean((b>115)&(g>80)&(b>r+35)))>.35:
        return True
    if float(p.mean())<42 and float(np.mean((b>115)&(g>80)))<.10:
        return False
    return None


def colored_icon(img,box):
    x,y,w,h=box;p=img[y:y+h,x:x+w]
    hsv=cv2.cvtColor(p,cv2.COLOR_BGR2HSV)
    return float(np.mean((hsv[:,:,1]>95)&(hsv[:,:,2]>115)))>.19


def title_rows(img, x1,x2,y1,y2):
    p=img[y1:y2,x1:x2].astype(float);b,g,r=cv2.split(p)
    mask=((b>135)&(r>110)&(b>g*1.35)&(r>g*1.35))|((b>180)&(g>160)&(r>90)&(r<195)&(b>r+30))
    ys=np.flatnonzero(mask.sum(axis=1)>22)
    groups=[]
    for y in ys:
        if not groups or y-groups[-1][-1]>5:groups.append([int(y)])
        else:groups[-1].append(int(y))
    return [y1+g[0]-5 for g in groups if 9<=g[-1]-g[0]<=29]


def materials(img):
    rows=title_rows(img,755,1050,148,600)
    out=[]
    for y in rows:
        if y<145 or y+105>610:continue
        selected=blue(img,(635,y+10,3,95)) or blue(img,(646,y+10,3,95))
        out.append({'xy':[940,y+55], 'selected':selected})
    return out


def awakening_materials(img):
    # Actual selected card borders from the diagnostic, not the outside gutter.
    rows=materials(img)
    for row in rows:
        y=row['xy'][1]-55
        left=blue(img,(641,y-8,6,133))
        right=blue(img,(1219,y-8,6,133))
        top=blue(img,(660,y-13,548,5)) or blue(img,(660,y-11,548,5))
        row['selected']=bool(left and right and top)
    return rows


def awakening_slot_count(img):
    # Require the icon and luminous vertical frame independently.
    return sum(colored_icon(img,(x,325,100,90)) and
               blue(img,(edge+1,310,5,100)) for x,edge in ((177,158),(414,394)))


AWAKEN_TAB_Y=(208,257,305,354,403,451,500,548)

def awakening_tab(img):
    scores=[]
    for y in AWAKEN_TAB_Y:
        b,g,r=cv2.split(img[y-17:y+17,65:83].astype(float))
        scores.append(float(np.mean((b>100)&(b>r+50)&(b>g*1.15))))
    active=[i for i,s in enumerate(scores) if s>.40]
    return active[0] if len(active)==1 else -1


def gem_card_text_id(img,x,y):
    # x/y are the left column and detected title row origin. Exclude the
    # animated gem icon, card edges, selection glow and surrounding background.
    patch=img[y+2:y+95,x+90:x+375]
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    stable=cv2.resize(gray,(56,18),interpolation=cv2.INTER_AREA)
    return hashlib.sha256(stable.tobytes()).hexdigest()[:16]


def gem_inventory(img):
    out=[]
    for x in (230,617):
        for y in title_rows(img,x+90,x+375,208,600):
            if y<204 or y+105>610:continue
            category=None
            for kind,label in [('green','stat_health'),('blue','stat_defense'),('red','stat_attack')]:
                if locate(img,label,[x+80,y+20,x+380,min(610,y+70)],threshold=.80):category=kind;break
            # Keep every detected card, including unknown stat types: the
            # physical last card, not the last recognized stat, is the target.
            out.append({'xy':[x+195,y+60], 'type':category or 'unknown',
                        'selected':blue(img,(x-2,y-7,7,110)),
                        'id':token(img,(x+5,y+5,375,105)),
                        'text_id':gem_card_text_id(img,x,y)})
    return out


def awaken_bottom_gap(img,cards):
    """Check the final complete card boundary and the remaining blank strip."""
    if img is None or img.shape[:2] != (720,1280) or not cards:
        return 0
    last_y=max(g['xy'][1] for g in cards)
    end=620
    if last_y+48>=end:
        return 0
    ends=[]
    for x in (230,617):
        body=img[last_y-12:last_y+32,x+90:x+375].astype(np.int16)
        b,g,r=cv2.split(body)
        surface=(r>=25)&(np.abs(b-r)<=25)&(np.abs(g-r)<=18)
        detected=any(abs(k['xy'][0]-(x+195))<=10 and abs(k['xy'][1]-last_y)<=10 for k in cards)
        if detected != (float(surface.mean())>.50):
            return 0
        start=last_y+48
        p=img[start:end,x+90:x+375].astype(np.int16)
        b,g,r=cv2.split(p)
        blank=(r<23)&(b>r+12)&(g>r+5)
        nonblank=np.flatnonzero(blank.mean(axis=1)<.90)
        if detected:
            if not len(nonblank):return 0
            boundary=start+int(nonblank[-1])+1
            # A clipped next row or a card cut off by the viewport is not a
            # complete bottom card. In the actual incident the complete card
            # ends 56-58 pixels below its center, not 65.
            if not last_y+49<=boundary<=last_y+64:return 0
            ends.append(boundary)
        elif len(nonblank):
            return 0
    if not ends or max(ends)-min(ends)>4:return 0
    gap=end-max(ends)
    if gap<16:return 0
    # Preserve the older conservative measurement for large empty areas.
    return end-(last_y+65) if end-(last_y+65)>=60 else gap


def flat_cells(img):
    """Find fully visible cards via the empty-slot header, including scrolled rows."""
    template=T['empty_cell'];h,w=template.shape[:2];out=[]
    for left in (236,568,900):
        reg=img[200:610,left:left+330]
        score=cv2.matchTemplate(reg,template,cv2.TM_CCOEFF_NORMED)
        while score.size and float(score.max())>=.84:
            _,_,_,(xx,yy)=cv2.minMaxLoc(score);cy=200+yy
            if cy+115<=610:
                # Header begins 4 px below the card's upper edge.
                top=cy-4
                red=v.reg_red_at(img,left+13,top+40+32)
                out.append({'xy':[left+160,top+65],'top':top,'left':left,'red':red,
                            'selected':blue(img,(left+4,top,320,5)),
                            'id':token(img,(left+22,top+27,300,85))})
            score[max(0,yy-90):yy+91,:]=-1
    return sorted(out,key=lambda c:(c['top'],c['left']))


def special(img,mode):
    if has(img,'memu_search'):
        icon=locate(img,'newsk_launcher_icon',threshold=.95)
        if icon:return 'app_launcher', {'launch_xy':icon}

    # Modal titles and controls are both required; dimmed pages cannot win.
    if has(img,'hero_inventory_full_body') and has(img,'hero_inventory_word') and has(img,'inventory_notice_touch'):
        return 'hero_inventory_full',{}
    if has(img,'network_title') and has(img,'network_question') and has(img,'network_yes'):
        return 'network_error',{}
    if mode == 'hero' and has(img,'strength_high_grade_body'):
        return 'strength_high_grade_warning', {}
    if locate(img,'network_connecting_text',threshold=.82):
        return 'network_connecting', {}
    if has(img,'locked_warning') and has(img,'touch_dismiss'):
        return 'material_warning',{}
    if has(img,'gold_confirm') and has(img,'gold_confirm_button'):
        return 'gold_confirm',{}
    if has(img,'evolution_title'):
        p=locate(img,'evolution_button')
        return 'evolution_choice',{'evolve_xy':p or [],'conversion_visible':has(img,'conversion_button')}
    if has(img,'gem_result') and has(img,'result_exit'):
        return 'gem_awaken_result',{}
    if has(img,'gem_awakening_title'):
        count=awakening_slot_count(img)
        rows=awakening_materials(img)
        selected=[r['xy'] for r in rows if r['selected']]
        return 'gem_awakening',{'material_count':count,'materials':rows,
                                'selected_materials':selected,
                                'material_selection_consistent':len(selected)<=count,
                                'list_token':token(img,(650,145,565,455)),
                                'awaken_page_signature':awaken_list_signature(img,material=True),
                                'warning_ignore':gem_warning_ignore(img)}
    if has(img,'transcend_title'):
        count=sum(colored_icon(img,(x,275,80,85)) for x in (70,180,290,400,510))
        return 'transcend',{'material_count':count,'materials':materials(img),
                            'list_token':token(img,(635,150,580,455)),
                            'scroll_text_signature':scroll_text_signature(img,[(770,145,425,455)]),
                            'done_active':has(img,'material_done')}
    if has(img,'evolution_prep'):
        return 'evolution_prep',{}
    if has(img,'enhance_title') and has(img,'gold_label'):
        # Circular toggle on state uses the same cyan light as group-view.
        return 'equipment_enhance',{'gold_on':blue(img,(338,31,23,22)),
                                    'gold_off':has(img,'gold_off')}
    return None


def enrich(img,state,facts,mode):
    if state=='summon_result':
        facts['result_token']=result_token(img)
    if state=='account':
        lamp=img[100:112,743:755].astype(float)
        facts['grouped']=bool(lamp[:,:,0].mean()>110)
        facts['gem_tab']=has(img,'gem_tab')
        if facts['gem_tab']:
            facts['column']=next((i for i,x in enumerate(GEM_COLS) if v.reg_active(img,x,196,'top')),-1)
        facts['action']=('transcend' if has(img,'account_transcend') else
                         'myth' if has(img,'account_myth') else
                         'enhance' if has(img,'account_enhance') else '')
        facts['slot_dots']=[i for i,(x,y) in enumerate(v.REG_RIGHT) if v.reg_red_at(img,x,y)]
        facts['slot_token']=token(img,(920,201+140*max(0,facts['selected_slot']),290,120)) if facts['selected_slot']>=0 else ''
        if mode in ('gem_register','breakthrough'):
            facts['list_token']=token(img,(238 if mode=='gem_register' else 905,202,990 if mode=='gem_register' else 315,400))
        if mode=='breakthrough':
            cards=right_cards(img)
            facts['right_cards']=cards
            facts['scroll_text_signature']=scroll_text_signature(img,[(995,202,213,405)])
            facts['slot_dots']=[i for i,k in enumerate(cards) if k['red']]
            facts['empty_slots']=[i for i,k in enumerate(cards) if k['empty']]
            facts['selected_slot']=next((i for i,k in enumerate(cards) if k['selected']),-1)
            for i,k in enumerate(cards):facts[f'filled_{i}']=k['selected'] and not k['empty'] and (v.seen(img,'reg_remove_action') or v.seen(img,'reg_replace_action'))
            if facts['selected_slot']>=0:
                facts['slot_token']=cards[facts['selected_slot']]['token']
                facts['slot_key']=cards[facts['selected_slot']]['key']
        if mode=='gem_register' and facts['grouped'] is False:
            facts['cells']=flat_cells(img)
            facts['gem_page_signature']=gem_page_signature(img)
            facts['scroll_text_signature']=scroll_text_signature(img,[(334,200,219,405),(666,200,219,405),(998,200,219,405)])
            facts['register_action']=has(img,'reg_button') and v.reg_red_at(img,908,662)
            facts['selected_flat']=selected_flat(img, facts['cells'])
            for cell in facts['cells']:
                cell['selected'] = cell['xy'] == facts['selected_flat']
            facts['occupied_action']=v.seen(img,'reg_remove_action') or v.seen(img,'reg_replace_action')
    if state=='equipment' and mode=='gem_awaken':
        facts['gem_tab']=has(img,'equipment_gem_tab')
        facts['awaken_filter']=locate(img,'filter_awakened',[1055,132,1172,172]) is not None
        facts['filter_choice']=locate(img,'filter_awakened',[1010,175,1220,600]) or []
        facts['filter_menu']=bool(facts['filter_choice'])
        facts['myth_action']=has(img,'gem_awaken_button')
        facts['gems']=gem_inventory(img) if facts['gem_tab'] else []
        facts['awaken_tab']=awakening_tab(img) if facts['gem_tab'] else -1
        facts['awaken_bottom_gap']=awaken_bottom_gap(img,facts['gems']) if facts['gem_tab'] and facts['awaken_filter'] and not facts['filter_menu'] else 0
        # A blank inventory has no card titles or bright gem icons. Use this
        # only after the filter/tab is verified and the bottom has settled.
        patch=img[190:610,235:995]
        facts['awaken_empty']=bool(not facts['gems'] and
            float(np.mean(np.max(patch,axis=2)>150))<.015)
        facts['selected_gem']=next((g['xy'] for g in facts['gems'] if g['selected']),[])
        facts['list_token']=token(img,(230,205,770,400))
        facts['awaken_page_signature']=awaken_list_signature(img)
    return facts


def selected_flat(img, cells=None):
    # Empty cards at the viewport boundary may have their top border clipped.
    # Require BOTH long vertical cyan borders and a horizontal border, then
    # use the empty-header detector's canonical click coordinate. Never infer
    # selection from the global registration button or a single blue edge.
    cells = flat_cells(img) if cells is None else cells
    for cell in cells:
        left, top = cell['left'], cell['top']
        y1, y2 = max(200, top+12), min(607, top+123)
        if y2-y1 < 75:
            continue
        def mask(p):
            b,g,r=cv2.split(p.astype(np.int16))
            return (b>160)&(g>120)&(b>r+45)
        sides = [mask(img[y1:y2,x:x+7]).any(axis=1).mean()
                 for x in (left-2,left+325)]
        edges = [mask(img[max(200,y-5):min(610,y+6),left+6:left+320]).mean(axis=1)
                 for y in (top,top+136) if max(200,y-5)<min(610,y+6)]
        if min(sides) >= .85 and any(float(e.max()) >= .70 for e in edges):
            return cell['xy']
    # Standard fully visible cards (including occupied result receipts).
    for left in (236,568,900):
        p=img[200:607,left+6:left+320].astype(float);b,g,r=cv2.split(p)
        rows=np.flatnonzero(((b>160)&(g>120)&(b>r+45)).mean(axis=1)>.7)
        if len(rows):
            top=200+int(rows[0])
            if top+125<=612 and blue(img,(left,top+15,5,95)):
                return [left+160,top+65]
    return []


def right_cards(img):
    out=[]
    for y in title_rows(img,985,1210,195,605):
        top=y-1
        if top+105>612:continue
        p=img[top+50:top+113,990:1140]
        # Text and icon pixels, excluding volatile borders and numeric values at right.
        gray=cv2.cvtColor(cv2.resize(p,(100,42)),cv2.COLOR_BGR2GRAY)
        key=hashlib.sha256((gray>145).tobytes()).hexdigest()[:16]
        empty=locate(img,'empty_cell',[900,top,1230,min(top+35,610)],threshold=.84) is not None
        out.append({'xy':[1060,top+65],'top':top,'key':key,
                    'token':token(img,(920,top+12,290,110)),
                    'red':v.reg_red_at(img,910,top+40+32),
                    'selected':blue(img,(898,top+12,5,90)), 'empty':empty})
    return out


def result_token(img):
    # Card nameplates are opaque/static while the result background sparkles.
    # Do not let a changing background acknowledge a new purchase.
    boxes=[(126,286,134,40),(354,200,134,40),(574,170,134,40),(794,200,134,40),
           (1019,286,134,40),(126,540,134,40),(354,633,134,36),
           (574,674,134,32),(794,633,134,36),(1019,540,134,40)]
    buf=[]
    for x,y,w,h in boxes:
        patch=cv2.cvtColor(img[y:y+h,x:x+w],cv2.COLOR_BGR2GRAY)
        buf.append((cv2.resize(patch,(67,20))>70).tobytes())
    return hashlib.sha256(b''.join(buf)).hexdigest()[:20]
