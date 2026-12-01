"""Independent continuous-LP certificate verification (no solver imports).

Primal min 1^T x: L<=Ax<=U, x>=0.
Dual max L^T y-U^T z: A^T(y-z)<=1, y,z>=0.
All arithmetic is floating point. NUMERICALLY_VERIFIED is not a formal proof.
"""
import math


def _finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def verify_primal_dual(A, L, U, x, y, z, *, solver_status='OPTIMAL',
                       model_type='LP', atol=1e-7, rtol=1e-9):
    base={'solver_status':solver_status, 'model_type':model_type,
          'tolerances':{'absolute':atol,'relative':rtol}, 'formal_proof':False}
    if model_type!='LP':
        return {**base,'status':'INCONCLUSIVE','reason':'Only the continuous LP is certified; MILP needs an integer proof/bound.'}
    if solver_status!='OPTIMAL':
        return {**base,'status':'INCONCLUSIVE','reason':'No optimal solver status; infeasibility/unboundedness not independently certified.'}
    try:
        if not _finite(atol) or not _finite(rtol) or atol<0 or rtol<0: raise ValueError('invalid tolerance')
        m,n=len(L),len(x)
        if not m or not n or len(U)!=m or len(y)!=m or len(z)!=m or len(A)!=m or any(len(row)!=n for row in A):
            raise ValueError('dimension mismatch')
        if not all(_finite(v) for seq in [L,U,x,y,z,*A] for v in seq): raise ValueError('nonfinite/nonnumeric input')
        if any(v<0 or v>1 for row in A for v in row) or any(l<0 or u<l for l,u in zip(L,U)):
            raise ValueError('invalid fractions or bounds')
        supply=[math.fsum(a*v for a,v in zip(row,x)) for row in A]
        dual_lhs=[math.fsum(A[j][i]*(y[j]-z[j]) for j in range(m)) for i in range(n)]
        primal=math.fsum(x)
        dual=math.fsum(l*v-u*w for l,u,v,w in zip(L,U,y,z))
        lower_slack=[s-l for s,l in zip(supply,L)]
        upper_slack=[u-s for s,u in zip(supply,U)]
        reduced=[1-v for v in dual_lhs]
        comp_lower=[v*s for v,s in zip(y,lower_slack)]
        comp_upper=[v*s for v,s in zip(z,upper_slack)]
        comp_products=[v*s for v,s in zip(x,reduced)]
        numbers=[*supply,*dual_lhs,primal,dual,*comp_lower,*comp_upper,*comp_products]
        if not all(math.isfinite(v) for v in numbers): raise ValueError('arithmetic overflow')
        bound_tol=[atol+rtol*max(1,abs(l),abs(u),abs(s)) for l,u,s in zip(L,U,supply)]
        objective_tol=atol+rtol*max(1,abs(primal),abs(dual))
        sign_tol=atol  # Do not relax multiplier signs in proportion to their magnitude.
        checks={
            'primal_feasibility': all(v>=-sign_tol for v in x) and all(l-t<=s<=u+t for l,u,s,t in zip(L,U,supply,bound_tol)),
            'dual_feasibility': all(v>=-sign_tol for v in [*y,*z]) and all(v<=1+atol+rtol for v in dual_lhs),
            'duality_gap': abs(primal-dual)<=objective_tol,
            'complementary_slackness': all(abs(v)<=objective_tol for v in [*comp_lower,*comp_upper,*comp_products]),
            'solver_status': True,
        }
        return {**base,'status':'NUMERICALLY_VERIFIED' if all(checks.values()) else 'FAIL',
                'checks':checks,'supplied':supply,'primal_objective':primal,'dual_objective':dual,
                'duality_gap':primal-dual,'objective_tolerance':objective_tol,
                'max_primal_violation':max([0,*[-v for v in x],*[-v for v in lower_slack],*[-v for v in upper_slack]]),
                'max_dual_violation':max([0,*[-v for v in y],*[-v for v in z],*[v-1 for v in dual_lhs]]),
                'complementary_slackness':{'lower':comp_lower,'upper':comp_upper,'products':comp_products},
                'dual_variables':{'lower_y':list(y),'upper_z':list(z)},'dual_lhs':dual_lhs}
    except (ValueError,TypeError,OverflowError) as exc:
        return {**base,'status':'FAIL','reason':str(exc)}


