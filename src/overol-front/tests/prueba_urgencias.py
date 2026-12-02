"""Apartado urgente: filtro «Urgente» en la búsqueda, solicitud urgente (3 horas para aceptar),
strike al vencer, suspensión de 1 mes con 3 strikes, apelación a soporte y gestión del admin."""

from datetime import datetime, timedelta, timezone

from comun import backend, calls, card_ids, check, errors, new_app, preparar, terminar, texts, toasts

front = preparar()

from streamlit.testing.v1 import AppTest  # noqa: E402

CLIENTE, PRO, OTRO, ADMIN = (
    "cliente1@demo.overol.cl", "profesional1@demo.overol.cl", "profesional2@demo.overol.cl", "admin@demo.overol.cl",
)
pro = backend.professional(PRO)
pid = pro["id"]


def expire(vid):
    backend.visits[vid]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)


# ---------- Búsqueda con el filtro «Urgente» ----------
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales")
check(not at.exception and {pid, backend.professional(OTRO)["id"]} <= card_ids(at), "sin filtro: aparecen todos")
at.toggle(key="search_urgent").set_value(True).run()
check(card_ids(at) == {pid} and calls("GET", "/catalog/professionals/?") and "urgent=true" in calls("GET")[-1][1],
      "con «Urgente»: solo quienes atienden urgencias (urgent=true al backend)")

# ---------- Solicitud urgente: sin fecha ni horario ----------
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pid)
at.toggle(key=f"request_urgent_{pid}").set_value(True).run()
check(not any((w.key or "") == f"request_date_{pid}" for w in at.date_input) and "3 horas" in texts(at),
      "urgente: oculta la fecha y avisa del plazo de 3 horas")
at.text_area(key=f"request_description_{pid}").input("Se reventó una cañería")
at.button(key=f"send_request_{pid}").click().run()
visit = backend.visits[max(backend.visits)]
check(visit["is_urgent"] and visit["expires_at"] - visit["created_at"] == timedelta(hours=3)
      and calls("POST", "/requests/")[-1][2]["is_urgent"] is True and "urgente enviada" in toasts(at),
      "envía la solicitud urgente (is_urgent) con 3 horas de plazo")

otro_id = backend.professional(OTRO)["id"]
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=otro_id)
check(not any((t.key or "") == f"request_urgent_{otro_id}" for t in at.toggle),
      "un profesional sin urgencias no ofrece la opción urgente")

# ---------- El profesional la ve destacada ----------
at = new_app(front, PRO, professional_navigation="Solicitudes")
check("URGENTE" in " ".join(m.value for m in at.markdown) and "strike" in errors(at),
      "el profesional ve la solicitud URGENTE y el aviso del strike")

# ---------- Vence sin aceptar: strike ----------
expire(visit["id"])
at = new_app(front, PRO, professional_navigation="Urgencias")
check(not at.exception and visit["status"] == "EXPIRED" and at.metric[1].value == "1 de 3",
      "al vencer sin aceptar: la solicitud vence y suma 1 strike")
strike_id = max(backend.strikes)

# ---------- Apelación a soporte ----------
at.button(key=f"appeal_send_{strike_id}").click().run()
check("Escribe el motivo" in texts(at) and not calls("POST", "/urgent/strikes/"), "la apelación exige un motivo")
at.text_area(key=f"appeal_message_{strike_id}").input("Estaba sin señal en una obra")
at.button(key=f"appeal_send_{strike_id}").click().run()
strike = backend.strikes[strike_id]
check(strike["appeal_status"] == "PENDING" and backend.tickets[strike["appeal_ticket_id"]]["subject"].startswith("Apelación"),
      "la apelación abre un ticket de soporte")

# ---------- El admin acepta la apelación ----------
at = new_app(front, ADMIN, admin_navigation="Urgencias")
check(not at.exception and f"appeal_accept_{strike_id}" in [b.key for b in at.button], "el admin ve la apelación pendiente")
at.text_input(key=f"appeal_reason_{strike_id}").input("Comprobado con la obra")
at.button(key=f"appeal_accept_{strike_id}").click().run()
check(strike["status"] == "REVOKED" and strike["appeal_status"] == "ACCEPTED"
      and backend.tickets[strike["appeal_ticket_id"]]["status"] == "RESOLVED", "aceptar la apelación quita el strike")

# ---------- 3 strikes: suspensión de 1 mes ----------
for n in range(3):
    vid = backend.add_visit(CLIENTE, PRO, is_urgent=True)
    expire(vid)
at = new_app(front, PRO, professional_navigation="Urgencias")
check(pro["urgent_suspended_until"] and not pro["accepts_urgent"] and "suspendido" in errors(at)
      and not any((t.key or "") == "urgent_toggle" for t in at.toggle),
      "con 3 strikes: suspendido 1 mes y sin poder reactivarlo")
cat = new_app(front, CLIENTE, client_navigation="Buscar profesionales")
cat.toggle(key="search_urgent").set_value(True).run()
check(pid not in card_ids(cat), "suspendido: no aparece en el filtro «Urgente»")

# ---------- El admin quita un strike y levanta la suspensión; agrega otro ----------
uid = backend.by_email(PRO)["id"]
at = new_app(front, ADMIN, admin_navigation="Urgencias")
at.number_input(key="strike_account_input").set_value(uid).run()
served = [s for s in backend.strikes.values() if s["professional"] == pid and s["status"] == "SERVED"]
check(len(served) == 3 and at.metric[1].value == "0 de 3", "el admin ve los strikes del profesional")
first = served[0]["id"]
at.text_input(key=f"revoke_reason_{first}").input("Error del sistema")
at.button(key=f"revoke_strike_{first}").click().run()
check(not pro["urgent_suspended_until"] and backend.active_strikes(pro) == 2, "quitar un strike levanta la suspensión")
at = new_app(front, ADMIN, admin_navigation="Urgencias", _strike_account_id=uid)
at.text_area(key="add_strike_reason").input("No se presentó a una urgencia aceptada")
at.button(key="FormSubmitter:add_strike_form-Agregar strike").click().run()
check(backend.active_strikes(pro) == 0 and pro["urgent_suspended_until"] and "suspendido de urgencias" in toasts(at),
      "agregar el 3.er strike desde el admin suspende de nuevo")

# ---------- El profesional activa o desactiva el apartado ----------
pro.update(urgent_suspended_until=None, accepts_urgent=False)
at = new_app(front, PRO, professional_navigation="Urgencias")
at.toggle(key="urgent_toggle").set_value(True).run()
check(pro["accepts_urgent"] and calls("PATCH", "/professionals/me/availability/")[-1][2] == {"accepts_urgent": True},
      "el profesional activa el apartado urgente")

terminar()
