"""Imitación en memoria del backend Django de Overol, para las pruebas AppTest.

Reemplaza `requests.request` y responde con los mismos códigos y formatos que el backend
real de origin/main (leídos de su código: apps/authentication y apps/catalog):

  POST /auth/token/            200 {access, refresh} · 401 credenciales · 429 {detail, retry_after}
  POST /auth/token/refresh/    200 {access, refresh} (rota y anula el anterior) · 401 token_not_valid
  POST /auth/logout/           204 (anula el refresh enviado) · 401 sin acceso
  GET|PATCH /auth/me/          200 perfil · 400 por campo · 401 sin acceso
  POST /auth/register/         201 {id, email, role} · 400 por campo
  POST /auth/password/change/  204 · 400 {current_password|new_password: [...]}
  POST /auth/password/reset/   202 {detail}
  GET /catalog/categories/ · /specialties/ · /professionals/ (paginado) · /professionals/{id}/
  GET|PATCH /professionals/me/availability/   403 si no es profesional (incluye accepts_urgent)
  GET|POST /payments/subscription/(transbank/) suscripción mensual del usuario (cliente)
  GET /urgent/strikes/ · POST /urgent/strikes/{id}/appeal/          strikes del profesional
  GET|POST /admin/urgent/strikes/ · POST /admin/urgent/strikes/{id}/{revoke|reject-appeal}/
  GET|POST /requests/          lista por rol · 201 · 400 por campo o non_field_errors
  POST /requests/{id}/{accion}/  200 · 400 motivo · 403 sin permiso · 404 · 409 transición inválida

Cualquier otra ruta responde 404, como una ruta que el backend no tiene.
No reemplaza una prueba contra el backend real (ver PRUEBAS_MANUALES.md).
"""

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from itertools import count
from urllib.parse import parse_qs, urlsplit

