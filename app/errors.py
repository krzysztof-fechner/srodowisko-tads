from flask import jsonify, render_template, request


def zarejestruj_obsluge_bledow(app):
    @app.errorhandler(403)
    def blad_403(blad):
        if request.path.startswith("/api"):
            return jsonify({"blad": "Brak uprawnień"}), 403
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def blad_404(blad):
        if request.path.startswith("/api"):
            return jsonify({"blad": "Nie znaleziono zasobu"}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def blad_500(blad):
        if request.path.startswith("/api"):
            return jsonify({"blad": "Wewnętrzny błąd serwera"}), 500
        return render_template("errors/500.html"), 500