"""Versioned external-rule boundary. No SQL access and no agronomic defaults."""
import math
import copy
from unit_converter import convert_area_to_ha
from continuous_lp import strict, relaxed

NUTRIENTS=('n','p2o5','k2o')
AREA={'ha':10000.0,'公頃':10000.0,'m2':1.0,'平方公尺':1.0,'分地':969.917}
UNSUPPORTED={'stock_kg_per_ha','package_kg_per_ha','package_kg','integer','integrality','fixed_cost','fixed_costs','single_application_limits','stock','inventory'}


class Block(ValueError):
    def __init__(self,status,message): self.status=status; super().__init__(message)


def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):
        raise Block('INVALID_INPUT','Expected a finite numeric value')
    return float(v)


def approved(record):
    a=record.get('approval',{})
    if not isinstance(a,dict) or a.get('status')!='APPROVED' or not a.get('reviewer') or not a.get('record_id'):
        raise Block('REQUIRES_EXPERT_REVIEW','Missing external approval record')


def unsupported(value):
    if isinstance(value,dict):
        if UNSUPPORTED.intersection(value): raise Block('UNSUPPORTED_MODEL','Inventory, integer/package, fixed cost or single-application constraints not modeled')
        for v in value.values(): unsupported(v)
    elif isinstance(value,list):
        for v in value: unsupported(v)


def select_rules(q):
    crop=q['crop_name']; period=q['period']; stages=q['stages']
    if not crop or not period or not stages or len(set(stages))!=len(stages) or 'total' in stages and stages!=['total']:
        raise Block('INVALID_INPUT','Specify unique stages, or [total] for whole-cycle only')
    conditions=q.get('conditions',{}); soil=q.get('soil',{}); buckets={}; warnings=[]
    for r in q['rules']:
        extra=set(r)-{'rule_id','version','crop_name','period','stage','nutrient','lower','upper','unit','conditions','source','approval','independent_of_soil','soil','soil_adjusted'}
        if extra: raise Block('UNSUPPORTED_MODEL','Unsupported rule fields: '+str(sorted(extra)))
        if r.get('crop_name')!=crop or r.get('period')!=period: continue
        if r.get('stage') not in stages+['total']: continue
        required=r.get('conditions',{})
        if any(k not in conditions for k in required):
            raise Block('NEED_MORE_DATA','Missing cultivation conditions: '+str([k for k in required if k not in conditions]))
        if any(conditions[k]!=v for k,v in required.items()): continue
        s=r.get('soil'); priority=1
        if s:
            obs=soil.get(s['indicator'])
            if not obs or obs.get('method')!=s['method'] or obs.get('unit')!=s['unit']:
                warnings.append('Soil rule unavailable: '+r.get('rule_id','unknown')); continue
            value=number(obs['value']); lo=number(s['min']) if s.get('min') is not None else -math.inf
            hi=number(s['max']) if s.get('max') is not None else math.inf
            if lo>hi: raise Block('INVALID_INPUT','Invalid soil class bounds')
            if value<lo or value>hi or value==lo and not s.get('min_inclusive',True) or value==hi and not s.get('max_inclusive',True): continue
            priority=2
        elif soil and r.get('independent_of_soil') is not True:
            continue
        n=r.get('nutrient')
        if n not in NUTRIENTS or r.get('unit')!='kg/ha': raise Block('INVALID_INPUT','Unknown nutrient or incompatible rule unit')
        l,u=number(r['lower']),number(r['upper'])
        if l<0 or u<l: raise Block('INVALID_INPUT','Invalid recommendation bounds')
        key=(r['stage'],n); buckets.setdefault(key,[]).append((priority,r))
    selected=[]
    for key,items in buckets.items():
        priority=max(p for p,r in items); candidates=[r for p,r in items if p==priority]
        if len(candidates)!=1: raise Block('RULE_CONFLICT','Overlapping rules: '+str(key))
        r=candidates[0]; approved(r)
        if not r.get('rule_id') or not r.get('version') or not all(r.get('source',{}).get(k) for k in ('document','page','table')):
            raise Block('NEED_MORE_DATA','Rule source/version incomplete')
        selected.append(r)
    for stage in stages:
        if any((stage,n) not in buckets for n in NUTRIENTS):
            raise Block('NEED_MORE_DATA','Missing applicable N/P2O5/K2O bounds for '+stage)
    if soil and not any(r.get('soil') for r in selected): warnings.append('Soil values were not used to adjust bounds; explicitly soil-independent general rules selected')
    return selected,warnings


