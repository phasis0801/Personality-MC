"""Reconcile an interrupted transaction only at a verified top-level UI.
A missing receipt is never success. Re-enter a workflow using live inventory.
"""
from . import workflows
from .types import SUMMON_PURCHASE_EVENTS

BULK_MODES={'hero','exclusive','accessory','gear','gem'}
KNOWN_MODES=BULK_MODES|{'soul','register','sweep','gem_register','gem_awaken','breakthrough'}

def safe_boundary(obs):
    if not obs.local:return False
    if obs.state=='home':return True
    if obs.state!='shop':return False
    # The detector must positively recognize both the shop and its tab. Do
    # not infer a boundary from an unknown screen or an unverified dialog.
    return obs.facts.get('tab') in (0,1,2,3,4)

def can_reconcile(mode,action,obs,stable,elapsed):
    return (mode in KNOWN_MODES and action.kind=='commit'
            and stable>=2 and elapsed>=action.timeout and safe_boundary(obs)
            and not action.source.matches(obs)
            and not any(x.matches(obs) for x in action.expected))

def archive_and_replan(planner,action,obs,sent_wall):
    c=planner.ctx;mode=planner.mode
    row,col=c.get('row',0),c.get('column',0)
    record={'event':action.event,'name':action.name,'sent_wall':sent_wall,
            'returned_to':obs.state,'phase':c.get('phase'),
            'row':row,'column':col,'grid':list(c.get('grid') or []),
            'slot':c.get('slot',-1)}
    if mode=='gem_register':
        cell=c.get('gem_cell') or {}
        if cell.get('id'):
            held=c.setdefault('gem_unverified',{}).setdefault(f'{row}:{col}',[])
            if cell['id'] not in held:held.append(cell['id'])
            record['cell_id']=cell['id']
    elif mode=='gem_awaken':
        target=c.get('gem_target') or {}
        record['target']=dict(target)
        record['group']=c.get('awaken_active_tab')
    elif mode=='breakthrough':
        record['before_key']=c.get('before_key','')
        # A changed equipment identity after an uncertain evolution cannot
        # safely authorize further resource spending. Hold the affected grid.
        # If there is no target grid, leave the transaction unresolved.
        if not c.get('grid'):return False
    records=c.setdefault('unverified_return_records',[])
    records.append(record)
    del records[:-100]
    c['unverified_return_count']=c.get('unverified_return_count',0)+1
    c.update(armed='',summon_next='repeat')
    c.pop('summon_result_due_v8129',None)
    c.pop('scroll_guard_v8126',None)
    if mode in BULK_MODES:
        # Preserve the interrupted management stage. A fresh live inventory
        # inspection is required before another strengthen/fuse/sale commit.
        if action.event in SUMMON_PURCHASE_EVENTS:c['phase']='summon'
        elif action.event=='strength_committed':c['phase']='strength'
        elif action.event=='fusion_committed':c['phase']='fusion'
        elif action.event=='sale_committed':c['phase']='sell'
    elif mode=='sweep':
        c['sweeps_unverified']=c.get('sweeps_unverified',0)+1
    elif mode=='register':
        c.update(grid=[],slot=-1,visited=[])
    elif mode=='gem_register':
        c.update(gem_cell=None,page=0,page_seen=[],bottom_hits=0,scroll_count=0,
                 reset_scroll=False)
        c.pop('scan_error',None)
    elif mode=='gem_awaken':
        # The viewport was lost at a top-level screen. Only now may the
        # current group descend again. Completed groups and totals survive.
        tab=c.get('awaken_active_tab')
        c['awaken_bottom_tabs']=[x for x in c.get('awaken_bottom_tabs',[]) if x!=tab]
        c.update(gem_target={},gem_seek='',gem_material_last=None)
        workflows.reset_awaken_bottom(c)
        c.pop('scan_error',None)
    elif mode=='breakthrough':
        grid=list(c['grid'])
        if grid not in c.setdefault('visited',[]):c['visited'].append(grid)
        c.update(grid=[],slot=-1,upgrade_stage='scan',page=0,bottom_hits=0,
                 scroll_count=0,reset_scroll=True,touched=[],touched_keys=[])
        c.pop('scan_error',None)
    return True
