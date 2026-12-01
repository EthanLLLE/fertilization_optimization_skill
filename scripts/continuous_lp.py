"""Continuous LP execution and lexicographic diagnostic; no agronomic defaults."""
from primal_dual_validator import verify_linear_program


def solve(c, G, h):
    model={'c':c,'G':G,'h':h,'variable_bounds':'nonnegative'}
    try:
        from scipy.optimize import linprog
        r=linprog(c,A_ub=G,b_ub=h,bounds=(0,None),method='highs')
    except Exception as exc:
        return {'status':'SOLVER_FAILURE','message':str(exc),'model':model,
                'verification':{'status':'INCONCLUSIVE'}}
    status={0:'OPTIMAL',1:'LIMIT_REACHED',2:'INFEASIBLE',3:'UNBOUNDED',4:'NUMERICAL_FAILURE'}.get(r.status,'SOLVER_FAILURE')
    result={'status':status,'message':r.message,'model':model,
            'verification':{'status':'INCONCLUSIVE','reason':'No optimal certificate; infeasibility not independently certified'}}
    if status=='OPTIMAL':
        x=r.x.tolist(); w=(-r.ineqlin.marginals).tolist()
        check=verify_linear_program(c,G,h,x,w)
        if abs(float(r.fun)-check.get('primal_objective',float('inf')))>check.get('objective_tolerance',0):
            check.update(status='FAIL',reason='Solver objective differs from independent computation')
        result.update(x=x,objective=float(r.fun),certificate={'multipliers':w},verification=check)
        if check['status']!='NUMERICALLY_VERIFIED': result['status']='VERIFICATION_FAILED'
    return result


def rows(B,L,U):
    G=[]; h=[]
    for a,l,u in zip(B,L,U):
        G.extend([list(a),[-v for v in a]]); h.extend([u,-l])
    return G,h


def strict(B,L,U):
    G,h=rows(B,L,U)
    return solve([1.0]*len(B[0]),G,h)


def relaxed(B,L,U):
    n=len(B[0]); m=len(B); G=[]; h=[]
    for j,(a,l,u) in enumerate(zip(B,L,U)):
        upper=list(a)+[0.0]*(2*m); upper[n+2*j+1]=-1
        lower=[-v for v in a]+[0.0]*(2*m); lower[n+2*j]=-1
        G.extend([upper,lower]); h.extend([u,-l])
    deviation=[0.0]*n+[1.0]*(2*m)
    first=solve(deviation,G,h)
    if first['status']!='OPTIMAL': return {'status':first['status'],'phase_one':first,'prescription_authorized':False}
    optimum=first['objective']
    second=solve([1.0]*n+[0.0]*(2*m),G+[deviation,[-v for v in deviation]],h+[optimum,-optimum])
    return {'status':'RELAXED_DIAGNOSTIC' if second['status']=='OPTIMAL' else second['status'],
            'prescription_authorized':False,'minimum_violation':optimum,
            'warning':'不符合原推薦區間，禁止當作合格處方。限制偏差總和不是農藝風險或不重複養分損失。',
            'phase_one':first,'phase_two':second,
            'verification':{'phase_one':first['verification'],'phase_two':second['verification']}}