def verify_model_result(model, result, *, atol=1e-7, rtol=1e-9):
    """Decode SciPy B=[A,-A] marginals; reconstruct primal from named products."""
    try:
        if any(k in model for k in ('stages','single_application_limits','integrality','fixed_costs','area')) or any(
            any(k in p for k in ('stock_kg_per_ha','package_kg_per_ha','integer','fixed_cost')) for p in model['products']):
            return {'status':'INCONCLUSIVE','reason':'Additional constraints are outside the certified LP contract'}
        ns=[n for n in ('n','p2o5','k2o') if n in model['constraints']]
        products=model['products']; names=[p['name'] for p in products]
        if len(set(names))!=len(names): raise ValueError('duplicate model products')
        weights={}
        for item in result.get('products',[]):
            if item['name'] in weights or item['name'] not in names: raise ValueError('unknown/duplicate solution product')
            weights[item['name']]=item['kg_per_ha']
        marginals=result.get('certificate',{}).get('inequality_marginals')
        if result.get('status')!='OPTIMAL':
            return {'status':'INCONCLUSIVE','solver_status':result.get('status'),'reason':'No optimal solution certificate'}
        if not isinstance(marginals,list) or len(marginals)!=2*len(ns):
            return {'status':'INCONCLUSIVE','reason':'Missing or wrong-length dual certificate'}
        if not all(_finite(v) for v in marginals): raise ValueError('invalid certificate values')
        r=verify_primal_dual([[p[n] for p in products] for n in ns],
            [model['constraints'][n]['lower'] for n in ns],[model['constraints'][n]['upper'] for n in ns],
            [weights.get(name,0) for name in names],[-marginals[2*j+1] for j in range(len(ns))],
            [-marginals[2*j] for j in range(len(ns))],solver_status=result['status'],atol=atol,rtol=rtol)
        if r['status']=='NUMERICALLY_VERIFIED':
            obj=result.get('objective_kg_per_ha'); supply=result.get('supplied_kg_per_ha',{})
            if not _finite(obj) or abs(obj-r['primal_objective'])>r['objective_tolerance'] or any(
                not _finite(supply.get(n)) or abs(supply[n]-r['supplied'][j])>atol+rtol*max(1,abs(r['supplied'][j])) for j,n in enumerate(ns)):
                r.update(status='FAIL',reason='Reported objective/supply differs from independent recomputation')
        r['nutrient_order']=ns
        return r
    except (KeyError,TypeError,ValueError,OverflowError) as exc:
        return {'status':'FAIL','reason':str(exc)}


def verify_linear_program(c, G, h, x, multipliers, *, solver_status='OPTIMAL', atol=1e-7, rtol=1e-9):
    """Independent certificate for min c*x, G*x<=h, x>=0.

    Nonnegative multipliers w give dual max -h*w, -G.T*w<=c.
    Supports signed coefficients/RHS, including lexicographic equality rows.
    """
    base = {'formal_proof': False, 'solver_status': solver_status,
            'tolerances': {'absolute': atol, 'relative': rtol}}
    if solver_status != 'OPTIMAL':
        return {**base, 'status':'INCONCLUSIVE', 'reason':'No optimal certificate; infeasibility is not independently certified'}
    try:
        if not c or len(x)!=len(c) or len(G)!=len(h) or len(h)!=len(multipliers) or any(len(row)!=len(c) for row in G):
            raise ValueError('dimension mismatch')
        if not all(_finite(v) for seq in [c,h,x,multipliers,*G,[atol,rtol]] for v in seq) or min(atol,rtol)<0:
            raise ValueError('nonfinite data or invalid tolerance')
        activity=[math.fsum(a*b for a,b in zip(row,x)) for row in G]
        slack=[b-a for a,b in zip(activity,h)]
        reduced=[c[i]+math.fsum(row[i]*w for row,w in zip(G,multipliers)) for i in range(len(c))]
        primal=math.fsum(a*b for a,b in zip(c,x))
        dual=-math.fsum(a*b for a,b in zip(h,multipliers))
        comp=[a*b for a,b in zip(slack,multipliers)]+[a*b for a,b in zip(x,reduced)]
        if not all(math.isfinite(v) for v in [*activity,*slack,*reduced,primal,dual,*comp]):
            raise ValueError('arithmetic overflow')
        pt=[atol+rtol*max(1,abs(a),abs(b)) for a,b in zip(activity,h)]
        dt=[atol+rtol*max(1,abs(v)) for v in c]
        ot=atol+rtol*max(1,abs(primal),abs(dual))
        checks={'primal_feasibility':all(v>=-atol for v in x) and all(s>=-t for s,t in zip(slack,pt)),
                'dual_feasibility':all(w>=-atol for w in multipliers) and all(v>=-t for v,t in zip(reduced,dt)),
                'duality_gap':abs(primal-dual)<=ot,
                'complementary_slackness':all(abs(v)<=ot for v in comp)}
        return {**base,'status':'NUMERICALLY_VERIFIED' if all(checks.values()) else 'FAIL',
                'checks':checks,'primal_objective':primal,'dual_objective':dual,'duality_gap':primal-dual,
                'objective_tolerance':ot,'row_tolerances':pt,'dual_tolerances':dt,
                'max_primal_violation':max([0,*[-s for s in slack],*[-v for v in x]]),
                'max_dual_violation':max([0,*[-s for s in reduced],*[-v for v in multipliers]]),
                'complementarity_products':comp,'activity':activity,'reduced_costs':reduced}
    except (ValueError, TypeError, OverflowError) as exc:
        return {**base,'status':'FAIL','reason':str(exc)}