DEMO_PASSWORD = "OverolDemo123!"
COMMON_PASSWORDS = {"password", "password123", "12345678", "123456789", "qwerty123", "overol123"}
NAME_RE = re.compile(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ\s']+")

# Parte del catálogo oficial del backend (66 oficios); los últimos no tienen especialidades
CATEGORIES = {
    1: ("Gasfitería", ["Fugas de agua", "Destapes", "Grifería y artefactos sanitarios", "Calefont y termo"]),
    2: ("Electricidad", ["Enchufes e interruptores", "Tableros eléctricos", "Iluminación", "Instalación de ventiladores"]),
    3: ("Carpintero", ["Muebles a medida", "Reparación de puertas", "Closets", "Instalación de pisos"]),
    4: ("Pintor", ["Pintura interior", "Pintura exterior", "Empastes y reparaciones", "Impermeabilización"]),
    5: ("Cerrajería", ["Apertura de puertas", "Cambio de chapas"]),
    6: ("Soldador", []),
    7: ("Jardinero", []),
    # Retirados de la plataforma (core.oficios.OFICIOS_EXCLUIDOS): el backend aún los devuelve
    8: ("Guardia", ["Vigilancia de eventos"]),
    9: ("Niñera", []),
}


KEYWORDS = {
    1: "gasfiter, gasfíter, gasfitería, calefont, cañerías",
    2: "eléctrico, electricista, electricidad, enchufes, tablero",
    3: "carpintero, carpintería",
    4: "pintor, pintura",
    5: "cerrajero, cerrajería, cerradura, llave",
    6: "soldador, soldadura",
    7: "jardinero, jardinería",
}


class Respuesta:
    def __init__(self, status, data=None):
        self.status_code = status
        self._data = data
        self.content = json.dumps(data, default=str).encode() if data is not None else b""

    def json(self):
        return self._data


class Archivo:
    """Respuesta binaria (FileResponse del backend) para la descarga de la cédula."""

    def __init__(self, data, kind, name):
        self.status_code = 200
        self.content = data
        self.headers = {"Content-Type": kind, "Content-Disposition": f'attachment; filename="{name}"'}

    def json(self):
        raise ValueError("respuesta binaria")


class BackendSimulado:
    def __init__(self):
        self.ids = count(1)
        self.tokens = count(1)
        self.users = {}
        self.access = {}       # token de acceso → id de usuario
        self.refresh = {}      # token de renovación vigente → id de usuario
        self.blacklist = set()
        self.calls = []        # (método, ruta, cuerpo)
        self.reset_emails = []
        self.reset_codes = {}       # correo → {code, attempts, expires}
        self.code_seq = count(123456)
        self.msg_ids = count(1)
        self.payments = {}
        self.payment_ids = count(1)
        self.plan_amount = 5000
        self.strikes = {}
        self.strike_ids = count(1)
        self.assistant_use = {}     # id de usuario → consultas en la hora
        self.assistant_down = False
        self.assistant_messages = []
        self._files = None
        self.ratings = []
        self.claims = {}
        self.notifications = []
        self.tickets = {}
        self.progress = set()
        self.contents = [
            {"id": 1, "title": "Cómo emitir boletas de honorarios", "description": "Guía del SII", "module": "TAX",
             "url": "https://www.sii.cl", "is_external": True, "order": 1, "is_visible": True},
            {"id": 2, "title": "Trabajo seguro en altura", "description": "Video", "module": "SAFETY",
             "url": "https://www.youtube.com/watch?v=demo", "is_external": True, "order": 1, "is_visible": True},
            {"id": 3, "title": "Cómo cotizar un trabajo", "description": "", "module": "MANAGEMENT",
             "url": "https://example.org/cotizar", "is_external": True, "order": 1, "is_visible": True},
        ]
        self.audit_log = []         # (acción, id del admin, id del objeto), como lo revisan las pruebas
        self.audit_entries = []     # lo mismo con el formato de GET /admin/audit-log/
        self.photo_ids = count(1)
        self.caido = False
        self.page_size_max = 50
        self.visits = {}
        self.visit_ids = count(1)
        self.before_action = None  # función que corre justo antes de una acción (carreras)
        self.specialties = {}
        sid = count(1)
        for cid, (_, names) in CATEGORIES.items():
            for name in names:
                self.specialties[next(sid)] = (name, cid)
        self._seed()

    # ---------------- Datos de demo (como seed_demo, ampliado) ----------------
    def _seed(self):
        self.add_user("cliente1@demo.overol.cl", "Clara", "Pérez", "CLIENT", "11111111-1",
                      phone="+56 9 1111 1111", address="Av. Los Pajaritos 1234", commune="Maipú")
        self.add_user("cliente2@demo.overol.cl", "Cristián", "Lagos", "CLIENT", "22222222-2")
        # La suscripción la paga el usuario: los clientes de demo la tienen vigente (como seed_demo)
        for email in ("cliente1@demo.overol.cl", "cliente2@demo.overol.cl"):
            self.by_email(email)["subscription_expires_at"] = datetime.now(timezone.utc) + timedelta(days=7)
        self.add_user("admin@demo.overol.cl", "Ana", "Admin", "ADMIN", "33333333-3",
                      phone="+56 9 3333 3333", address="Oficina 1", commune="Santiago")
        self.add_professional(
            "profesional1@demo.overol.cl", "Carlos", "Muñoz", "12345678-5",
            trades=[(1, 8, ["Fugas de agua", "Calefont y termo"])],
            coverage=["Santiago", "Ñuñoa", "Providencia"], fee=15000, rating=4.5,
            bio="Gasfiter con 8 años de experiencia en reparación de fugas, destapes e instalación "
                "de calefont. Trabajo ordenado y con presupuesto claro antes de comenzar.",
            opinions=[(5, 5, 4, "Muy prolijo y puntual con la llave del baño")],
        )
        self.add_professional(
            "profesional2@demo.overol.cl", "Daniel", "Soto", "13456789-9",
            trades=[(2, 6, ["Enchufes e interruptores", "Tableros eléctricos"])],
            coverage=["Maipú", "Pudahuel", "La Florida"], fee=18000, rating=4.0,
            bio="Técnico eléctrico con 6 años de experiencia en tableros, enchufes e iluminación. "
                "Priorizo la seguridad de la instalación y dejo todo probado.",
        )
        self.add_professional(
            "profesional3@demo.overol.cl", "Marcelo", "Rojas", "14567890-0",
            trades=[(3, 5, ["Muebles a medida"]), (4, 5, ["Pintura interior"])],
            coverage=["Pudahuel", "Maipú", "Santiago"], fee=12000, rating=0,
            bio="Maestro multipropósito con 5 años de experiencia en carpintería y pintura. "
                "Resuelvo los arreglos del hogar en una sola visita.",
        )
        self.add_professional(
            "pendiente@demo.overol.cl", "Pablo", "Pendiente", "15678901-6",
            trades=[(1, 2, [])], coverage=["Santiago"], status="PENDING",
        )

    def add_user(self, email, first, last, role, rut, password=DEMO_PASSWORD, phone="", address="", commune=""):
        uid = next(self.ids)
        self.users[uid] = {
            "id": uid, "email": email, "first_name": first, "last_name": last, "role": role,
            "rut": rut, "password": password, "phone": phone, "address": address, "commune": commune,
            "account_status": "ACTIVE", "failed": 0, "locked_until": 0, "professional": None,
            "subscription_expires_at": None,
        }
        return uid

    def add_professional(self, email, first, last, rut, trades, coverage, fee=0, rating=0, bio="",
                         opinions=(), status="APPROVED"):
        uid = self.add_user(email, first, last, "PROFESSIONAL", rut,
                            phone="+56 9 2222 2222", address="Calle Moneda 456", commune=coverage[0])
        self.users[uid]["professional"] = {
            "id": 100 + uid, "verification_status": status, "visit_fee": fee, "rating_avg": rating,
            "bio": bio, "headline": "", "contact_preference": "WhatsApp",
            "work_days": ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"],
            "work_start": "09:00:00", "work_end": "18:00:00", "is_available": True,
            "coverage_communes": list(coverage),
            "trades": [{"id": 1000 + uid * 10 + i, "category_id": cid, "years_experience": years, "specialties": specs}
                       for i, (cid, years, specs) in enumerate(trades)],
            "opinions": [{"quality": q, "punctuality": p, "treatment": t, "comment": c,
                          "created_at": "2026-11-01T10:00:00", "author_name": "Clara P."}
                         for q, p, t, c in opinions],
            # Apartado urgente: el primer profesional de demo lo atiende (como seed_demo)
            "accepts_urgent": email == "profesional1@demo.overol.cl", "urgent_suspended_until": None,
        }
        return uid

    def by_email(self, email):
        return next((u for u in self.users.values() if u["email"] == (email or "").strip().lower()), None)

    def professional(self, email):
        return self.by_email(email)["professional"]

    def issue_tokens(self, uid):
        access, refresh = f"acc-{next(self.tokens)}", f"ref-{next(self.tokens)}"
        self.access[access] = uid
        self.refresh[refresh] = uid
        return access, refresh

    def expire_access(self):
        """Todos los tokens de acceso vencen (obliga al front a renovar)."""
        self.access.clear()

    # ---------------- Despacho de peticiones ----------------
    def request(self, method, url, json=None, headers=None, timeout=None, **kwargs):
        import requests

        from core.constants import API_BASE_URL

        parts = urlsplit(url.replace(API_BASE_URL, "/"))
        self.calls.append((method, parts.path + (f"?{parts.query}" if parts.query else ""), json))
        if self.caido:
            raise requests.ConnectionError("backend simulado apagado")

        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        token = (headers or {}).get("Authorization", "").removeprefix("Bearer ").strip()
        user = self.users.get(self.access.get(token)) if token else None
        if user and user["account_status"] == "DEACTIVATED":
            user = None  # JWTAuthentication rechaza un usuario con is_active=False
        self._viewer = user  # quien mira el catálogo (None: visitante sin token)
        body = json or kwargs.get("data") or {}
        self._files = kwargs.get("files")  # multipart: {campo: (nombre, bytes, tipo)}
        path = parts.path

        routes = {
            ("POST", "/auth/token/"): self._token,
            ("POST", "/auth/token/refresh/"): self._refresh,
            ("POST", "/auth/register/"): self._register,
            ("POST", "/auth/password/reset/"): self._reset,
            ("POST", "/auth/password/reset/confirm/"): self._reset_confirm,
            ("GET", "/catalog/categories/"): self._categories,
            ("GET", "/catalog/specialties/"): self._specialties,
            ("GET", "/catalog/professionals/"): self._search,
        }
        protected = {
            ("POST", "/auth/logout/"): self._logout,
            ("GET", "/auth/me/"): self._me,
            ("PATCH", "/auth/me/"): self._patch_me,
            ("GET", "/auth/me/photo/"): self._get_profile_photo,
            ("PUT", "/auth/me/photo/"): self._put_profile_photo,
            ("POST", "/auth/me/photo/"): self._put_profile_photo,
            ("DELETE", "/auth/me/photo/"): self._delete_profile_photo,
            ("POST", "/auth/password/change/"): self._change_password,
            ("GET", "/requests/"): self._list_visits,
            ("POST", "/requests/"): self._create_visit,
            ("GET", "/auth/verification/documents/"): self._documents,
            ("POST", "/auth/verification/documents/"): self._upload_documents,
            ("GET", "/auth/verification/messages/"): self._messages,
            ("POST", "/auth/verification/messages/"): self._send_message,
            ("GET", "/payments/subscription/"): self._subscription,
            ("POST", "/payments/subscription/transbank/"): self._start_subscription,
            ("GET", "/urgent/strikes/"): self._my_strikes,
            ("POST", "/admin/urgent/strikes/"): self._admin_add_strike,
            ("POST", "/assistant/chat/"): self._assistant,
            ("POST", "/ratings/"): self._rate,
            ("GET", "/claims/"): self._list_claims,
            ("POST", "/claims/"): self._create_claim,
            ("GET", "/notifications/"): self._list_notifications,
            ("POST", "/tickets/"): self._create_ticket,
            ("GET", "/professional-center/content/"): self._content,
            ("POST", "/professional-center/progress/"): self._progress,
        }
        protected[("GET", "/professionals/me/work-photos/")] = self._list_photos
        protected[("POST", "/professionals/me/work-photos/")] = self._upload_photo
        protected[("GET", "/auth/admin/verifications/")] = lambda u, b: self._pending_list(u, query)
        protected[("GET", "/auth/admin/accounts/")] = lambda u, b: self._account_list(u, query)
        protected[("GET", "/admin/ratings/")] = lambda u, b: self._admin_ratings(u, query)
        protected[("GET", "/auth/admin/stats/")] = self._admin_stats
        protected[("GET", "/admin/urgent/strikes/")] = lambda u, b: self._admin_strikes(u, query)
        protected[("GET", "/admin/audit-log/")] = lambda u, b: self._admin_audit(u, query)
        protected[("GET", "/admin/professional-center/content/")] = self._admin_contents
        protected[("POST", "/admin/professional-center/content/")] = self._admin_create_content
        for prefix in ("/professionals/me/trades/", "/catalog/professionals/me/trades/"):
            protected[("GET", prefix)] = self._my_trades
            protected[("POST", prefix)] = self._add_trade
        for prefix in ("/professionals/me/availability/", "/catalog/professionals/me/availability/"):
            protected[("GET", prefix)] = lambda u, b: self._availability(u, b, "GET")
            protected[("PATCH", prefix)] = lambda u, b: self._availability(u, b, "PATCH")
        if (method, path) in routes:
            return routes[(method, path)](body, query)
        if (method, path) in protected:
            if not user:
                return Respuesta(401, {"detail": "Las credenciales de autenticación no se proveyeron.",
                                       "code": "not_authenticated"})
            return protected[(method, path)](user, body)
        match = re.fullmatch(r"/catalog/professionals/(\d+)/", path)
        if method == "GET" and match:
            return self._detail(int(match.group(1)))
        match = re.fullmatch(r"/auth/verification/(\d+)/(\w+)/", path)
        if method == "POST" and match and user:
            return self._decide_verification(user, int(match.group(1)), match.group(2), body)
        match = re.fullmatch(r"/auth/admin/accounts/(\d+)/status/", path)
        if method == "POST" and match and user:
            return self._account_status(user, int(match.group(1)), body)
        match = re.fullmatch(r"/professionals/me/work-photos/(\d+)/", path)
        if method == "DELETE" and match and user:
            return self._delete_photo(user, int(match.group(1)))
        if method in ("PUT", "PATCH") and match and user:
            return self._replace_photo(user, int(match.group(1)))
        match = re.fullmatch(r"/auth/admin/verifications/(\d+)/", path)
        if method == "GET" and match and user:
            return self._pending_detail(user, int(match.group(1)))
        match = re.fullmatch(r"/auth/admin/accounts/(\d+)/", path)
        if method == "GET" and match and user:
            return self._account_detail(user, int(match.group(1)))
        match = re.fullmatch(r"(?:/auth)?/admin/verifications/(\d+)/document/", path)
        if method == "GET" and match and user:
            return self._document(user, int(match.group(1)), query.get("side", "front"))
        match = re.fullmatch(r"(?:/catalog)?/professionals/me/trades/(\d+)/", path)
        if match and user and method in ("PATCH", "DELETE"):
            return self._change_trade(user, int(match.group(1)), method, body)
        if method == "GET" and path == "/tickets/" and user:
            return self._list_tickets(user, query)
        match = re.fullmatch(r"/notifications/(\d+)/read/", path)
        if method == "POST" and match and user:
            return self._read_notification(user, int(match.group(1)))
        match = re.fullmatch(r"/admin/ratings/(\d+)/(\w+)/", path)
        if method == "POST" and match and user:
            return self._admin_rating_action(user, int(match.group(1)), match.group(2), body)
        match = re.fullmatch(r"/tickets/(\d+)/messages/", path)
        if match and user and method in ("GET", "POST"):
            return self._ticket_messages(user, int(match.group(1)), method, body)
        match = re.fullmatch(r"/tickets/(\d+)/status/", path)
        if method == "PATCH" and match and user:
            return self._ticket_status(user, int(match.group(1)), body)
        match = re.fullmatch(r"/admin/professional-center/content/(\d+)/", path)
        if match and user and method in ("PATCH", "DELETE"):
            return self._admin_change_content(user, int(match.group(1)), method, body)
        match = re.fullmatch(r"/tickets/(\d+)/resolve/", path)
        if method == "POST" and match and user:
            return self._resolve_ticket(user, int(match.group(1)), body)
        match = re.fullmatch(r"/claims/(\d+)/(\w+)/", path)
        if method == "POST" and match and user:
            return self._claim_action(user, int(match.group(1)), match.group(2), body)
        match = re.fullmatch(r"/urgent/strikes/(\d+)/appeal/", path)
        if method == "POST" and match and user:
            return self._appeal_strike(user, int(match.group(1)), body)
        match = re.fullmatch(r"/admin/urgent/strikes/(\d+)/([\w-]+)/", path)
        if method == "POST" and match and user:
            return self._admin_strike_action(user, int(match.group(1)), match.group(2), body)
        match = re.fullmatch(r"/requests/(\d+)/(\w+)/", path)
        if method == "POST" and match:
            if not user:
                return Respuesta(401, {"detail": "Las credenciales de autenticación no se proveyeron.",
                                       "code": "not_authenticated"})
            return self._visit_action(user, int(match.group(1)), match.group(2), body)
        return Respuesta(404, {"detail": "No encontrado."})

    # ---------------- Autenticación ----------------
    def _token(self, body, _):
        user = self.by_email(body.get("email"))
        now = time.time()
        if user and user["locked_until"] > now:
            return Respuesta(429, {"detail": "La cuenta está temporalmente bloqueada.",
                                   "retry_after": max(1, int(user["locked_until"] - now))})
        if user and user["account_status"] != "ACTIVE":
            return Respuesta(401, {"detail": "Credenciales inválidas."})
        if not user or user["password"] != body.get("password"):
            if user:
                user["failed"] += 1
                if user["failed"] >= 3:
                    user["locked_until"] = now + 5 * 60
            return Respuesta(401, {"detail": "No se encontró una cuenta de usuario activa para las credenciales provistas"})
        user["failed"], user["locked_until"] = 0, 0
        access, refresh = self.issue_tokens(user["id"])
        return Respuesta(200, {"access": access, "refresh": refresh})

    def _refresh(self, body, _):
        old = body.get("refresh")
        uid = self.refresh.pop(old, None)
        # SimpleJWT 5.5 no revisa la cuenta al renovar (solo JWTAuthentication revisa is_active)
        if not uid or old in self.blacklist:
            return Respuesta(401, {"detail": "El token es inválido o ha expirado", "code": "token_not_valid"})
        self.blacklist.add(old)  # ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION
        access, refresh = self.issue_tokens(uid)
        return Respuesta(200, {"access": access, "refresh": refresh})

    def _logout(self, user, body):
        refresh = body.get("refresh")
        if refresh:
            if refresh not in self.refresh:
                return Respuesta(400, {"detail": "El token está en lista negra"})
            self.refresh.pop(refresh)
            self.blacklist.add(refresh)
        return Respuesta(204)

    def _me_data(self, user):
        data = {k: user[k] for k in ("id", "email", "first_name", "last_name", "phone", "rut",
                                     "address", "commune", "role")}
        data.update(username=user["email"], profile_photo=self._abs(user.get("profile_photo")),
                    client_rating_avg=None)
        pro = user["professional"]
        data["professional_profile_id"] = pro["id"] if pro else None
        data["verification_status"] = pro["verification_status"] if pro else None
        if pro:  # el backend omite estos campos en un cliente (no tiene perfil profesional)
            data.update(bio=pro["bio"], headline=pro["headline"], visit_fee=str(pro["visit_fee"]),
                        contact_preference=pro["contact_preference"], certifications=None)
        return data

    def _me(self, user, _):
        return Respuesta(200, self._me_data(user))

    @staticmethod
    def _abs(path):
        """Como request.build_absolute_uri: URL completa del archivo, o None."""
        return f"http://backend-simulado.invalid{path}" if path else None

    # ---------------- Foto personal (authentication/views.ProfilePhotoView) ----------------
    def _get_profile_photo(self, user, _):
        return Respuesta(200, {"profile_photo": self._abs(user.get("profile_photo"))})

    def _put_profile_photo(self, user, _):
        photo = (self._files or {}).get("photo")
        if not photo:
            return Respuesta(400, {"photo": ["No se envió ningún archivo."]})
        problem = self.file_error(photo[0], photo[1], ("jpg", "jpeg", "png"))
        if problem:
            return Respuesta(400, {"photo": ["La foto debe ser JPG o PNG y no superar 5 MB. " + problem]})
        user["profile_photo"] = f"/media/profiles/{photo[0]}"
        return Respuesta(200, {"profile_photo": self._abs(user["profile_photo"])})

    def _delete_profile_photo(self, user, _):
        user["profile_photo"] = None
        return Respuesta(204)

    def _patch_me(self, user, body):
        errors = {}
        if "bio" in body and len(body["bio"] or "") > 500:
            errors["bio"] = ["Asegúrese de que este campo no tenga más de 500 caracteres."]
        if "headline" in body and len(body["headline"] or "") > 160:
            errors["headline"] = ["Asegúrese de que este campo no tenga más de 160 caracteres."]
        if errors:
            return Respuesta(400, errors)
        for key in ("phone", "address", "commune"):
            if key in body:
                user[key] = body[key]
        if "visit_fee" in body:
            if not user["professional"]:
                return Respuesta(400, {"visit_fee": ["Este campo solo está disponible para profesionales."]})
            try:
                fee = int(body["visit_fee"])
            except (TypeError, ValueError):
                return Respuesta(400, {"visit_fee": ["Se requiere un número válido."]})
            if fee < 0:
                return Respuesta(400, {"visit_fee": ["La tarifa de visita no puede ser negativa."]})
            if fee > 1_000_000:
                return Respuesta(400, {"visit_fee": ["La tarifa de visita no puede superar $1.000.000 CLP."]})
        if user["professional"]:  # en un cliente, el backend descarta estos campos sin error
            for key in ("bio", "headline", "contact_preference", "visit_fee"):
                if key in body:
                    user["professional"][key] = body[key]
        return Respuesta(200, self._me_data(user))

    def _password_problems(self, password, user_data=()):
        problems = []
        if len(password or "") < 8:
            problems.append("La contraseña es demasiado corta. Debe contener al menos 8 caracteres.")
        if (password or "").lower() in COMMON_PASSWORDS:
            problems.append("Esta contraseña es demasiado común.")
        if (password or "").isdigit():
            problems.append("Esta contraseña es completamente numérica.")
        if any(v and v.split("@")[0].lower() in (password or "").lower() for v in user_data):
            problems.append("La contraseña es demasiado similar a la de correo electrónico.")
        return problems

    def _change_password(self, user, body):
        if body.get("current_password") != user["password"]:
            return Respuesta(400, {"current_password": ["La contraseña actual no es correcta."]})
        problems = self._password_problems(body.get("new_password"))
        if problems:
            return Respuesta(400, {"new_password": problems})
        user["password"] = body["new_password"]
        return Respuesta(204)


    def _register(self, body, _):
        errors = {}
        for field in ("email", "first_name", "last_name", "password", "privacy_policy_version", "role"):
            if not body.get(field):
                errors[field] = ["Este campo es requerido."]
        if body.get("email") and self.by_email(body["email"]):
            errors["email"] = ["Ya existe un/a usuario con este/a correo electrónico."]
        if body.get("rut") and any(u["rut"] == body["rut"] for u in self.users.values()):
            errors["rut"] = ["Ya existe un/a usuario con este/a RUT."]
        for field in ("first_name", "last_name"):
            if body.get(field) and not NAME_RE.fullmatch(body[field]):
                errors[field] = ["El nombre solo puede contener letras, espacios y apóstrofes."]
        if errors:
            return Respuesta(400, errors)
        if not body.get("privacy_policy_accepted"):
            return Respuesta(400, {"privacy_policy_accepted": "Debe aceptar la política de privacidad y los términos de uso."})
        if body["role"] not in ("CLIENT", "PROFESSIONAL"):
            return Respuesta(400, {"role": "El rol de registro no es válido."})
        pro = body.get("professional_profile") or {}
        if body["role"] == "PROFESSIONAL":
            if not pro:
                return Respuesta(400, {"professional_profile": "Los datos profesionales son obligatorios."})
            if not isinstance(pro.get("coverage_communes"), list) or not pro["coverage_communes"]:
                return Respuesta(400, {"professional_profile": {"coverage_communes": "Debe indicar al menos una comuna de cobertura."}})
            if not isinstance(pro.get("categories"), list) or not pro["categories"]:
                return Respuesta(400, {"professional_profile": {"categories": "Debe indicar al menos un oficio."}})
        if not body.get("rut"):
            return Respuesta(400, {"rut": "El RUT es obligatorio."})
        problems = self._password_problems(body["password"], (body.get("email"),))
        if problems:
            return Respuesta(400, {"password": problems})
        if body["role"] == "PROFESSIONAL" and not body.get("address"):
            return Respuesta(400, {"address": "La dirección es obligatoria para profesionales."})

        uid = self.add_user(body["email"].lower(), body["first_name"], body["last_name"], body["role"], body["rut"],
                            password=body["password"], phone=body.get("phone", ""),
                            address=body.get("address", ""), commune=body.get("commune", ""))
        if body["role"] == "PROFESSIONAL":
            trades = []
            for i, item in enumerate(pro["categories"]):
                cid = item.get("category") if isinstance(item, dict) else item
                if cid in CATEGORIES:  # el backend real descarta sin error un oficio desconocido
                    selected = item.get("specialties", []) if isinstance(item, dict) else pro.get("specialties", [])
                    # Specialty.objects.filter(pk__in=selected, category=category): las de otro oficio se ignoran
                    names = [self.specialties[s][0] for s in selected if s in self.specialties and self.specialties[s][1] == cid]
                    trades.append({"id": 1000 + uid * 10 + i, "category_id": cid,
                                   "years_experience": item.get("years_experience", 0) if isinstance(item, dict) else 0,
                                   "specialties": names})
            self.users[uid]["professional"] = {
                "id": 100 + uid, "verification_status": "PENDING", "visit_fee": pro.get("visit_fee", 0),
                "rating_avg": 0, "bio": "", "headline": "", "contact_preference": "", "work_days": [],
                "work_start": None, "work_end": None, "is_available": True,
                "coverage_communes": pro["coverage_communes"], "trades": trades, "opinions": [],
                "accepts_urgent": False, "urgent_suspended_until": None,
            }
        return Respuesta(201, {"id": uid, "email": body["email"].lower(), "role": body["role"]})

    # ---------------- Disponibilidad (apps/catalog/views.AvailabilityView) ----------------
    def _availability(self, user, body, method):
        pro = user["professional"]
        if user["role"] != "PROFESSIONAL" or not pro:
            return Respuesta(403, {"detail": "Solo los profesionales pueden gestionar su disponibilidad."})
        if method == "PATCH":
            if "accepts_urgent" in body:
                if body["accepts_urgent"] and self.urgent_suspended(pro):
                    return Respuesta(403, {"detail": "Tu servicio en el apartado urgente está suspendido por acumular strikes."})
                if body["accepts_urgent"] and pro["verification_status"] != "APPROVED":
                    return Respuesta(403, {"detail": "Debes estar verificado para atender urgencias."})
                pro["accepts_urgent"] = bool(body["accepts_urgent"])
            for field in ("work_days", "work_start", "work_end", "is_available", "coverage_communes"):
                if field in body:
                    value = body[field]
                    if field in ("work_start", "work_end") and value:
                        value = value[:5] + ":00"  # TimeField: el backend la devuelve como HH:MM:SS
                    pro[field] = value
        data = {k: pro[k] for k in ("work_days", "work_start", "work_end", "is_available", "coverage_communes")}
        suspended = self.urgent_suspended(pro)
        data.update(accepts_urgent=pro["accepts_urgent"], urgent_strikes=self.active_strikes(pro),
                    urgent_strike_limit=3, urgent_suspended_until=pro["urgent_suspended_until"].isoformat() if suspended else None)
        return Respuesta(200, data)

    # ---------------- Solicitudes (apps/visits) ----------------
    def _expire(self):
        """Vencimiento perezoso al listar o crear (expires_at). Una urgencia vencida da un strike."""
        now = datetime.now(timezone.utc)
        for visit in self.visits.values():
            if visit["status"] == "PENDING" and visit["expires_at"] <= now:
                visit["status"] = "EXPIRED"
                if visit.get("is_urgent"):
                    pro_user = self._pro_user(visit["professional"])
                    self.add_strike(pro_user["professional"],
                                    f"No aceptaste la solicitud urgente #{visit['id']} dentro del plazo de 3 horas.",
                                    visit=visit["id"])

    def age_visit(self, vid, days):
        """Hace que una solicitud parezca creada hace `days` días."""
        self.visits[vid]["created_at"] -= timedelta(days=days)
        self.visits[vid]["expires_at"] -= timedelta(days=days)

    def _pro_user(self, pid):
        return next((u for u in self.users.values() if u["professional"] and u["professional"]["id"] == pid), None)

    def _visit_data(self, visit, viewer):
        client = self.users[visit["client"]]
        pro_user = self._pro_user(visit["professional"])
        if visit["specialty"] is not None:
            name, cid = self.specialties[visit["specialty"]]
        else:  # solicitud solo por oficio (el oficio no tiene especialidades)
            name, cid = None, visit["category_id"]
        allowed = viewer["id"] in (client["id"], pro_user["id"]) and visit["status"] in (
            "ACCEPTED", "PROFESSIONAL_FINISHED", "COMPLETED")
        other = pro_user if viewer["id"] == client["id"] else client
        iso = lambda value: value.isoformat().replace("+00:00", "Z") if value else None  # noqa: E731
        return {
            "id": visit["id"], "client": client["id"], "client_name": f"{client['first_name']} {client['last_name']}",
            "professional": visit["professional"], "professional_name": f"{pro_user['first_name']} {pro_user['last_name']}",
            "specialty": visit["specialty"], "specialty_name": name, "category_name": CATEGORIES[cid][0],
            "problem_description": visit["problem_description"], "tentative_schedule": "",
            "visit_date": visit["visit_date"], "visit_time": visit["visit_time"], "commune": visit["commune"],
            "home_zone": None, "visit_address": visit["visit_address"], "status": visit["status"],
            "is_urgent": bool(visit.get("is_urgent")),
            "rejection_reason": visit["rejection_reason"], "cancelled_by": visit["cancelled_by"],
            "cancel_reason": visit["cancel_reason"],
            "client_confirmed_at": iso(visit["client_confirmed_at"]),
            "professional_confirmed_at": iso(visit["professional_confirmed_at"]),
            "completed_at": iso(visit["completed_at"]), "expires_at": iso(visit["expires_at"]),
            "phone": other["phone"] if allowed else None,
            "address": other["address"] if allowed else None,
            "contact_commune": other["commune"] if allowed else None,
            "counterpart_photo": self._abs(other.get("profile_photo")),
            "created_at": iso(visit["created_at"]),
        }

    def _list_visits(self, user, _):
        self._expire()
        if user["role"] == "PROFESSIONAL":
            mine = [v for v in self.visits.values() if user["professional"] and v["professional"] == user["professional"]["id"]]
        else:
            mine = [v for v in self.visits.values() if v["client"] == user["id"]]
        mine.sort(key=lambda v: v["created_at"], reverse=True)
        return Respuesta(200, [self._visit_data(v, user) for v in mine])

    def _create_visit(self, user, body):
        # Campos (ModelSerializer): obligatorios y claves primarias válidas
        errors = {}
        for field in ("professional", "problem_description", "visit_address"):
            if field not in body or body[field] is None:
                errors[field] = ["Este campo es requerido."]
            elif isinstance(body[field], str) and not body[field].strip():
                errors[field] = ["Este campo no puede estar en blanco."]
        pro_user = self._pro_user(body.get("professional"))
        if "professional" not in errors and not pro_user:
            errors["professional"] = [f'Clave primaria "{body["professional"]}" inválida - objeto no existe.']
        if body.get("specialty") is None and body.get("trade") is None:
            errors["trade"] = ["Debes indicar el oficio o una especialidad."]
        elif body.get("specialty") is not None and body.get("specialty") not in self.specialties:
            errors["specialty"] = [f'Clave primaria "{body["specialty"]}" inválida - objeto no existe.']
        if errors:
            return Respuesta(400, errors)

        # VisitRequestSerializer.validate, en el mismo orden
        self._expire()
        pro = pro_user["professional"]
        trade = next((t for t in pro["trades"] if t["id"] == body.get("trade")), None)
        if body.get("specialty") is not None:
            name, cid = self.specialties[body["specialty"]]
        elif trade:
            name, cid = None, trade["category_id"]
        else:
            return Respuesta(400, {"trade": ["El oficio no está activo para el profesional seleccionado."]})

        def fail(message, field=None):
            return Respuesta(400, {field: [message]} if field else {"non_field_errors": [message]})

        urgent = bool(body.get("is_urgent"))
        if user["role"] != "CLIENT":
            return fail("Solo un cliente puede solicitar una visita.")
        if not self.active_subscription(user):
            return fail("Necesitas una suscripción mensual vigente para solicitar visitas.")
        if pro["verification_status"] != "APPROVED":
            return fail("El profesional no está verificado.")
        if urgent and not (pro["accepts_urgent"] and not self.urgent_suspended(pro)):
            return fail("El profesional no está disponible en el apartado urgente.")
        if name is not None and not any(t["category_id"] == cid and name in t["specialties"] for t in pro["trades"]):
            return fail("La especialidad no pertenece al profesional seleccionado.")
        visit_date = date.fromisoformat(body["visit_date"]) if body.get("visit_date") else None
        if visit_date and visit_date < date.today():
            return fail("La fecha no puede estar en el pasado.", "visit_date")
        if urgent:
            body = {**body, "visit_date": (visit_date or date.today()).isoformat(),
                    "visit_time": body.get("visit_time") or "Urgente"}
        elif not visit_date:
            return fail("La fecha de visita es obligatoria.", "visit_date")
        if not urgent:
            problem = self._schedule_problem(pro, body, visit_date, fail)
            if problem:
                return problem
        if any(v["client"] == user["id"] and v["professional"] == pro["id"] and v["status"] == "PENDING"
               for v in self.visits.values()):
            return fail("Ya tienes una solicitud pendiente para este profesional.")
        if not pro["is_available"]:
            return fail("El profesional no está disponible.")
        if body.get("commune") and pro["coverage_communes"] and body["commune"] not in pro["coverage_communes"]:
            return fail("La comuna está fuera de la cobertura del profesional.", "commune")

        vid = next(self.visit_ids)
        now = datetime.now(timezone.utc)
        self.visits[vid] = {
            "id": vid, "client": user["id"], "professional": pro["id"], "specialty": body.get("specialty"), "category_id": cid,
            "problem_description": body["problem_description"], "visit_date": body["visit_date"],
            "visit_time": body["visit_time"], "commune": body.get("commune", ""),
            "visit_address": body["visit_address"], "status": "PENDING", "rejection_reason": "",
            "cancelled_by": "", "cancel_reason": "", "client_confirmed_at": None,
            "professional_confirmed_at": None, "completed_at": None, "is_urgent": urgent,
            "created_at": now, "expires_at": now + (timedelta(hours=3) if urgent else timedelta(hours=72)),
        }
        # Como visits/views.notify_new_visit: el profesional recibe el aviso
        pro_user = self._pro_user(pro["id"])
        service = name or CATEGORIES[cid][0]
        self.notifications_add(
            pro_user["id"], "Nueva solicitud de visita",
            f"{user['first_name']} {user['last_name']} te pidió una visita por {service}.", vid,
        )
        return Respuesta(201, self._visit_data(self.visits[vid], user))

    def _schedule_problem(self, pro, body, visit_date, fail):
        if not body.get("visit_time"):
            return fail("La hora de visita es obligatoria.", "visit_time")
        days = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
        if days[visit_date.weekday()] not in {str(d).strip().lower() for d in pro["work_days"] or []}:
            return fail("La solicitud está fuera de los días de atención del profesional.", "visit_date")
        if not pro["work_start"] or not pro["work_end"]:
            return fail("El profesional no tiene un horario de atención configurado.", "visit_time")
        parts = re.split(r"\s*(?:-|–|—|a)\s*", body["visit_time"], maxsplit=1)
        if not all(re.fullmatch(r"\d{2}:\d{2}", x.strip()) for x in (parts[0], parts[-1])):
            return fail("La hora debe usar HH:MM o HH:MM - HH:MM.", "visit_time")
        start, end = parts[0].strip(), parts[-1].strip()
        if end <= start or start < pro["work_start"][:5] or end > pro["work_end"][:5]:
            return fail("La solicitud está fuera del horario de atención del profesional.", "visit_time")
        return None

    def add_visit(self, client_email, pro_email, status="PENDING", **fields):
        """Crea una solicitud directamente (sin validar), para preparar una prueba."""
        client = self.by_email(client_email)
        pro = self.professional(pro_email)
        trade = pro["trades"][0]
        sid = next(s for s, (n, c) in self.specialties.items() if c == trade["category_id"] and n in trade["specialties"])
        vid = next(self.visit_ids)
        now = datetime.now(timezone.utc)
        self.visits[vid] = {
            "id": vid, "client": client["id"], "professional": pro["id"], "specialty": sid,
            "problem_description": "Solicitud de prueba", "visit_date": (date.today() + timedelta(days=3)).isoformat(),
            "visit_time": "09:00 - 11:00", "commune": pro["coverage_communes"][0], "visit_address": client["address"],
            "status": status, "rejection_reason": "", "cancelled_by": "", "cancel_reason": "",
            "client_confirmed_at": None, "professional_confirmed_at": None, "completed_at": None,
            "is_urgent": False, "created_at": now, "expires_at": now + timedelta(hours=72),
        }
        self.visits[vid].update(fields)
        return vid

    def _visit_action(self, user, vid, action, body):
        """apps/visits/views.VisitActionView: 409 si la transición no vale, 403 sin permiso."""
        self._expire()
        visit = self.visits.get(vid)
        if not visit:
            return Respuesta(404, {"detail": "No encontrado."})
        if self.before_action:
            self.before_action(visit)
        pro_user = self._pro_user(visit["professional"])
        now = datetime.now(timezone.utc)

        def conflict(message):
            return Respuesta(409, {"detail": message})

        def only(owner_id):
            return user["id"] == owner_id

        if action not in ("accept", "reject", "cancel", "cancel_professional", "finish", "confirm"):
            return Respuesta(400, {"detail": "Acción no soportada."})
        professional_actions = ("accept", "reject", "cancel_professional", "finish")
        if not only(pro_user["id"] if action in professional_actions else visit["client"]):
            return Respuesta(403, {"detail": "No tienes permisos para esta solicitud."})

        client_id, pro_id = visit["client"], pro_user["id"]
        if action == "accept":
            if visit["status"] != "PENDING":
                return conflict("Solo se pueden aceptar solicitudes pendientes.")
            visit["status"] = "ACCEPTED"
            self.notifications_add(client_id, "Solicitud aceptada", "El profesional aceptó tu solicitud.", vid)
        elif action == "reject":
            reason = body.get("reason")
            if not reason or not str(reason).strip():
                return Respuesta(400, {"reason": ["Este campo es requerido." if reason is None else "Este campo no puede estar en blanco."]})
            if len(reason) > 500:
                return Respuesta(400, {"reason": ["Asegúrese de que este campo no tenga más de 500 caracteres."]})
            if visit["status"] != "PENDING":
                return conflict("Solo se pueden rechazar solicitudes pendientes.")
            visit["status"], visit["rejection_reason"] = "REJECTED", reason
            self.notifications_add(client_id, "Solicitud rechazada", reason, vid)
        elif action == "cancel":
            if visit["status"] not in ("PENDING", "ACCEPTED"):
                return conflict("Solo se pueden cancelar solicitudes pendientes o aceptadas.")
            visit.update(status="CANCELLED", cancelled_by="CLIENT", cancel_reason=(body.get("reason") or "").strip()[:500])
            self.notifications_add(pro_id, "Solicitud cancelada", "El cliente canceló la solicitud.", vid)
        elif action == "cancel_professional":
            reason = (body.get("reason") or "").strip()
            if visit["status"] != "ACCEPTED":
                return conflict("Solo se pueden cancelar solicitudes aceptadas.")
            if not reason or len(reason) > 500:
                return conflict("El motivo debe tener entre 1 y 500 caracteres.")
            visit.update(status="CANCELLED", cancelled_by="PROFESSIONAL", cancel_reason=reason)
            self.notifications_add(client_id, "Solicitud cancelada por el profesional", reason, vid)
        elif action == "finish":
            if visit["status"] != "ACCEPTED":
                return conflict("Solo se pueden finalizar servicios aceptados.")
            visit.update(status="PROFESSIONAL_FINISHED", professional_confirmed_at=now)
            self.notifications_add(client_id, "Confirma la finalización", "El profesional informó que terminó el servicio.", vid)
            if visit["client_confirmed_at"]:
                visit.update(status="COMPLETED", completed_at=now)
        elif action == "confirm":
            if visit["status"] not in ("ACCEPTED", "PROFESSIONAL_FINISHED"):
                return conflict("El cliente solo puede confirmar un servicio activo.")
            visit["client_confirmed_at"] = now
            self.notifications_add(pro_id, "Servicio confirmado", "El cliente confirmó la finalización.", vid)
            if visit["professional_confirmed_at"]:
                visit.update(status="COMPLETED", completed_at=now)
        return Respuesta(200, self._visit_data(visit, user))

    # ---------------- Recuperación con código (authentication/views.py) ----------------
    def _reset(self, body, _):
        self.reset_emails.append(body.get("email"))
        user = self.by_email(body.get("email"))
        if user and user["account_status"] != "DEACTIVATED":
            self.reset_codes[user["email"]] = {"code": f"{next(self.code_seq):06d}", "attempts": 0,
                                                "expires": time.time() + 600}
        return Respuesta(202, {"detail": "Si el correo está registrado, recibirás un código para recuperar tu contraseña."})

    def _reset_confirm(self, body, _):
        errors = {}
        if not body.get("email"):
            errors["email"] = ["Este campo es requerido."]
        if not re.fullmatch(r"\d{6}", str(body.get("code", ""))):
            errors["code"] = ["Este valor no coincide con el patrón requerido."]
        if len(body.get("new_password") or "") < 8:
            errors["new_password"] = ["Asegúrese de que este campo tenga al menos 8 caracteres."]
        if errors:
            return Respuesta(400, errors)
        user = self.by_email(body["email"])
        entry = self.reset_codes.get(user["email"]) if user else None
        invalid = Respuesta(400, {"detail": "El código no es válido o ha expirado."})
        if not entry or entry["expires"] <= time.time() or entry["attempts"] >= 5:
            return invalid
        if entry["code"] != body["code"]:
            entry["attempts"] += 1
            return invalid
        problems = self._password_problems(body["new_password"], (user["email"],))
        if problems:
            return Respuesta(400, {"new_password": problems})
        user["password"] = body["new_password"]
        del self.reset_codes[user["email"]]
        for token, uid in list(self.refresh.items()):  # anula las sesiones abiertas
            if uid == user["id"]:
                self.refresh.pop(token)
                self.blacklist.add(token)
        return Respuesta(200, {"detail": "La contraseña se restableció correctamente."})

    # ---------------- Cédula y mensajes de verificación ----------------
    def _pro_or_403(self, user, message):
        if user["role"] != "PROFESSIONAL" or not user["professional"]:
            return None, Respuesta(403, {"detail": message})
        return user["professional"], None

    def _documents_data(self, pro):
        return {"professional_profile_id": pro["id"], "verification_status": pro["verification_status"],
                "documents": {"front_uploaded": bool(pro.get("id_front")), "back_uploaded": bool(pro.get("id_back"))}}

    def _documents(self, user, _):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden cargar documentos de verificación.")
        return error or Respuesta(200, self._documents_data(pro))

    def _upload_documents(self, user, _):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden cargar documentos de verificación.")
        if error:
            return error
        files = self._files or {}
        if not files:
            return Respuesta(400, {"non_field_errors": ["Envía al menos uno de los archivos id_card_front o id_card_back."]})
        for field, (name, data, _type) in files.items():
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext == "pdf":
                if len(data) > 10 * 1024 * 1024:
                    return Respuesta(400, {field: ["El PDF no puede superar 10 MB."]})
                if b"%PDF-" not in data[:1024] or b"%%EOF" not in data[-2048:]:
                    return Respuesta(400, {field: ["El archivo no es un PDF válido."]})
                continue
            if len(data) > 5 * 1024 * 1024:
                return Respuesta(400, {field: ["La imagen no puede superar 5 MB."]})
            png, jpg = data.startswith(b"\x89PNG"), data.startswith(b"\xff\xd8\xff")
            if not (png and ext == "png") and not (jpg and ext in ("jpg", "jpeg")):
                return Respuesta(400, {field: ["El archivo debe ser una imagen JPEG o PNG válida."]})
        for field in files:
            pro["id_front" if field == "id_card_front" else "id_back"] = files[field][0]
        pro["verification_status"] = "PENDING"
        return Respuesta(200, self._documents_data(pro))

    def _messages(self, user, _):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden gestionar su verificación.")
        return error or Respuesta(200, sorted(pro.setdefault("messages", []), key=lambda m: m["id"], reverse=True))

    def _send_message(self, user, body):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden gestionar su verificación.")
        if error:
            return error
        if not (body.get("message") or "").strip():
            return Respuesta(400, {"message": ["Este campo no puede estar en blanco."]})
        item = {"id": next(self.msg_ids), "professional": pro["id"], "message": body["message"], "admin_response": "",
                "resolved_at": None, "created_at": datetime.now(timezone.utc).isoformat()}
        pro.setdefault("messages", []).append(item)
        return Respuesta(201, item)

    # ---------------- Suscripción y pagos (apps/payments) ----------------
    def active_subscription(self, owner):
        """Suscripción vigente del usuario (cliente)."""
        return bool(owner.get("subscription_expires_at") and owner["subscription_expires_at"] > datetime.now(timezone.utc))

    def _payment_data(self, payment):
        return {k: payment[k] for k in ("id", "subscriber_id", "amount", "buy_order",
                                         "status", "created_at", "updated_at")}

    def _start_payment(self, payer, amount):
        pid = next(self.payment_ids)
        token = f"tbk-{pid:04d}"
        now = datetime.now(timezone.utc).isoformat()
        self.payments[pid] = {"id": pid, "subscriber_id": payer,
                              "amount": str(amount), "buy_order": f"ov-{pid:023d}", "status": "PENDING",
                              "created_at": now, "updated_at": now, "token": token, "payer": payer}
        return Respuesta(201, {**self._payment_data(self.payments[pid]),
                               "url": "https://webpay3gint.transbank.cl/webpayserver/initTransaction",
                               "token": token, "environment": "sandbox"})

    def _subscription(self, user, _):
        if user["role"] != "CLIENT":
            return Respuesta(403, {"detail": "Solo los usuarios clientes tienen suscripción."})
        expires = user.get("subscription_expires_at")
        status = "ACTIVE" if self.active_subscription(user) else "EXPIRED" if expires else "INACTIVE"
        latest = next((p for p in sorted(self.payments.values(), key=lambda p: p["id"], reverse=True)
                       if p["subscriber_id"] == user["id"]), None)
        return Respuesta(200, {
            "user_id": user["id"], "status": status, "amount": str(self.plan_amount),
            "plan": {"code": "client-monthly", "name": "Suscripción mensual de usuario", "duration_months": 1},
            "expires_at": expires.isoformat() if expires else None,
            "latest_payment": self._payment_data(latest) if latest else None,
        })

    def _start_subscription(self, user, _):
        if user["role"] != "CLIENT":
            return Respuesta(403, {"detail": "Solo un usuario cliente puede contratar esta suscripción."})
        if user["account_status"] != "ACTIVE":
            return Respuesta(403, {"detail": "La cuenta debe estar activa para contratar una suscripción."})
        if any(p["subscriber_id"] == user["id"] and p["status"] == "PENDING" for p in self.payments.values()):
            return Respuesta(409, {"detail": "Ya existe un pago de suscripción pendiente."})
        return self._start_payment(user["id"], self.plan_amount)

    def webpay_return(self, token, outcome="authorized"):
        """Simula que Transbank vuelve al backend: confirma y devuelve los parámetros con que
        el backend redirige al front (PAYMENT_RESULT_URL)."""
        payment = next(p for p in self.payments.values() if p["token"] == token)
        if outcome == "cancelled":
            payment["status"] = "REJECTED"
        elif payment["status"] == "PENDING":
            payment["status"] = "AUTHORIZED" if outcome == "authorized" else "REJECTED"
            if payment["status"] == "AUTHORIZED":
                owner = self.users[payment["subscriber_id"]]
                start = max(owner.get("subscription_expires_at") or datetime.now(timezone.utc), datetime.now(timezone.utc))
                owner["subscription_expires_at"] = start + timedelta(days=30)
        return {"status": payment["status"].lower() if outcome != "cancelled" else "cancelled",
                "kind": "subscription"}

    # ---------------- Apartado urgente: strikes (apps/visits) ----------------
    def urgent_suspended(self, pro):
        until = pro.get("urgent_suspended_until")
        return bool(until and until > datetime.now(timezone.utc))

    def active_strikes(self, pro):
        return sum(1 for s in self.strikes.values() if s["professional"] == pro["id"] and s["status"] == "ACTIVE")

    def _strike_data(self, strike):
        pro_user = self._pro_user(strike["professional"])
        return {**{k: strike[k] for k in ("id", "professional", "visit", "reason", "status", "appeal_status",
                                           "appeal_ticket_id", "revoke_reason")},
                "professional_name": f"{pro_user['first_name']} {pro_user['last_name']}",
                "suspension_until": strike["suspension_until"].isoformat() if strike["suspension_until"] else None,
                "created_at": strike["created_at"].isoformat()}

    def _strike_summary(self, pro):
        suspended = self.urgent_suspended(pro)
        return {"accepts_urgent": pro["accepts_urgent"], "active_strikes": self.active_strikes(pro), "strike_limit": 3,
                "suspended_until": pro["urgent_suspended_until"].isoformat() if suspended else None}

    def add_strike(self, pro, reason, visit=None):
        sid = next(self.strike_ids)
        self.strikes[sid] = {"id": sid, "professional": pro["id"], "visit": visit, "reason": reason, "status": "ACTIVE",
                             "appeal_status": "", "appeal_ticket_id": None, "revoke_reason": "",
                             "suspension_until": None, "created_at": datetime.now(timezone.utc)}
        pro_user = self._pro_user(pro["id"])
        self.notifications_add(pro_user["id"], "Recibiste un strike en urgencias", reason, visit)
        active = [s for s in self.strikes.values() if s["professional"] == pro["id"] and s["status"] == "ACTIVE"]
        if len(active) >= 3:
            until = datetime.now(timezone.utc) + timedelta(days=30)
            pro.update(urgent_suspended_until=until, accepts_urgent=False)
            for strike in active:
                strike.update(status="SERVED", suspension_until=until)
        return self.strikes[sid]

    def _my_strikes(self, user, _):
        if user["role"] != "PROFESSIONAL" or not user["professional"]:
            return Respuesta(403, {"detail": "Solo los profesionales tienen strikes."})
        self._expire()
        pro = user["professional"]
        mine = sorted((s for s in self.strikes.values() if s["professional"] == pro["id"]), key=lambda s: -s["id"])
        return Respuesta(200, {**self._strike_summary(pro), "strikes": [self._strike_data(s) for s in mine]})

    def _appeal_strike(self, user, sid, body):
        strike = self.strikes.get(sid)
        if not strike:
            return Respuesta(404, {"detail": "No encontrado."})
        if not user["professional"] or strike["professional"] != user["professional"]["id"]:
            return Respuesta(403, {"detail": "No puedes apelar este strike."})
        if strike["status"] == "REVOKED":
            return Respuesta(409, {"detail": "El strike ya fue anulado."})
        if strike["appeal_status"]:
            return Respuesta(409, {"detail": "Este strike ya fue apelado."})
        message = (body.get("message") or "").strip()
        if not message:
            return Respuesta(400, {"message": ["Este campo no puede estar en blanco."]})
        tid = len(self.tickets) + 1
        self.tickets[tid] = {"id": tid, "visit": strike["visit"], "subject": f"Apelación de strike #{sid}",
                             "description": message, "response": "", "status": "OPEN", "user": user["id"],
                             "category": "APPEAL", "messages": [],
                             "created_at": datetime.now(timezone.utc).isoformat(),
                             "updated_at": datetime.now(timezone.utc).isoformat()}
        self._add_ticket_message(self.tickets[tid], user, message)
        strike.update(appeal_status="PENDING", appeal_ticket_id=tid)
        return Respuesta(201, self._strike_data(strike))

    def _admin_strikes(self, user, query):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        self._expire()
        items = sorted(self.strikes.values(), key=lambda s: -s["id"])
        if query.get("professional"):
            items = [s for s in items if s["professional"] == int(query["professional"])]
        if query.get("appeal_status"):
            items = [s for s in items if s["appeal_status"] == query["appeal_status"].upper()]
        data = [self._strike_data(s) for s in items]
        if query.get("professional"):
            pro_user = self._pro_user(int(query["professional"]))
            if not pro_user:
                return Respuesta(404, {"detail": "No encontrado."})
            return Respuesta(200, {**self._strike_summary(pro_user["professional"]), "strikes": data})
        return Respuesta(200, data)

    def _admin_add_strike(self, user, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        pro_user = self._pro_user(body.get("professional"))
        reason = (body.get("reason") or "").strip()
        if not pro_user or not reason:
            return Respuesta(400, {"detail": "El profesional y el motivo son obligatorios."})
        strike = self.add_strike(pro_user["professional"], reason)
        self._audit("add_urgent_strike", user["id"], "ProfessionalProfile", pro_user["professional"]["id"])
        return Respuesta(201, {**self._strike_data(strike), "summary": self._strike_summary(pro_user["professional"])})

    def _admin_strike_action(self, user, sid, action, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        strike = self.strikes.get(sid)
        if not strike:
            return Respuesta(404, {"detail": "No encontrado."})
        reason = (body.get("reason") or "").strip()
        if not reason:
            return Respuesta(400, {"reason": ["Este campo no puede estar en blanco."]})
        pro = self._pro_user(strike["professional"])["professional"]
        if action == "revoke":
            if strike["status"] == "REVOKED":
                return Respuesta(409, {"detail": "El strike ya fue anulado."})
            until = strike["suspension_until"]
            if strike["status"] == "SERVED" and until and pro["urgent_suspended_until"] == until and self.urgent_suspended(pro):
                pro["urgent_suspended_until"] = None
                for other in self.strikes.values():
                    if other["professional"] == pro["id"] and other["status"] == "SERVED" and other["suspension_until"] == until:
                        other.update(status="ACTIVE", suspension_until=None)
            strike.update(status="REVOKED", revoke_reason=reason, suspension_until=None)
            if strike["appeal_status"] == "PENDING":
                strike["appeal_status"] = "ACCEPTED"
        elif action == "reject-appeal":
            if strike["appeal_status"] != "PENDING":
                return Respuesta(409, {"detail": "El strike no tiene una apelación pendiente."})
            strike["appeal_status"] = "REJECTED"
        else:
            return Respuesta(400, {"detail": "Acción no soportada."})
        if strike["appeal_ticket_id"] in self.tickets:
            self.tickets[strike["appeal_ticket_id"]].update(status="RESOLVED", response=reason)
        self._audit(f"{action}_urgent_strike", user["id"], "UrgentStrike", sid)
        return Respuesta(200, {**self._strike_data(strike), "summary": self._strike_summary(pro)})

    # ---------------- Asistente (apps/assistant) ----------------
    def _assistant(self, user, body):
        message = (body.get("message") or "").strip()
        if not message:
            return Respuesta(400, {"message": ["Este campo no puede estar en blanco."]})
        if len(message) > 1500:
            return Respuesta(400, {"message": ["Asegúrese de que este campo no tenga más de 1500 caracteres."]})
        used = self.assistant_use.setdefault(user["id"], 0)
        if used >= 5:  # throttle de DRF: 5 por hora
            return Respuesta(429, {"detail": "Solicitud fue regulada (throttled). Se espera que esté disponible en 3540 segundos."})
        self.assistant_use[user["id"]] = used + 1
        if self.assistant_down:
            return Respuesta(503, {"detail": "El asistente no está disponible en este momento. Inténtalo más tarde."})
        self.assistant_messages.append(message)
        if "ascensor" in message.lower():  # sin oficio en el catálogo: ofrece un ticket (como el backend real)
            return Respuesta(200, {
                "reply": "No puedo ayudarte con eso: no encontré un oficio del catálogo para ese problema y "
                         "prefiero no inventar uno. Si crees que falta un oficio en Overol, **envía un ticket a "
                         "soporte** para que lo agreguemos.",
                "ticket": {"category": "NEW_TRADE", "subject": "Agregar un oficio al catálogo",
                           "description": message[:500]},
            })
        return Respuesta(200, {"reply": f"Para «{message[:40]}» te recomiendo contactar a un profesional de Overol."})

    # ---------------- Valoraciones y reclamos (apps/visits) ----------------
    def _rate(self, user, body):
        errors = {}
        for field in ("visit", "quality", "punctuality", "treatment"):
            if body.get(field) in (None, ""):
                errors[field] = ["Este campo es requerido."]
        if not str(body.get("comment") or "").strip():
            errors["comment"] = ["El comentario es obligatorio."]
        for field in ("quality", "punctuality", "treatment"):
            if field not in errors and not 1 <= int(body[field]) <= 5:
                errors[field] = ["Asegúrese de que este valor es menor o igual a 5." if int(body[field]) > 5
                                 else "Asegúrese de que este valor es mayor o igual a 1."]
        visit = self.visits.get(body.get("visit"))
        if "visit" not in errors and not visit:
            errors["visit"] = [f'Clave primaria "{body.get("visit")}" inválida - objeto no existe.']
        elif visit and visit["status"] != "COMPLETED":
            errors["visit"] = ["El servicio debe estar completado."]
        if errors:
            return Respuesta(400, errors)
        pro_user = self._pro_user(visit["professional"])
        if user["id"] not in (visit["client"], pro_user["id"]):
            return Respuesta(400, {"visit": ["No puedes calificar este servicio."]})
        if any(r["visit"] == visit["id"] and r["author"] == user["id"] for r in self.ratings):
            return Respuesta(400, {"visit": ["Este servicio ya fue calificado por este usuario."]})
        target = pro_user["id"] if user["id"] == visit["client"] else visit["client"]
        rating = {"id": len(self.ratings) + 1, "visit": visit["id"], "author": user["id"], "target": target,
                  "quality": int(body["quality"]), "punctuality": int(body["punctuality"]),
                  "treatment": int(body["treatment"]), "comment": body.get("comment", ""),
                  "created_at": datetime.now(timezone.utc).isoformat()}
        self.ratings.append(rating)
        if target == pro_user["id"]:
            mine = [r for r in self.ratings if r["target"] == target]
            pro_user["professional"]["rating_avg"] = sum(
                (r["quality"] + r["punctuality"] + r["treatment"]) / 3 for r in mine) / len(mine)
            if rating["comment"]:
                pro_user["professional"]["opinions"].insert(0, {
                    "quality": rating["quality"], "punctuality": rating["punctuality"], "treatment": rating["treatment"],
                    "comment": rating["comment"], "created_at": rating["created_at"],
                    "author_name": f"{user['first_name']} {user['last_name'][:1]}."})
        return Respuesta(201, {k: rating[k] for k in ("id", "visit", "quality", "punctuality", "treatment", "comment", "created_at")})

    # ---------------- Moderación de comentarios (apps/visits AdminRating*View) ----------------
    OFFENSIVE = ("inutil", "ladron", "weon", "idiota", "rata", "grit", "prepotente", "estafador")

    @staticmethod
    def _plain(text):
        import unicodedata
        text = unicodedata.normalize("NFKD", (text or "").casefold())
        return "".join(c for c in text if not unicodedata.combining(c))

    def _admin_rating_data(self, rating):
        author, target = self.users[rating["author"]], self.users[rating["target"]]
        flagged = [t for t in self.OFFENSIVE if re.search(rf"\b{t}", self._plain(rating["comment"]))]
        return {**{k: rating[k] for k in ("id", "visit", "quality", "punctuality", "treatment", "comment",
                                         "created_at", "author", "target")},
                "is_visible": rating.get("is_visible", True), "is_reported": rating.get("is_reported", False),
                "report_reason": rating.get("report_reason", ""),
                "author_name": f"{author['first_name']} {author['last_name'][:1]}.",
                "author_full_name": f"{author['first_name']} {author['last_name']}", "author_email": author["email"],
                "author_role": author["role"], "author_account_status": author["account_status"],
                "target_full_name": f"{target['first_name']} {target['last_name']}", "target_email": target["email"],
                "target_role": target["role"], "flagged_terms": flagged, "low_treatment": rating["treatment"] <= 2}

    def _admin_ratings(self, user, query):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        rows = [self._admin_rating_data(r) for r in sorted(self.ratings, key=lambda r: r["id"], reverse=True)]
        if query.get("review") == "true":
            rows = [r for r in rows if r["is_reported"] or r["low_treatment"] or r["flagged_terms"]]
        if query.get("author_role"):
            rows = [r for r in rows if r["author_role"] == query["author_role"]]
        if query.get("visible") in ("true", "false"):
            rows = [r for r in rows if r["is_visible"] == (query["visible"] == "true")]
        if query.get("q"):
            rows = [r for r in rows if query["q"].lower() in r["comment"].lower()]
        return self.paginate(rows, query, "/admin/ratings/")

    def _admin_stats(self, user, _):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        from collections import Counter
        people = [u for u in self.users.values() if u["role"] != "ADMIN"]
        pros = Counter(u["professional"]["verification_status"] for u in people if u["professional"])
        states = Counter(v["status"] for v in self.visits.values())
        today = datetime.now(timezone.utc).date()
        monday = today - timedelta(days=today.weekday())
        return Respuesta(200, {
            "users": {"total": len(people), "clients": sum(u["role"] == "CLIENT" for u in people),
                      "professionals": sum(u["role"] == "PROFESSIONAL" for u in people), "new_last_30_days": len(people),
                      "by_account_status": dict(Counter(u["account_status"] for u in people))},
            "professionals": {"verified": pros.get("APPROVED", 0), "pending": pros.get("PENDING", 0),
                              "rejected": pros.get("REJECTED", 0)},
            "subscriptions": {"active": sum(1 for u in people if u["role"] == "CLIENT"
                                            and u.get("subscription_expires_at")
                                            and u["subscription_expires_at"] > datetime.now(timezone.utc))},
            "requests": {"total": len(self.visits), "urgent": sum(bool(v.get("is_urgent")) for v in self.visits.values()),
                         "last_30_days": len(self.visits), "by_status": dict(states)},
            "weeks": [{"week_start": (monday - timedelta(weeks=11 - i)).isoformat(), "new_users": 0 if i < 11 else len(people),
                       "requests": 0 if i < 11 else len(self.visits), "urgent_requests": 0} for i in range(12)],
            "top_trades": [{"name": "Gasfitería", "total": len(self.visits)}] if self.visits else [],
        })

    def _admin_rating_action(self, user, rid, action, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        if action not in ("hide", "show"):
            return Respuesta(400, {"detail": "Acción no soportada."})
        rating = next((r for r in self.ratings if r["id"] == rid), None)
        if not rating:
            return Respuesta(404, {"detail": "No encontrado."})
        rating["is_visible"] = action == "show"
        self._audit(f"rating_{action}", user["id"], "Rating", rid)
        return Respuesta(200, self._admin_rating_data(rating))

    def _claim_data(self, claim):
        return {k: claim[k] for k in ("id", "visit", "description", "professional_response", "admin_resolution",
                                       "status", "created_at", "resolved_at")}

    def _list_claims(self, user, _):
        if user["role"] == "ADMIN":
            mine = list(self.claims.values())
        else:
            pid = user["professional"]["id"] if user["professional"] else None
            mine = [c for c in self.claims.values()
                    if c["client"] == user["id"] or self.visits[c["visit"]]["professional"] == pid]
        return Respuesta(200, [self._claim_data(c) for c in mine])

    def _create_claim(self, user, body):
        visit = self.visits.get(body.get("visit"))
        if not (body.get("description") or "").strip():
            return Respuesta(400, {"description": ["Este campo no puede estar en blanco."]})
        if not visit:
            return Respuesta(400, {"visit": [f'Clave primaria "{body.get("visit")}" inválida - objeto no existe.']})
        if any(c["visit"] == visit["id"] for c in self.claims.values()):
            return Respuesta(400, {"visit": ["Ya existe after sales claim con este visit."]})
        if visit["status"] != "COMPLETED":
            return Respuesta(400, {"visit": ["Solo se puede reclamar un servicio completado."]})
        if visit["client"] != user["id"]:
            return Respuesta(400, {"visit": ["Solo el cliente del servicio puede reclamarlo."]})
        cid = len(self.claims) + 1
        self.claims[cid] = {"id": cid, "visit": visit["id"], "client": user["id"], "description": body["description"],
                            "professional_response": "", "admin_resolution": "", "status": "OPEN",
                            "created_at": datetime.now(timezone.utc).isoformat(), "resolved_at": None}
        return Respuesta(201, self._claim_data(self.claims[cid]))

    def _claim_action(self, user, cid, action, body):
        claim = self.claims.get(cid)
        if not claim:
            return Respuesta(404, {"detail": "No encontrado."})
        pro_user = self._pro_user(self.visits[claim["visit"]]["professional"])
        if action == "respond":
            if user["id"] != pro_user["id"] or claim["status"] != "OPEN":
                return Respuesta(403, {"detail": "No puedes responder este reclamo."})
            if not (body.get("response") or "").strip():
                return Respuesta(400, {"detail": "La respuesta es obligatoria."})
            claim.update(professional_response=body["response"].strip(), status="PROFESSIONAL_RESPONDED")
            self.notifications_add(claim["client"], "Respuesta de posventa", body["response"].strip())
        elif action == "escalate":
            if user["id"] not in (claim["client"], pro_user["id"]):
                return Respuesta(403, {"detail": "No puedes escalar este reclamo."})
            claim["status"] = "ESCALATED"
        elif action == "resolve":
            if user["role"] != "ADMIN":
                return Respuesta(403, {"detail": "Solo un administrador puede resolver reclamos."})
            if not (body.get("resolution") or "").strip():
                return Respuesta(400, {"detail": "La resolución es obligatoria."})
            claim.update(admin_resolution=body["resolution"].strip(), status="RESOLVED",
                         resolved_at=datetime.now(timezone.utc).isoformat())
            self._audit("resolve_claim", user["id"], "AfterSalesClaim", cid)
        else:
            return Respuesta(400, {"detail": "Acción no soportada."})
        return Respuesta(200, self._claim_data(claim))

    def notifications_add(self, user_id, title, message, visit=None):
        self.notifications.append({"id": len(self.notifications) + 1, "recipient": user_id, "title": title,
                                   "message": message, "related_visit": visit, "is_read": False,
                                   "created_at": datetime.now(timezone.utc).isoformat()})

    # ---------------- Notificaciones y tickets (apps/visits) ----------------
    def _list_notifications(self, user, _):
        mine = [n for n in self.notifications if n["recipient"] == user["id"]]
        return Respuesta(200, [{k: n[k] for k in ("id", "title", "message", "related_visit", "is_read", "created_at")}
                               for n in sorted(mine, key=lambda n: n["id"], reverse=True)])

    def _read_notification(self, user, nid):
        item = next((n for n in self.notifications if n["id"] == nid and n["recipient"] == user["id"]), None)
        if not item:
            return Respuesta(404, {"detail": "No encontrado."})
        item["is_read"] = True
        return Respuesta(200, {k: item[k] for k in ("id", "title", "message", "related_visit", "is_read", "created_at")})

    TICKET_CATEGORIES = {"GENERAL": "Consulta general", "REQUEST": "Problema con una solicitud",
                         "NEW_TRADE": "Agregar un oficio", "ACCOUNT": "Cuenta o suscripción",
                         "APPEAL": "Apelación de strike"}

    def _ticket_data(self, ticket):
        data = {k: ticket[k] for k in ("id", "visit", "subject", "description", "response", "status", "created_at", "updated_at")}
        owner = self.users[ticket["user"]]
        category = ticket.get("category", "GENERAL")
        data.update(category=category, category_label=self.TICKET_CATEGORIES[category],
                    user_name=f"{owner['first_name']} {owner['last_name']}".strip(),
                    user_email=owner["email"], user_role=owner["role"])
        return data

    def _add_ticket_message(self, ticket, sender, body):
        ticket.setdefault("messages", []).append({
            "id": sum(len(t.get("messages", [])) for t in self.tickets.values()) + 1,
            "sender": sender["id"], "sender_role": sender["role"], "body": body,
            "created_at": datetime.now(timezone.utc).isoformat()})

    def _list_tickets(self, user, query):
        mine = list(self.tickets.values()) if user["role"] == "ADMIN" else [
            t for t in self.tickets.values() if t["user"] == user["id"]]
        if query.get("status"):
            mine = [t for t in mine if t["status"] == query["status"]]
        if query.get("category"):
            mine = [t for t in mine if t.get("category", "GENERAL") == query["category"]]
        return Respuesta(200, [self._ticket_data(t) for t in sorted(mine, key=lambda t: t["id"], reverse=True)])

    def _create_ticket(self, user, body):
        errors = {}
        category = body.get("category") or ("REQUEST" if body.get("visit") not in (None, "") else "GENERAL")
        if category not in self.TICKET_CATEGORIES:
            errors["category"] = [f'«{category}» no es una elección válida.']
        elif category == "APPEAL":
            errors["category"] = ["Las apelaciones se envían desde «Urgencias»."]
        elif category == "REQUEST" and body.get("visit") in (None, ""):
            errors["visit"] = ["Indica la solicitud del problema."]
        if not (body.get("subject") or "").strip():
            errors["subject"] = ["Este campo no puede estar en blanco."]
        elif len(body["subject"]) > 160:
            errors["subject"] = ["Asegúrese de que este campo no tenga más de 160 caracteres."]
        if not (body.get("description") or "").strip():
            errors["description"] = ["Este campo no puede estar en blanco."]
        elif len(body["description"]) > 500:
            errors["description"] = ["Asegúrese de que este campo no tenga más de 500 caracteres."]
        visit = None
        if body.get("visit") not in (None, ""):
            visit = self.visits.get(body.get("visit"))
            if not visit and "visit" not in errors:
                errors["visit"] = [f'Clave primaria "{body.get("visit")}" inválida - objeto no existe.']
        if errors:
            return Respuesta(400, errors)
        if visit and user["id"] not in (visit["client"], self._pro_user(visit["professional"])["id"]):
            return Respuesta(400, {"visit": ["La solicitud no pertenece al usuario."]})
        tid = len(self.tickets) + 1
        now = datetime.now(timezone.utc).isoformat()
        self.tickets[tid] = {"id": tid, "visit": visit["id"] if visit else None, "user": user["id"],
                             "category": category, "subject": body["subject"].strip(),
                             "description": body["description"].strip(), "response": "", "status": "OPEN",
                             "messages": [], "created_at": now, "updated_at": now}
        self._add_ticket_message(self.tickets[tid], user, self.tickets[tid]["description"])
        for admin in (u for u in self.users.values() if u["role"] == "ADMIN"):
            self.notifications_add(admin["id"], "Nuevo ticket de soporte", self.tickets[tid]["subject"])
        return Respuesta(201, self._ticket_data(self.tickets[tid]))

    def _ticket_messages(self, user, tid, method, body):
        ticket = self.tickets.get(tid)
        if not ticket:
            return Respuesta(404, {"detail": "No encontrado."})
        if user["role"] != "ADMIN" and ticket["user"] != user["id"]:
            return Respuesta(403, {"detail": "No puedes acceder a este ticket."})
        if method == "GET":
            return Respuesta(200, list(ticket.get("messages", [])))
        text = (body.get("body") or "").strip()
        if not text:
            return Respuesta(400, {"body": ["Este campo no puede estar en blanco."]})
        self._add_ticket_message(ticket, user, text)
        if user["role"] == "ADMIN":
            self.notifications_add(ticket["user"], "Nuevo mensaje de soporte", text)
        else:
            ticket["status"] = "OPEN"
        ticket["updated_at"] = datetime.now(timezone.utc).isoformat()
        return Respuesta(201, ticket["messages"][-1])

    def _resolve_ticket(self, user, tid, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede resolver tickets."})
        ticket = self.tickets.get(tid)
        if not ticket:
            return Respuesta(404, {"detail": "No encontrado."})
        if not (body.get("response") or "").strip():
            return Respuesta(400, {"detail": "La respuesta es obligatoria."})
        ticket.update(response=body["response"].strip(), status="RESOLVED",
                      updated_at=datetime.now(timezone.utc).isoformat())
        self._add_ticket_message(ticket, user, ticket["response"])
        self._audit("resolve_ticket", user["id"], "SupportTicket", tid)
        self.notifications_add(ticket["user"], "Ticket resuelto", ticket["response"])
        return Respuesta(200, self._ticket_data(ticket))

    def _ticket_status(self, user, tid, body):
        """PATCH /tickets/{id}/status/ (TicketStatusView): solo admin, OPEN o IN_REVIEW."""
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "No tienes permiso para realizar esta acción."})
        ticket = self.tickets.get(tid)
        if not ticket:
            return Respuesta(404, {"detail": "No encontrado."})
        if body.get("status") not in ("OPEN", "IN_REVIEW"):
            return Respuesta(400, {"detail": "El estado debe ser OPEN o IN_REVIEW."})
        ticket.update(status=body["status"], updated_at=datetime.now(timezone.utc).isoformat())
        self._audit("ticket_status_change", user["id"], "SupportTicket", tid, body["status"])
        return Respuesta(200, self._ticket_data(ticket))

    # ---------------- Bitácora y contenidos del admin (AdminAuditLogView, AdminContent*View) ----------------
    def _audit(self, action, admin_id, target_type, target_id, reason=""):
        self.audit_log.append((action, admin_id, target_id))
        admin = self.users.get(admin_id, {})
        self.audit_entries.append({
            "id": len(self.audit_entries) + 1, "administrator": admin_id,
            "administrator_name": f"{admin.get('first_name', '')} {admin.get('last_name', '')}".strip()
            or admin.get("email", ""),
            "administrator_email": admin.get("email", ""), "action": action, "reason": reason or action,
            "target_type": target_type, "target_id": target_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

    def _admin_audit(self, user, query):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "No tienes permiso para realizar esta acción."})
        rows = list(reversed(self.audit_entries))  # del más nuevo al más antiguo
        if query.get("user"):
            if not str(query["user"]).isdigit():
                return Respuesta(400, {"user": "Debe ser un id numérico."})
            rows = [r for r in rows if r["target_type"] == "User" and r["target_id"] == int(query["user"])]
        if query.get("action"):
            rows = [r for r in rows if r["action"] == query["action"]]
        for key, keep in (("from", lambda day, ref: day >= ref), ("to", lambda day, ref: day <= ref)):
            if query.get(key):
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", query[key]):
                    return Respuesta(400, {key: "Usa una fecha con formato AAAA-MM-DD."})
                rows = [r for r in rows if keep(r["created_at"][:10], query[key])]
        return self.paginate(rows, query, "/admin/audit-log/")

    CONTENT_FIELDS = ("title", "description", "module", "url", "is_external", "is_visible", "order")

    def _content_errors(self, data, partial):
        errors = {}
        if not partial or "title" in data:
            if not (data.get("title") or "").strip():
                errors["title"] = ["Este campo no puede estar en blanco."]
            elif len(data["title"]) > 160:
                errors["title"] = ["Asegúrese de que este campo no tenga más de 160 caracteres."]
        if (not partial or "module" in data) and data.get("module") not in ("TAX", "SAFETY", "MANAGEMENT"):
            errors["module"] = [f"«{data.get('module')}» no es una elección válida."]
        if (not partial or "url" in data) and not re.match(r"https?://\S+\.\S+", data.get("url") or ""):
            errors["url"] = ["Introduzca una URL válida."]
        return errors

    def _admin_contents(self, user, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "No tienes permiso para realizar esta acción."})
        return Respuesta(200, sorted(self.contents, key=lambda c: (c["module"], c["order"], c["id"])))

    def _admin_create_content(self, user, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "No tienes permiso para realizar esta acción."})
        errors = self._content_errors(body, partial=False)
        if errors:
            return Respuesta(400, errors)
        content = {"id": max((c["id"] for c in self.contents), default=0) + 1, "description": "",
                   "is_external": False, "is_visible": True, "order": 0}
        content.update({k: body[k] for k in self.CONTENT_FIELDS if k in body})
        self.contents.append(content)
        self._audit("create_professional_content", user["id"], "ProfessionalContent", content["id"], content["title"])
        return Respuesta(201, content)

    def _admin_change_content(self, user, cid, method, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "No tienes permiso para realizar esta acción."})
        content = next((c for c in self.contents if c["id"] == cid), None)
        if not content:
            return Respuesta(404, {"detail": "No encontrado."})
        if method == "DELETE":
            content["is_visible"] = False
            self._audit("hide_professional_content", user["id"], "ProfessionalContent", cid, content["title"])
            return Respuesta(204)
        errors = self._content_errors(body, partial=True)
        if errors:
            return Respuesta(400, errors)
        content.update({k: body[k] for k in self.CONTENT_FIELDS if k in body})
        self._audit("update_professional_content", user["id"], "ProfessionalContent", cid, content["title"])
        return Respuesta(200, content)

    # ---------------- Oficios del profesional (catalog/views.Trade*View) ----------------
    def _trade_data(self, trade):
        return {"id": trade["id"], "category_id": trade["category_id"], "years_experience": trade["years_experience"],
                "description": trade.get("description", ""), "certification": trade.get("certification"),
                "certification_verified": False, "is_active": trade.get("is_active", True)}

    @staticmethod
    def file_error(name, data, allowed):
        """Como validators.uploaded_file_error: extensión, vacío, 5 MB y contenido real (firma)."""
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in allowed:
            return "Formato no permitido. Usa PDF, JPG o PNG."
        if not data:
            return "El archivo no puede estar vacío."
        if len(data) > 5 * 1024 * 1024:
            return "El archivo no puede superar 5 MB."
        if ext == "pdf":
            return None if b"%PDF-" in data[:1024] and b"%%EOF" in data[-2048:] else "El archivo no es un PDF válido."
        png, jpg = data.startswith(b"\x89PNG"), data.startswith(b"\xff\xd8\xff")
        if not (png or jpg):
            return "El archivo debe ser un PDF, JPG o PNG válido."
        if (png and ext != "png") or (jpg and ext not in ("jpg", "jpeg")):
            return "El formato del contenido no coincide con la extensión del archivo."
        return None

    def _my_trades(self, user, _):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden gestionar oficios."})
        return Respuesta(200, [self._trade_data(t) for t in user["professional"]["trades"]])

    def _names_for(self, ids, cid):
        return [self.specialties[s][0] for s in ids or [] if s in self.specialties and self.specialties[s][1] == cid]

    def _add_trade(self, user, body):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden gestionar oficios."})
        cid = body.get("category_id")
        if cid not in CATEGORIES:
            return Respuesta(400, {"category_id": [f'Clave primaria "{cid}" inválida - objeto no existe.']})
        pro = user["professional"]
        if any(t["category_id"] == cid for t in pro["trades"]):
            return Respuesta(400, {"non_field_errors": ["Los campos professional, category deben formar un conjunto único."]})
        trade = {"id": 5000 + len(pro["trades"]) + user["id"] * 10, "category_id": cid,
                 "years_experience": body.get("years_experience", 0), "description": body.get("description", ""),
                 "specialties": self._names_for(body.get("specialties"), cid), "is_active": True}
        pro["trades"].append(trade)
        return Respuesta(201, self._trade_data(trade))

    def _change_trade(self, user, tid, method, body):
        trade = next((t for t in (user["professional"] or {}).get("trades", []) if t["id"] == tid), None)
        if not trade:  # el backend real responde 500 aquí (PEDIDO 5.11)
            return Respuesta(404, {"detail": "No encontrado."})
        if method == "DELETE":
            trade["is_active"] = False
            return Respuesta(204)
        cert = (self._files or {}).get("certification")
        if cert:
            error = self.file_error(cert[0], cert[1], ("pdf", "jpg", "jpeg", "png"))
            if error:
                return Respuesta(400, {"certification": [error]})
        if "specialties" in body:
            ids = body["specialties"] if isinstance(body["specialties"], list) else [body["specialties"]]
            ids = [int(i) for i in ids]
            if any(self.specialties.get(i, ("", None))[1] != trade["category_id"] for i in ids):
                return Respuesta(400, {"specialties": ["Todas las especialidades deben pertenecer al oficio seleccionado."]})
            trade["specialties"] = self._names_for(ids, trade["category_id"])  # REEMPLAZA ([] las quita)
        for field in ("years_experience", "description"):
            if field in body:
                trade[field] = body[field]
        if cert:
            trade["certification"] = f"/media/certifications/{cert[0]}"
        return Respuesta(200, self._trade_data(trade))

    # ---------------- Fotos de trabajos (catalog/views.ProfessionalWorkPhoto*View) ----------------
    def _photo_data(self, photo):
        return {"id": photo["id"], "image": photo["image"], "created_at": photo["created_at"]}

    def _list_photos(self, user, _):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden gestionar sus fotos de trabajos.")
        return error or Respuesta(200, [self._photo_data(f) for f in pro.setdefault("work_photos", [])])

    def _upload_photo(self, user, _):
        pro, error = self._pro_or_403(user, "Solo los profesionales pueden gestionar sus fotos de trabajos.")
        if error:
            return error
        image = (self._files or {}).get("image")
        if not image:
            return Respuesta(400, {"image": ["No se envió ningún archivo."]})
        problem = self.file_error(image[0], image[1], ("jpg", "jpeg", "png"))
        if problem:
            return Respuesta(400, {"image": ["La foto debe ser JPG o PNG y no superar 5 MB. " + problem]})
        photos = pro.setdefault("work_photos", [])
        if len(photos) >= 3:
            return Respuesta(400, {"detail": "Solo puedes subir hasta 3 fotos de trabajos realizados."})
        photo = {"id": next(self.photo_ids), "image": f"/media/professional-work/{image[0]}",
                 "created_at": datetime.now(timezone.utc).isoformat()}
        photos.append(photo)
        return Respuesta(201, self._photo_data(photo))

    def _replace_photo(self, user, photo_id):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden gestionar sus fotos de trabajos."})
        photo = next((f for f in user["professional"].setdefault("work_photos", []) if f["id"] == photo_id), None)
        if not photo:
            return Respuesta(404, {"detail": "No encontrado."})
        image = (self._files or {}).get("image")
        if not image:
            return Respuesta(400, {"image": ["No se envió ningún archivo."]})
        problem = self.file_error(image[0], image[1], ("jpg", "jpeg", "png"))
        if problem:
            return Respuesta(400, {"image": ["La foto debe ser JPG o PNG y no superar 5 MB. " + problem]})
        photo["image"] = f"/media/professional-work/{image[0]}"
        return Respuesta(200, self._photo_data(photo))

    def _delete_photo(self, user, photo_id):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden gestionar sus fotos de trabajos."})
        photos = user["professional"].setdefault("work_photos", [])
        photo = next((f for f in photos if f["id"] == photo_id), None)
        if not photo:
            return Respuesta(404, {"detail": "No encontrado."})
        photos.remove(photo)
        return Respuesta(204)

    # ---------------- Centro de desarrollo profesional ----------------
    def _content(self, user, _):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden acceder."})
        return Respuesta(200, [c for c in self.contents if c["is_visible"]])

    def _progress(self, user, body):
        if user["role"] != "PROFESSIONAL":
            return Respuesta(403, {"detail": "Solo los profesionales pueden registrar progreso."})
        key = (user["professional"]["id"], body.get("content"))
        if key in self.progress:
            return Respuesta(400, {"non_field_errors": ["Los campos professional, content deben formar un conjunto único."]})
        self.progress.add(key)
        return Respuesta(201, {"id": len(self.progress), "content": body.get("content"),
                               "completed_at": datetime.now(timezone.utc).isoformat()})

    # ---------------- Administración (authentication/views.py) ----------------
    def _profile_by_pk(self, pk):
        return next((u for u in self.users.values() if u["professional"] and u["professional"]["id"] == pk), None)

    def _decide_verification(self, user, pk, decision, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede resolver verificaciones."})
        owner = self._profile_by_pk(pk)
        if not owner:
            return Respuesta(404, {"detail": "No encontrado."})  # el backend real responde 500 (get sin 404)
        pro = owner["professional"]
        reason = (body.get("reason") or "").strip()
        if decision not in ("approve", "reject") or (decision == "reject" and not reason):
            return Respuesta(400, {"detail": "Una decisión inválida o un motivo faltante."})
        if decision == "approve" and not (pro.get("id_front") and pro.get("id_back")):
            return Respuesta(400, {"detail": "El profesional debe cargar ambos lados de su cédula antes de ser aprobado."})
        pro["verification_status"] = "APPROVED" if decision == "approve" else "REJECTED"
        self.notifications_add(owner["id"], "Resultado de verificación", reason or "Tu identidad fue aprobada.")
        self._audit(f"verification_{decision}", user["id"], "ProfessionalProfile", pk)
        messages = pro.get("messages") or []
        if messages:
            messages[-1].update(admin_response=reason or "Verificación aprobada.",
                                resolved_at=datetime.now(timezone.utc).isoformat())
        return Respuesta(200, {"status": pro["verification_status"]})

    @staticmethod
    def paginate(items, query, path):
        """PageNumberPagination del admin: page_size por defecto 20, máximo 100."""
        size = max(1, min(int(query.get("page_size", 20)), 100))
        page = max(1, int(query.get("page", 1)))
        start = (page - 1) * size
        if items and start >= len(items):
            return Respuesta(404, {"detail": "Página inválida."})
        base = f"http://backend-simulado.invalid/api{path}?page_size={size}&page="
        return Respuesta(200, {
            "count": len(items),
            "next": base + str(page + 1) if start + size < len(items) else None,
            "previous": base + str(page - 1) if page > 1 else None,
            "results": items[start:start + size],
        })

    def _pending_data(self, owner):
        pro = owner["professional"]
        return {
            "id": pro["id"], "email": owner["email"], "first_name": owner["first_name"],
            "last_name": owner["last_name"], "phone": owner["phone"], "address": owner["address"],
            "commune": owner["commune"], "rut": owner["rut"], "bio": pro["bio"], "headline": pro["headline"],
            "coverage_communes": pro["coverage_communes"], "verification_status": pro["verification_status"],
            "has_id_card_front": bool(pro.get("id_front")), "has_id_card_back": bool(pro.get("id_back")),
            "trades": [{
                "id": t["id"], "category_id": t["category_id"], "category": CATEGORIES[t["category_id"]][0],
                "years_experience": t["years_experience"], "description": t.get("description", ""),
                "certification": t.get("certification"), "specialties": list(t["specialties"]),
            } for t in pro["trades"] if t.get("is_active", True)],
        }

    def _pending(self):
        return sorted((u for u in self.users.values()
                       if u["professional"] and u["professional"]["verification_status"] == "PENDING"),
                      key=lambda u: u["professional"]["id"])

    def _pending_list(self, user, query):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        return self.paginate([self._pending_data(u) for u in self._pending()], query, "/auth/admin/verifications/")

    def _pending_detail(self, user, pk):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        owner = next((u for u in self._pending() if u["professional"]["id"] == pk), None)
        return Respuesta(200, self._pending_data(owner)) if owner else Respuesta(404, {"detail": "No encontrado."})

    def _account_data(self, target):
        return {"id": target["id"], "email": target["email"], "username": target["email"].split("@")[0],
                "first_name": target["first_name"], "last_name": target["last_name"], "phone": target["phone"],
                "rut": target["rut"], "role": target["role"], "account_status": target["account_status"],
                "date_joined": "2026-11-01T10:00:00Z", "last_login": None,
                "professional_profile_id": (target["professional"] or {}).get("id")}

    def _account_list(self, user, query):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        return self.paginate([self._account_data(u) for u in sorted(self.users.values(), key=lambda u: u["id"])],
                             query, "/auth/admin/accounts/")

    def _account_detail(self, user, pk):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})
        target = self.users.get(pk)
        return Respuesta(200, self._account_data(target)) if target else Respuesta(404, {"detail": "No encontrado."})

    def _account_status(self, user, pk, body):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede cambiar estados de cuenta."})
        target = self.users.get(pk)
        if not target:
            return Respuesta(404, {"detail": "No encontrado."})  # el backend real responde 500
        status, reason = body.get("status"), (body.get("reason") or "").strip()
        if status not in ("ACTIVE", "SUSPENDED", "BLOCKED", "DEACTIVATED") or not reason:
            return Respuesta(400, {"detail": "El estado y el motivo son obligatorios."})
        target["account_status"] = status
        self._audit("account_status_change", user["id"], "User", pk)
        self.notifications_add(pk, "Estado de cuenta actualizado", reason)
        return Respuesta(200, {"id": pk, "account_status": status})

    def _document(self, user, pk, side):
        if user["role"] != "ADMIN":
            return Respuesta(403, {"detail": "Solo un administrador puede acceder a documentos de verificación."})
        owner = self._profile_by_pk(pk)
        name = (owner or {}).get("professional", {}).get("id_back" if side == "back" else "id_front") if owner else None
        if side not in ("front", "back"):
            return Respuesta(400, {"detail": "side debe ser front o back."})
        if not name:
            return Respuesta(404, {"detail": "El documento solicitado no existe."})
        kind = "application/pdf" if name.endswith(".pdf") else "image/png"
        if kind == "application/pdf":
            data = b"%PDF-1.4 demo %%EOF"
        else:
            import io

            from PIL import Image

            buffer = io.BytesIO()
            Image.new("RGB", (4, 4), "white").save(buffer, "PNG")
            data = buffer.getvalue()
        return Archivo(data, kind, name)

    # ---------------- Catálogo ----------------
    def _categories(self, *_):
        return Respuesta(200, [{"id": cid, "name": name, "keywords": KEYWORDS.get(cid, ""), "home_zones": []}
                               for cid, (name, _) in CATEGORIES.items()])

    def _specialties(self, _, query):
        cid = query.get("category_id")
        return Respuesta(200, [{"id": sid, "name": name, "category_id": c}
                               for sid, (name, c) in self.specialties.items() if not cid or str(c) == cid])

    def _can_see_profile(self, user):
        """Como catalog/serializers._can_see_profile: nombre, foto, cobertura y horario solo
        para clientes y administradores con sesión y para el propio profesional."""
        viewer = getattr(self, "_viewer", None)
        return bool(viewer) and (viewer["role"] in ("CLIENT", "ADMIN") or viewer["id"] == user["id"])

    def _serialize(self, user, detail=False):
        pro = user["professional"]
        visible = self._can_see_profile(user)
        trades = [{
            "id": t["id"], "category_id": t["category_id"], "category": CATEGORIES[t["category_id"]][0],
            "years_experience": t["years_experience"], "description": "",
            "certification": t.get("certification"),
            "specialties": [{"id": sid, "name": name} for sid, (name, c) in self.specialties.items()
                            if c == t["category_id"] and name in t["specialties"]],
        } for t in pro["trades"] if t.get("is_active", True)]
        data = {
            "id": pro["id"], "name": f"{user['first_name']} {user['last_name']}" if visible else None,
            "first_name": user["first_name"] if visible else None,
            "last_name": user["last_name"] if visible else None,
            "specialties": [s["name"] for t in trades for s in t["specialties"]],
            "categories": [t["category"] for t in trades], "visit_fee": f"{pro['visit_fee']}",
            "rating_avg": f"{pro['rating_avg']:.2f}", "verification_status": pro["verification_status"],
            "trades": trades, "profile_photo": self._abs(user.get("profile_photo")) if visible else None,
            "commune": None, "bio": pro["bio"],
            "certifications": [
                {"trade_id": t["id"], "category": t["category"], "url": t["certification"], "verified": False}
                for t in trades if t["certification"]
            ],
            "work_photos": [self._photo_data(f) for f in pro.get("work_photos", [])],
            "coverage": pro["coverage_communes"] if visible else [],
            "work_days": pro["work_days"] if visible else [],
            "work_start": pro["work_start"] if visible else None,
            "work_end": pro["work_end"] if visible else None, "rut": None, "address": None,
            "accepts_urgent": pro["accepts_urgent"] and not self.urgent_suspended(pro),
        }
        data["rating_count"] = len(pro["opinions"])
        if detail:
            data["opinions"] = pro["opinions"]
        if not visible:
            # Como catalog/serializers.to_representation: el visitante solo ve lo básico
            data.update(bio="", visit_fee=None, work_photos=[], certifications=[])
            for t in data["trades"]:
                t["certification"] = None
            if detail:
                data["opinions"] = []
        return data

    def _approved(self):
        return [u for u in self.users.values()
                if u["professional"] and u["professional"]["verification_status"] == "APPROVED"
                and u["account_status"] == "ACTIVE" and u["professional"]["is_available"]]

    def _search(self, _, query):
        result = []
        for user in self._approved():
            pro = user["professional"]
            cats = {t["category_id"] for t in pro["trades"] if t.get("is_active", True)}
            specs = {s for t in pro["trades"] for s in t["specialties"]}
            if "category_id" in query and int(query["category_id"]) not in cats:
                continue
            if "specialty_id" in query and self.specialties.get(int(query["specialty_id"]), ("",))[0] not in specs:
                continue
            if "commune" in query and query["commune"] not in pro["coverage_communes"]:
                continue
            if query.get("urgent") == "true" and not (pro["accepts_urgent"] and not self.urgent_suspended(pro)):
                continue
            result.append(self._serialize(user))
        size = min(int(query.get("page_size", 20)), self.page_size_max)
        page = int(query.get("page", 1))
        more = page * size < len(result)
        return Respuesta(200, {"count": len(result), "next": f"?page={page + 1}" if more else None,
                               "previous": None, "results": result[(page - 1) * size: page * size]})

    def _detail(self, pid):
        user = next((u for u in self._approved() if u["professional"]["id"] == pid and u["account_status"] == "ACTIVE"), None)
        if not user:
            return Respuesta(404, {"detail": "No encontrado."})
        return Respuesta(200, self._serialize(user, detail=True))


backend = BackendSimulado()


def instalar():
    """Conecta la imitación: desde aquí, ninguna petición de la app sale a la red."""
    import requests

    requests.request = backend.request
    return backend
