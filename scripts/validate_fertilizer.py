"""Independent arithmetic and primal/dual certificate checker; never calls a solver.
Fractions: N/P2O5/K2O; product quantities and bounds: kg/ha.
PASS is scoped to listed checks, never proof of field efficacy.
"""
import math

NUTRIENTS = ('n', 'p2o5', 'k2o')
TOL = 1e-7

def number(x, lower=0, upper=math.inf):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and lower <= x <= upper

def report(checks):
    priority = ('FAIL', 'INCONCLUSIVE', 'REQUIRES_EXPERT_REVIEW', 'PASS')
    return {'status': next(s for s in priority if any(c['status']==s for c in checks)), 'checks': checks,
            'completed': [c['name'] for c in checks if c['status'] in ('PASS','FAIL')],
            'not_completed': [c['name'] for c in checks if c['status'] not in ('PASS','FAIL')]}

def validate_input(model):
    errors=[]
    if not isinstance(model, dict):
        return ['model must be an object']
    products, constraints = model.get('products'), model.get('constraints')
    if not isinstance(products,list) or not products: errors.append('products required')
    else:
        names=[]
        for p in products:
            if not isinstance(p,dict): errors.append('product object required'); continue
            names.append(p.get('name'))
            if not isinstance(p.get('name'),str) or not p['name']: errors.append('product name required')
            for n in NUTRIENTS:
                if not number(p.get(n),0,1): errors.append(f'{p.get("name")}.{n}: fraction must be finite in [0,1]')
            for k in ('stock_kg_per_ha','package_kg_per_ha'):
                if k in p and (not number(p[k]) or (k.startswith('package') and p[k]==0)): errors.append(k)
        if len(set(str(n) for n in names)) != len(names): errors.append('duplicate product names')
    if not isinstance(constraints,dict) or not constraints: errors.append('constraints required')
    else:
        for n,c in constraints.items():
            if n not in NUTRIENTS or not isinstance(c,dict): errors.append('unknown nutrient or invalid constraint'); continue
            if not number(c.get('lower')) or not number(c.get('upper')): errors.append(f'{n}: finite nonnegative bounds required')
            if 'unit' in c and c['unit']!='kg/ha': errors.append('unit must be kg/ha')
            if 'basis' in c and c['basis']!=dict(zip(NUTRIENTS,('N','P2O5','K2O')))[n]: errors.append('basis mismatch')
        periods={str(c.get('period')) for c in constraints.values() if isinstance(c,dict) and 'period' in c}
        if len(periods)>1: errors.append('period mismatch')
    return errors

def validate_solution(model, result, tol=TOL):
    checks=[]
    def add(name,status,detail=''): checks.append(dict(name=name,status=status,detail=detail))
    errors=validate_input(model)
    add('input','FAIL' if errors else 'PASS',errors)
    if errors: return report(checks)
    products=model['products']; constraints=model['constraints']; lookup={p['name']:p for p in products}
    if result.get('status') not in ('OPTIMAL','FEASIBLE'):
        add('solution','INCONCLUSIVE','No primal solution; infeasibility is not independently certified')
        return report(checks)
    x={n:0.0 for n in lookup}; seen=set()
    try:
        for item in result['products']:
            name=item['name']; weight=item['kg_per_ha']
            if name not in x or name in seen or not number(weight): raise ValueError('invalid/duplicate product or weight')
            seen.add(name); x[name]=weight
    except (KeyError,TypeError,ValueError) as exc:
        add('weights','FAIL',str(exc)); return report(checks)
    add('nonnegative','PASS')
    supply={n:math.fsum(x[p['name']]*p[n] for p in products) for n in NUTRIENTS}
    for n,c in constraints.items():
        add('balance.'+n,'PASS' if c['lower']-tol <= supply[n] <= c['upper']+tol else 'FAIL',supply[n])
    claimed=result.get('supplied_kg_per_ha',{})
    add('reported_supply','PASS' if all(number(claimed.get(n)) and abs(claimed[n]-supply[n])<=tol for n in constraints) else 'FAIL')
    obj=math.fsum(x.values())
    add('objective','PASS' if number(result.get('objective_kg_per_ha')) and abs(obj-result['objective_kg_per_ha'])<=tol else 'FAIL',obj)
    for p in products:
        for k in ('stock_kg_per_ha','package_kg_per_ha'):
            if k in p:
                q=x[p['name']]; lim=p[k]
                ok=q<=lim+tol if k.startswith('stock') else abs(q/lim-round(q/lim))<=tol
                add(p['name']+'.'+k,'PASS' if ok else 'FAIL')
    for k in ('stages','single_application_limits','area'):
        if k in model: add(k,'INCONCLUSIVE','Extension not supported by this LP contract; prescription blocked')
    # min c*x, B*x<=b, x>=0. Dual y<=0, B^T*y<=c; b*y is a lower bound.
    rows=[]; rhs=[]
    for n in NUTRIENTS:
        if n in constraints:
            row=[p[n] for p in products]
            rows.extend([row,[-v for v in row]])
            rhs.extend([constraints[n]['upper'],-constraints[n]['lower']])
    dual=result.get('certificate',{}).get('inequality_marginals')
    if not isinstance(dual,list) or len(dual)!=len(rhs):
        add('optimality','INCONCLUSIVE','Missing dual certificate')
    elif not all(number(v,-math.inf,0) for v in dual): add('optimality','FAIL','Invalid dual signs/values')
    else:
        dual_ok=all(sum(rows[i][j]*dual[i] for i in range(len(rows)))<=1+tol for j in range(len(products)))
        bound=sum(b*y for b,y in zip(rhs,dual)); gap=obj-bound
        add('optimality','PASS' if dual_ok and abs(gap)<=tol else 'FAIL',{'dual_bound':bound,'absolute_gap':gap,'tolerance':tol,'kind':'floating-point primal/dual check'})
    add('agronomy','REQUIRES_EXPERT_REVIEW','Source authenticity, crop/method applicability and product composition require external review')
    return report(checks)

