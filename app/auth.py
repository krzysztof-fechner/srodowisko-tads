import logging
from functools import wraps
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user 
from werkzeug.security import check_password_hash, generate_password_hash
from .extensions import db, login_manager
from .forms import LogowanieForm
from .models import Uzytkownik

logger = logging.getLogger(__name__)
auth_bp = Blueprint("auth", __name__)

SKROT_ATRAPY = generate_password_hash("atrapa")


def adres_powrotu():
    cel = request.args.get("next", "")
    if cel.startswith("/") and not cel.startswith("//") and "\\" not in cel:
        return cel
    return url_for("panel.index")

def wymagana_rola(*role):
    def dekorator(funkcja):
        @wraps(funkcja)
        def owinieta(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if not current_user.ma_role(*role):
                abort(403)
            return funkcja(*args, **kwargs)
        return owinieta
    return dekorator


def moze_edytowac(raport):
    if not current_user.is_authenticated:
        return False
    if current_user.ma_role("kierownik"):
        return True
    return current_user.ma_role("analityk") and raport.autor_id == current_user.id

def zweryfikuj(uzytkownik, haslo):
    if uzytkownik is None:
        check_password_hash(SKROT_ATRAPY, haslo)
        return False
    return uzytkownik.sprawdz_haslo(haslo)


@login_manager.user_loader
def wczytaj_uzytkownika(id_uzytkownika):
    try:
        uid = int(id_uzytkownika)
    except (TypeError, ValueError):
        return None
    return db.session.get(Uzytkownik, uid)


@auth_bp.route("/logowanie", methods=["GET", "POST"])
def logowanie():
    formularz = LogowanieForm()
    if formularz.validate_on_submit():
        login_podany = formularz.login.data.strip()
        uzytkownik = db.session.scalar(
            db.select(Uzytkownik).where(Uzytkownik.login == login_podany)
        )
        if zweryfikuj(uzytkownik, formularz.haslo.data) and uzytkownik.is_active:
            login_user(uzytkownik, remember=formularz.zapamietaj.data)
            flash(f"Zalogowano jako {uzytkownik.login}", "success")
            return redirect(adres_powrotu(), 303)

        logger.warning("Nieudana próba logowania dla loginu: %s", login_podany)
        flash("Nieprawidłowy login albo hasło", "error")
        return render_template("auth/login.html", formularz=formularz), 401

    status = 422 if formularz.errors else 200
    return render_template("auth/login.html", formularz=formularz), status


@auth_bp.post("/wylogowanie")
@login_required
def wylogowanie():
    logout_user()
    flash("Wylogowano", "info")
    return redirect(url_for("panel.index"), 303)