def products(items):
    if not items: raise Block('NEED_MORE_DATA','No specified products')
    ids=[]
    for p in items:
        if not all(p.get(k) for k in ('product_id','name','source')) or p.get('basis')!='mass_fraction':
            raise Block('INVALID_INPUT','Product identity, label source and mass_fraction basis required')
        if any(not 0<=number(p[n])<=1 for n in NUTRIENTS): raise Block('INVALID_INPUT','Product fraction outside [0,1]')
        ids.append(p['product_id'])
    if len(ids)!=len(set(ids)): raise Block('INVALID_INPUT','Duplicate product ID')
    return items


def credits(q, rules):
    result=[0.0]*len(rules)
    for a in q.get('applied',[]):
        approved(a)
        if not a.get('credit_rule_id') or not a.get('source') or not a.get('date') or a.get('period')!=q['period'] or a.get('stage') not in q['stages']:
            raise Block('NEED_MORE_DATA','Applied nutrient record needs credit rule, source, date, period and stage')
        if a.get('unit')!='kg/ha' or a.get('basis')!='N-P2O5-K2O': raise Block('INVALID_INPUT','Applied nutrients require normalized kg/ha N-P2O5-K2O')
        vals={n:number(a['nutrients'][n]) for n in NUTRIENTS}
        if any(v<0 for v in vals.values()): raise Block('INVALID_INPUT','Negative credit')
        for j,r in enumerate(rules):
            if r['stage'] in (a['stage'],'total'): result[j]+=vals[r['nutrient']]
    return result


def build(q,rules,ps,credit):
    variables=[{'stage':s,'product_id':p['product_id']} for s in q['stages'] for p in ps]
    B=[[p[r['nutrient']] if r['stage'] in (s,'total') else 0.0 for s in q['stages'] for p in ps] for r in rules]
    L=[r['lower']-v for r,v in zip(rules,credit)]; U=[r['upper']-v for r,v in zip(rules,credit)]
    return {'B':B,'L':L,'U':U,'variables':variables,'credits':credit,'rules':rules,'products':ps}


def validate_model(q,model,area_ha):
    """Reconstruct expected coefficients and credited bounds from original records."""
    errors=[]; lookup={p['product_id']:p for p in model['products']}
    expected_area=number(q['area']['value'])*AREA[q['area']['unit']]/10000
    if not math.isclose(area_ha,expected_area,rel_tol=1e-12): errors.append('area')
    for j,r in enumerate(model['rules']):
        credit=0.0
        for a in q.get('applied',[]):
            if r['stage']=='total' or r['stage']==a['stage']: credit+=a['nutrients'][r['nutrient']]
        if model['L'][j]!=r['lower']-credit or model['U'][j]!=r['upper']-credit: errors.append('bounds/credits')
        for i,v in enumerate(model['variables']):
            expected=lookup[v['product_id']][r['nutrient']] if r['stage']=='total' or r['stage']==v['stage'] else 0
            if model['B'][j][i]!=expected: errors.append('composition/stage')
    return {'status':'PASS' if not errors else 'FAIL','errors':errors,'area_ha':expected_area}


