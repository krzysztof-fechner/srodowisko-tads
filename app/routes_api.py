from decimal import Decimal
from flask import Blueprint, abort, jsonify, request
from flask_login import current_user
from .services import dostepne_regiony, policz_wskazniki, raporty_roku

api_bp = Blueprint("api", __name__)


@api_bp.before_request
def sprawdz_dostep_api():
    if not current_user.is_authenticated:
        return jsonify({"kod": 401, "blad": "Wymagane logowanie"}), 401
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not current_user.ma_role("analityk", "kierownik"):
            return jsonify({"kod": 403, "blad": "Brak uprawnień"}), 403
        
def _jako_liczby(slownik):
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in slownik.items()}


@api_bp.get("/kpi")
def api_kpi():
    region = request.args.get("region")
    if region and region not in dostepne_regiony():
        abort(404)
    return jsonify(_jako_liczby(policz_wskazniki(region)))


@api_bp.get("/raporty")
def api_raporty():
    rok = request.args.get("rok", type=int)
    if rok is None:
        abort(400)
    return jsonify({"rok": rok, "raporty": raporty_roku(rok)})