"""Evidence-bounded fertilizer-product linear optimization.

This module does not infer agronomic bounds. Callers must provide sourced L/U
constraints in consistent nutrient units and product mass fractions.
"""

from typing import Any, Dict, Sequence
from validate_fertilizer import validate_input, validate_solution


REQUIRED_EVIDENCE_FIELDS = ("source", "location", "unit", "period")


def validate_evidence_constraints(constraints: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Validate normalized RAG evidence before numerical optimization."""
    missing = []
    for nutrient, rule in constraints.items():
        for field in REQUIRED_EVIDENCE_FIELDS:
            if not rule.get(field):
                missing.append(f"{nutrient}.{field}")
        if "lower" not in rule or "upper" not in rule:
            missing.append(f"{nutrient}.lower/upper")
        if rule.get("unit") != "kg/ha":
            missing.append(f"{nutrient}.unit must be kg/ha")
        if rule.get("basis") not in ("N", "P2O5", "K2O"):
            missing.append(f"{nutrient}.basis must be N/P2O5/K2O")
    if missing:
        return {"valid": False, "missing_fields": missing}
    return {"valid": True, "missing_fields": []}


def solve_min_total_weight(products: Sequence[Dict[str, Any]], nutrient_constraints: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Solve min sum(x) subject to L <= A*x <= U, x >= 0.

    Products require ``name`` and mass fractions ``n``, ``p2o5``, ``k2o``.
    Constraints use the same nutrient keys and kg/ha. No defaults are added.
    """
    nutrients = [n for n in ("n", "p2o5", "k2o") if n in nutrient_constraints]
    if not products or not nutrients:
        return {"status": "INSUFFICIENT_MODEL", "message": "缺少肥料產品或養分限制"}
    for nutrient in nutrients:
        c = nutrient_constraints[nutrient]
        if isinstance(c, dict) and ('lower' not in c or 'upper' not in c):
            return {'status': 'INSUFFICIENT_MODEL', 'message': 'Missing bounds'}
    errors = validate_input({'products': list(products), 'constraints': nutrient_constraints})
    if errors:
        return {'status': 'INVALID_INPUT', 'errors': errors}
    if any(c['lower'] > c['upper'] for c in nutrient_constraints.values()):
        return {'status': 'INFEASIBLE', 'message': 'lower > upper'}
    if any('stock_kg_per_ha' in p or 'package_kg_per_ha' in p for p in products):
        return {'status': 'UNSUPPORTED_MODEL', 'message': 'Stock/package constraints are not modeled'}
    try:
        from scipy.optimize import linprog
    except Exception as exc:
        return {"status": "NOT_SOLVED", "message": f"找不到可用線性規劃求解器: {exc}"}
    A = [[float(p.get(n, 0.0)) for p in products] for n in nutrients]
    A_ub, b_ub = [], []
    for row, nutrient in zip(A, nutrients):
        c = nutrient_constraints[nutrient]
        upper, lower = float(c["upper"]), float(c["lower"])
        A_ub.extend([row, [-v for v in row]])
        b_ub.extend([upper, -lower])
    try:
        result = linprog([1.0] * len(products), A_ub=A_ub, b_ub=b_ub,
                         bounds=[(0, None)] * len(products), method="highs")
    except Exception as exc:
        return {'status': 'SOLVER_FAILURE', 'message': str(exc)}
    if not result.success:
        return {"status": {1: "LIMIT_REACHED", 2: "INFEASIBLE", 3: "UNBOUNDED", 4: "NUMERICAL_FAILURE"}.get(result.status, "SOLVER_FAILURE"), "message": result.message, "solver_status": int(result.status)}
    x = [float(v) for v in result.x]
    supplied = {n: sum(x[j] * A[i][j] for j in range(len(products))) for i, n in enumerate(nutrients)}
    return {
        "status": "OPTIMAL",
        "objective_kg_per_ha": float(result.fun),
        "certificate": {"inequality_marginals": result.ineqlin.marginals.tolist()},
        "products": [{"name": p["name"], "kg_per_ha": x[i]} for i, p in enumerate(products) if x[i] != 0],
        "supplied_kg_per_ha": supplied,
        "solver": "scipy.optimize.linprog(method=highs)",
    }


def solve_evidence_model(model: Dict[str, Any]) -> Dict[str, Any]:
    """Validate the normalized evidence exchange format, then solve it.

    Expected model keys are ``products`` and ``constraints``. Constraint
    evidence must include source, location, unit, period, basis, lower, and
    upper. This function intentionally does not invent defaults.
    """
    products = model.get("products", [])
    constraints = model.get("constraints", {})
    evidence_check = validate_evidence_constraints(constraints)
    if not evidence_check["valid"]:
        return {"status": "INSUFFICIENT_EVIDENCE", **evidence_check}
    result = solve_min_total_weight(products, constraints)
    result["validation"] = validate_solution(model, result)
    from primal_dual_validator import verify_model_result
    result["primal_dual_verification"] = verify_model_result(model, result)
    result["prescription_authorized"] = False
    result["evidence"] = {
        nutrient: {key: rule[key] for key in ("source", "location", "unit", "period", "basis")}
        for nutrient, rule in constraints.items()
    }
    return result