def validate_solver_model(model, solved):
    """Bind the certified standard LP to the independently checked nutrient model."""
    if solved['status'] not in ('OPTIMAL','INFEASIBLE'):
        return {'status':'INCONCLUSIVE','errors':[]}
    actual=solved.get('model',{}); errors=[]
    if actual.get('c')!=[1.0]*len(model['variables']): errors.append('objective coefficients')
    G=actual.get('G',[]); h=actual.get('h',[])
    if len(G)!=2*len(model['rules']) or len(h)!=len(G): errors.append('constraint dimensions')
    else:
        for j,row in enumerate(model['B']):
            if G[2*j]!=row or G[2*j+1]!=[-v for v in row] or h[2*j]!=model['U'][j] or h[2*j+1]!=-model['L'][j]:
                errors.append('standard form differs from nutrient bounds')
    return {'status':'FAIL' if errors else 'PASS','errors':errors}


def describe(solved,model,ha):
    if solved.get('status')!='OPTIMAL': return solved
    x=solved['x'][:len(model['variables'])]; weights=[]
    for v,w in zip(model['variables'],x):
        weights.append({**v,'kg_per_ha':w,'kg_field':w*ha,'display_kg_field':round(w*ha,3)})
    balances=[]; rounded_ok=True
    for row,l,u,r,credit in zip(model['B'],model['L'],model['U'],model['rules'],model['credits']):
        s=math.fsum(a*w for a,w in zip(row,x)); rounded=math.fsum(a*w['display_kg_field']/ha for a,w in zip(row,weights))
        tol=1e-7+1e-9*max(1,abs(l),abs(u),abs(s))
        rounded_ok &= l-tol<=rounded<=u+tol
        balances.append({'rule_id':r['rule_id'],'stage':r['stage'],'nutrient':r['nutrient'],
            'lower':r['lower'],'upper':r['upper'],'credited':credit,'new_supply':s,'total_supply':s+credit,
            'shortfall':max(0,l-s),'excess':max(0,s-u)})
    return {**solved,'products':weights,'objective_kg_per_ha':math.fsum(x),'objective_kg_field':math.fsum(x)*ha,
            'balances':balances,'rounded_display_feasible':bool(rounded_ok),
            'display_warning':None if rounded_ok else '三位小數展示值不符合原限制；不得以展示值替代未取整解。'}