def validate_legacy_input(data):
    if not isinstance(data,dict): return ['input must be an object']
    if 'optimization_model' in data: return validate_input(data['optimization_model'])
    errors=[]
    if 'area_value' in data and (not number(data['area_value']) or data['area_value']==0): errors.append('positive finite area required')
    rule=data.get('recommendation_rule',{})
    if isinstance(rule,dict):
        base=rule.get('base_npk_ha')
        if base is not None and (not isinstance(base,list) or len(base)!=3 or not all(number(v) for v in base)): errors.append('base_npk_ha must contain three nonnegative finite values')
        stages=rule.get('stage_ratios',data.get('stage_ratios'))
        if stages is not None:
            if not isinstance(stages,list) or not stages: errors.append('stage ratios required')
            else:
                for k in ('n_ratio','p_ratio','k_ratio'):
                    if any(not isinstance(s,dict) or not number(s.get(k),0,100) for s in stages): errors.append(k)
                    elif abs(sum(s[k] for s in stages)-100)>TOL: errors.append(k+' must sum to 100')
    soil=data.get('soil') or {}
    if not isinstance(soil,dict): errors.append('soil object required')
    else:
        for k in ('ph','om_percent','available_p_ppm','exchangeable_k_ppm','ec_dsm'):
            if k in soil and soil[k] is not None and not number(soil[k],0,14 if k=='ph' else 100 if k=='om_percent' else math.inf): errors.append(k)
    credit=data.get('nutrient_credits') or {}
    if not isinstance(credit,dict): errors.append('credits object required')
    else:
        allowed={'compost_kg','compost_npk_pct','compost_avail_rate','crop_residue_npk_kg','irrigation_water_npk_kg','applied_fertilizer_npk_kg'}
        if set(credit)-allowed: errors.append('unknown credit fields')
        for k,v in credit.items():
            if k.endswith('_npk_kg') or k=='compost_npk_pct':
                if not isinstance(v,list) or len(v)!=3 or not all(number(q,0,100 if k.endswith('pct') else math.inf) for q in v): errors.append(k)
            elif not number(v,0,1 if k=='compost_avail_rate' else math.inf): errors.append(k)
    return errors

def validate_legacy_result(data, result):
    checks=[]
    def add(n,s,d=''): checks.append(dict(name=n,status=s,detail=d))
    add('input','PASS')
    stages=result.get('stages')
    if stages is None:
        add('prescription','INCONCLUSIVE','No candidate generated')
        return report(checks)
    # Read composition data only, never reuse the production calculation/solver.
    from fertilizer_db import FERTILIZER_DATABASE
    db={name:{k:v[k] for k in ('n','p','k')} for name,v in FERTILIZER_DATABASE.items()}
    db.update({p['name']:p for p in data.get('custom_fertilizers',[])})
    for stage in stages:
        supply=[0.,0.,0.]
        try:
            for item in stage['fertilizers']:
                p=db[item['fertilizer_name']]; w=item['weight_kg']
                if not number(w) or not all(number(p[k],0,100) for k in ('n','p','k')): raise ValueError('weight/composition')
                for j,k in enumerate(('n','p','k')): supply[j]+=w*p[k]/100
            # Legacy target/supply fields are rounded to 0.01 kg; allow that display interval only.
            ok=all(s+.005+TOL>=t for s,t in zip(supply,stage['target_npk_kg']))
            ok=ok and all(abs(s-t)<=.005+TOL for s,t in zip(supply,stage['supplied_npk_kg']))
            add('stage.'+stage['stage_name'],'PASS' if ok else 'FAIL',supply)
        except (KeyError,ValueError,TypeError): add('stage','FAIL','Unknown composition or invalid weight')
    ha=result['ha_area']; net=result['total_adjusted_npk_kg']; gross=result['gross_npk_total_kg']
    credits=result['nutrient_credits']['applied_credits_kg']
    add('credit_subtraction','PASS' if all(abs(max(0,g-c)-n)<=.011 for g,c,n in zip(gross,credits,net)) else 'FAIL')
    add('stage_conservation','PASS' if all(abs(sum(s['target_npk_kg'][j] for s in stages)-net[j])<=.005*(len(stages)+1)+TOL for j in range(3)) else 'FAIL')
    add('area_scaling','PASS' if all(abs(result['npk_per_ha'][j]*ha-net[j])<=.005*(ha+1)+TOL and abs(result['npk_per_fen'][j]*ha/.0969917-net[j])<=.005*(ha/.0969917+1)+TOL for j in range(3)) else 'FAIL')
    method=result.get('soil_assessment',{}).get('method_validation',{})
    add('soil_method','PASS' if method.get('is_valid',False) else 'INCONCLUSIVE')
    add('optimality','INCONCLUSIVE','Greedy heuristic has no optimality certificate or modeled upper bounds')
    add('agronomy','REQUIRES_EXPERT_REVIEW','Built-in soil, credit, stage, single-dose and product rules lack verified provenance; no formal prescription allowed')
    return report(checks)