def _run(q):
    unsupported(q)
    required={'schema_version','crop_name','area','period','stages','rules','products'}
    missing=required-set(q)
    if missing: raise Block('NEED_MORE_DATA','Missing fields: '+str(sorted(missing)))
    unknown=set(q)-required-{'conditions','soil','alternative_products','applied','pending_issues'}
    if unknown: raise Block('UNSUPPORTED_MODEL','Unsupported input fields: '+str(sorted(unknown)))
    if q.get('pending_issues'): raise Block('REQUIRES_EXPERT_REVIEW',str(q['pending_issues']))
    if q['schema_version']!='2.0': raise Block('INVALID_INPUT','Unsupported schema_version')
    area=q['area']; number(area['value'])
    if area['unit'] not in AREA: raise Block('INVALID_INPUT','Unsupported area unit')
    ha,_=convert_area_to_ha(area['value'],area['unit'])
    if not math.isfinite(ha) or ha<=0: raise Block('INVALID_INPUT','Area must be positive')
    for obs in q.get('soil',{}).values():
        number(obs['value'])
        if not obs.get('method') or not obs.get('unit'): raise Block('NEED_MORE_DATA','Soil method/unit missing')
    q=copy.deepcopy(q)
    matching=[r for r in q['rules'] if r.get('crop_name')==q['crop_name'] and r.get('period')==q['period']]
    total_only=bool(matching) and all(r.get('stage')=='total' for r in matching)
    if total_only and q['stages']!=['total']:
        if q.get('applied'): raise Block('NEED_MORE_DATA','Normalize applied records to total period before total-only calculation')
        q['stages']=['total']
    rules,warnings=select_rules(q)
    if total_only: warnings.append('Only whole-cycle rules available; no stage allocation inferred')
    credit=credits(q,rules)
    ps=products(q['products']); alternatives=q.get('alternative_products',[])
    if alternatives: products(ps+alternatives)
    model=build(q,rules,ps,credit); mc=validate_model(q,model,ha)
    if mc['status']!='PASS': raise Block('MODEL_VALIDATION_FAILED',str(mc))
    original=strict(model['B'],model['L'],model['U']); solved=original; diagnostic=None; expanded=False
    binding=validate_solver_model(model,original)
    if binding['status']=='FAIL':
        original['status']='MODEL_VALIDATION_FAILED'; mc=binding
    if original['status']=='INFEASIBLE':
        d=relaxed(model['B'],model['L'],model['U'])
        if d['status']=='RELAXED_DIAGNOSTIC': d['solution']=describe(d['phase_two'],model,ha)
        diagnostic=d
        if alternatives:
            expanded=True; model=build(q,rules,ps+alternatives,credit); mc=validate_model(q,model,ha)
            if mc['status']!='PASS': raise Block('MODEL_VALIDATION_FAILED',str(mc))
            solved=strict(model['B'],model['L'],model['U'])
    binding=validate_solver_model(model,solved)
    if binding['status']=='FAIL':
        solved['status']='MODEL_VALIDATION_FAILED'; mc=binding
    solution=describe(solved,model,ha)
    evidence={'status':'PASS','basis':'External approval supplied by trusted MaiAgent boundary; not independently authenticated or rechecked against handbook',
              'rules':rules,'warnings':warnings}
    authorized=solved['status']=='OPTIMAL' and solved['verification']['status']=='NUMERICALLY_VERIFIED' and mc['status']=='PASS'
    return {'schema_version':'2.0','status':solved['status'],'crop_name':q['crop_name'],'area_ha':ha,
            'prescription_authorized':authorized,'authorization_scope':'Unrounded continuous solution under externally approved rules; no field-effect proof',
            'used_alternatives':expanded,'specified_attempt':original,'model':model,'solution':solution,'diagnostic':diagnostic,
            'validation':{'evidence':evidence,'model':mc,'solution':solved['verification']}}


def run(q):
    try: result=_run(q)
    except Block as exc: result={'status':exc.status,'message':str(exc),'prescription_authorized':False}
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError) as exc:
        result={'status':'INVALID_INPUT','message':'Malformed v2 input: '+str(exc),'prescription_authorized':False}
    if 'validation' not in result:
        evidence_status=result['status'] if result['status'] in ('NEED_MORE_DATA','REQUIRES_EXPERT_REVIEW','RULE_CONFLICT') else 'INCONCLUSIVE'
        result['validation']={'evidence':{'status':evidence_status,'reason':result.get('message')},
                              'model':{'status':'FAIL' if result['status']=='INVALID_INPUT' else 'INCONCLUSIVE'},
                              'solution':{'status':'INCONCLUSIVE','reason':'No verified solution'}}
    result['markdown_report']=f"# 施肥計算\n\n狀態：{result['status']}；原區間處方通過：{result['prescription_authorized']}\n"
    if result.get('solution',{}).get('products'):
        result['markdown_report']+='\n|期別|產品|kg/ha（未取整）|全田 kg（未取整）|\n|---|---|---:|---:|\n'
        for p in result['solution']['products']:
            result['markdown_report']+=f"|{p['stage']}|{p['product_id']}|{p['kg_per_ha']}|{p['kg_field']}|\n"
        result['markdown_report']+='\n驗證、來源及限制詳見 JSON validation/model；數學最適不證明田間效果。\n'
    if result.get('diagnostic'): result['markdown_report']+='\n存在最小違反量診斷，僅供比較，禁止當作合格處方。詳見 JSON diagnostic。\n'
    return result
