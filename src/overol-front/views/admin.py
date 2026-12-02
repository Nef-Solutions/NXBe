"""Vistas del rol Administrador (RF 001, 008, 009) contra el backend.

Pantallas: indicadores, verificaciones pendientes (lista paginada, detalle, cédula, aprobar o
rechazar), cuentas (lista paginada, detalle y cambio de estado), moderación de comentarios,
reclamos (mediar y resolver), urgencias (strikes y apelaciones), contenidos del centro
profesional, trazabilidad (bitácora) y la bandeja de soporte.
"""

from collections import Counter
from datetime import datetime
from html import escape

import altair as alt
import streamlit as st

from core import api_client, requests_api
from core.constants import API_ROLES, MAX_TEXTO, ROLES, pantallas_visibles
from ui.components import empty_state, flash, nav_bar, page_header, section, security_note, status_badge
from views.about import about_page
from views.shared import PROFILE_FOCUS_KEY, user_profile_page


def _state_chart(counts):
    """Barras horizontales por estado. Con Altair (labelLimit=0) las etiquetas largas, como
    «Respondido por el profesional», se leen completas; st.bar_chart las cortaba en celular."""
    data = alt.Data(values=[{"Estado": state, "Cantidad": n} for state, n in counts.items()])
    # Colores y tipografía del sistema de diseño (style.css): barras marino, texto en grises fríos
    base = alt.Chart(data).encode(
        y=alt.Y("Estado:N", title=None, sort="-x",
                axis=alt.Axis(labelLimit=0, labelPadding=8, labelFontSize=12, labelColor="#334155",
                              labelFont="Inter", domain=False, ticks=False)),
        # Sin eje X: cada barra ya muestra su cantidad
        x=alt.X("Cantidad:Q", title=None, axis=None),
        tooltip=[alt.Tooltip("Estado:N"), alt.Tooltip("Cantidad:Q")],
    )
    bars = base.mark_bar(color="#1B3A66", cornerRadiusEnd=6, height=22)
    labels = base.mark_text(align="left", dx=6, color="#0F172A", font="Inter", fontWeight=700).encode(
        text=alt.Text("Cantidad:Q", format="d"))
    chart = (
        (bars + labels)
        .properties(height=alt.Step(40), padding={"left": 8, "right": 24, "top": 4, "bottom": 4})
        .configure(background="#FFFFFF", font="Inter")
        .configure_view(strokeWidth=0)
    )
    # theme=None: sin el tema de Streamlit, que en modo oscuro del navegador pinta el fondo negro
    st.altair_chart(chart, use_container_width=True, theme=None)


def admin_dashboard(user):
    options = pantallas_visibles("admin", [
        "Indicadores",
        "Verificación",
        "Usuarios",
        "Moderación",
        "Reclamos",
        "Urgencias",
        "Contenidos",
        "Trazabilidad",
        "Soporte",
        "Quiénes somos",
    ])
    badges = {}
    try:
        badges["Soporte"] = sum(1 for t in api_client.list_tickets() if t.get("status") != "RESOLVED")
        badges["Reclamos"] = sum(1 for c in requests_api.list_claims() if c["raw_status"] == "ESCALATED")
        badges["Urgencias"] = len(api_client.admin_list_strikes(appeal_status="PENDING") or [])
    except api_client.ApiError:
        pass

    menu = nav_bar("admin_navigation", options, badges=badges)

    page_header(
        "Panel de administración",
        "Verificaciones, cuentas, moderación, reclamos, urgencias, contenidos, trazabilidad y soporte.",
    )

    # Al cambiar de sección se olvida la opción elegida en el menú lateral
    if st.session_state.get("_admin_prev_menu") != menu:
        st.session_state.pop(PROFILE_FOCUS_KEY, None)
        st.session_state["_admin_prev_menu"] = menu

    # «Mi perfil», «Editar datos» y «Cambiar contraseña» del menú lateral (misma pantalla del resto)
    if st.session_state.get(PROFILE_FOCUS_KEY):
        st.button("Volver al panel", key="admin_account_back", icon=":material/arrow_back:", on_click=st.session_state.pop,
                  args=(PROFILE_FOCUS_KEY, None))
        user_profile_page(user)
        return

    if menu == "Indicadores":
        admin_summary()

    elif menu == "Verificación":
        admin_verification(user)

    elif menu == "Usuarios":
        admin_users(user)

    elif menu == "Moderación":
        admin_moderation(user)

    elif menu == "Reclamos":
        admin_claims(user)

    elif menu == "Urgencias":
        admin_urgent(user)

    elif menu == "Contenidos":
        admin_contents(user)

    elif menu == "Trazabilidad":
        admin_audit(user)

    elif menu == "Soporte":
        admin_support(user)

    elif menu == "Quiénes somos":
        about_page()


ESTADOS_SOLICITUD = {
    "PENDING": "Pendiente", "ACCEPTED": "Aceptada", "REJECTED": "Rechazada", "CANCELLED": "Cancelada",
    "EXPIRED": "Vencida", "PROFESSIONAL_FINISHED": "Finalizada por profesional", "COMPLETED": "Completada",
    "FORCED_CLOSED": "Cerrada por administración",
}
NAVY = "#1B3A66"
NAVY_SOFT = "#94A3B8"


def _plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


def _kpi_row(items):
    """Fila de indicadores: cifra grande, nombre y una línea de contexto. `items`: [(etiqueta, valor, detalle)]."""
    cards = "".join(
        f'<div class="metric-card kpi-card"><div class="metric-label">{escape(label)}</div>'
        f'<div class="metric-number">{escape(str(value))}</div>'
        f'<div class="kpi-detail">{escape(detail)}</div></div>'
        for label, value, detail in items
    )
    st.markdown(f'<div class="kpi-grid">{cards}</div>', unsafe_allow_html=True)


def _meter_list(rows):
    """Proporciones contra su total (barra de avance por fila). `rows`: [(nombre, parte, total)]."""
    html = []
    for name, part, whole in rows:
        share = round(100 * part / whole) if whole else 0
        html.append(
            f'<div class="meter-row"><div class="meter-name">{escape(name)}</div>'
            f'<div class="meter-track" role="img" aria-label="{escape(name)}: {part} de {whole} ({share}%)">'
            f'<div class="meter-fill" style="width:{share}%"></div></div>'
            f'<div class="meter-figure"><b>{part}</b> de {whole} · {share}%</div></div>'
        )
    st.markdown(f'<div class="meter-list">{"".join(html)}</div>', unsafe_allow_html=True)


def _weekly_chart(weeks, field, label):
    """Columnas por semana (una sola serie, marino). La semana actual va más clara porque aún no termina."""
    from datetime import date

    values = []
    for i, week in enumerate(weeks):
        start = date.fromisoformat(week["week_start"])
        values.append({
            "Semana": start.strftime("%d-%m"),
            "Desde": start.strftime("%d-%m-%Y"),
            label: week.get(field, 0),
            "Estado": "Semana en curso" if i == len(weeks) - 1 else "Semana cerrada",
        })
    data = alt.Data(values=values)
    order = [v["Semana"] for v in values]
    base = alt.Chart(data).encode(
        x=alt.X("Semana:N", sort=order, title=None,
                axis=alt.Axis(labelAngle=0, labelColor="#64748B", labelFontSize=11, domainColor="#CBD5E1", ticks=False,
                              labelOverlap=True)),
        y=alt.Y(f"{label}:Q", title=None,
                axis=alt.Axis(tickMinStep=1, format="d", labelColor="#64748B", gridColor="#EEF2F6", domain=False,
                              ticks=False)),
        tooltip=[alt.Tooltip("Desde:N", title="Semana desde"), alt.Tooltip(f"{label}:Q", format="d")],
    )
    bars = base.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=18).encode(
        color=alt.Color("Estado:N", scale=alt.Scale(domain=["Semana cerrada", "Semana en curso"], range=[NAVY, NAVY_SOFT]),
                        legend=None))
    chart = (
        bars.properties(height=190, padding={"left": 4, "right": 8, "top": 8, "bottom": 4})
        .configure(background="#FFFFFF", font="Inter")
        .configure_view(strokeWidth=0)
    )
    st.altair_chart(chart, use_container_width=True, theme=None)


def admin_summary():
    """Indicadores (GET /auth/admin/stats/ y reclamos y tickets): primero las cifras clave con
    contexto, luego la evolución por semana, qué se pide, en qué estado está y cómo van las
    proporciones importantes; al final reclamos y soporte."""
    section("Indicadores de la plataforma")
    st.caption("Resumen de la actividad de Overol. Las semanas van de lunes a domingo; la última barra, más clara, es la semana en curso.")

    try:
        stats = api_client.admin_stats()
    except api_client.ApiError as error:
        st.error(f"No se pudieron cargar los conteos de la plataforma. {error}")
        stats = None

    if stats:
        _platform_overview(stats)

    _support_overview()


def _platform_overview(stats):
    users = stats.get("users") or {}
    pros = stats.get("professionals") or {}
    reqs = stats.get("requests") or {}
    by_status = reqs.get("by_status") or {}
    by_account = users.get("by_account_status") or {}
    subs = (stats.get("subscriptions") or {}).get("active", 0)
    total_pros = sum(pros.get(k, 0) for k in ("verified", "pending", "rejected"))

    _kpi_row([
        ("Usuarios registrados", users.get("total", 0),
         f"+{users.get('new_last_30_days', 0)} en los últimos 30 días"),
        ("Solicitudes", reqs.get("total", 0),
         f"+{reqs.get('last_30_days', 0)} en 30 días · {_plural(reqs.get('urgent', 0), 'urgente', 'urgentes')}"),
        ("Profesionales verificados", pros.get("verified", 0),
         f"de {total_pros} · {_plural(pros.get('pending', 0), 'pendiente', 'pendientes')}"),
        ("Suscripciones vigentes", subs, f"de {_plural(users.get('clients', 0), 'cliente', 'clientes')}"),
    ])

    weeks = stats.get("weeks") or []
    if weeks:
        c1, c2 = st.columns(2)
        with c1, st.container(key="admin_chart_weekly_requests"):
            st.markdown("#### Solicitudes por semana")
            st.caption(f"Últimas {len(weeks)} semanas")
            _weekly_chart(weeks, "requests", "Solicitudes")
        with c2, st.container(key="admin_chart_weekly_users"):
            st.markdown("#### Usuarios nuevos por semana")
            st.caption(f"Últimas {len(weeks)} semanas")
            _weekly_chart(weeks, "new_users", "Usuarios nuevos")

    c1, c2 = st.columns(2)
    with c1, st.container(key="admin_chart_trades"):
        st.markdown("#### Oficios más solicitados")
        trades = Counter({t["name"]: t["total"] for t in stats.get("top_trades") or []})
        if trades:
            _state_chart(trades)
        else:
            st.caption("Aún no hay solicitudes.")
    with c2, st.container(key="admin_chart_requests"):
        st.markdown("#### Estado de las solicitudes")
        visit_states = Counter({ESTADOS_SOLICITUD.get(k, k): v for k, v in by_status.items() if v})
        if visit_states:
            _state_chart(visit_states)
        else:
            st.caption("Aún no hay solicitudes.")

    with st.container(key="admin_chart_health"):
        st.markdown("#### Salud de la plataforma")
        st.caption("Qué parte de cada grupo cumple la condición.")
        _meter_list([
            ("Profesionales verificados", pros.get("verified", 0), total_pros),
            ("Clientes con suscripción vigente", subs, users.get("clients", 0)),
            ("Cuentas activas", by_account.get("ACTIVE", 0), users.get("total", 0)),
            ("Solicitudes completadas", by_status.get("COMPLETED", 0), reqs.get("total", 0)),
        ])


def _support_overview():
    st.markdown("#### Reclamos y soporte")
    try:
        claims = requests_api.list_claims()
        tickets = api_client.list_tickets()
    except api_client.ApiError as error:
        st.error(f"No se pudieron cargar los reclamos y tickets. {error}")
        return

    claim_states = Counter(c["status"] for c in claims)
    ticket_states = Counter(api_client.ESTADOS_TICKET.get(t.get("status"), t.get("status")) for t in tickets)
    open_tickets = sum(v for k, v in ticket_states.items() if k != "Resuelto")

    _kpi_row([
        ("Reclamos", len(claims), f"{claim_states.get('En mediación', 0)} en mediación"),
        ("Tickets de soporte", len(tickets), _plural(open_tickets, "abierto", "abiertos")),
    ])

    if not claims and not tickets:
        st.caption("Todavía no hay reclamos ni tickets de soporte.")
        return
    c1, c2 = st.columns(2)
    with c1, st.container(key="admin_chart_claims"):
        st.markdown("#### Estado de reclamos")
        if claim_states:
            _state_chart(claim_states)
        else:
            st.caption("Sin reclamos.")
    with c2, st.container(key="admin_chart_tickets"):
        st.markdown("#### Estado de tickets")
        if ticket_states:
            _state_chart(ticket_states)
        else:
            st.caption("Sin tickets.")


VERIF_PAGE_SIZE = 10
ACCOUNTS_PAGE_SIZE = 20
NO_PERMISSION = "Tu cuenta no tiene permiso de administrador para ver esta información."


def _fecha(value):
    """Fecha ISO del backend como dd-mm-aaaa HH:MM, o «—»."""
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return (parsed.astimezone() if parsed.tzinfo else parsed).strftime("%d-%m-%Y %H:%M")


def _set_page(key, page):
    st.session_state[key] = page


def _pager(key, page, total, size):
    """«Página x de y» con Anterior y Siguiente (callbacks: corren antes de redibujar)."""
    pages = max(1, -(-total // size))
    if pages == 1:
        return
    c1, c2, c3 = st.columns([1, 2, 1], vertical_alignment="center")
    c1.button("Anterior", key=f"{key}_prev", icon=":material/chevron_left:", disabled=page <= 1,
              on_click=_set_page, args=(key, page - 1), use_container_width=True)
    c2.markdown(f'<div class="results-count" style="text-align:center">Página {page} de {pages}</div>',
                unsafe_allow_html=True)
    c3.button("Siguiente", key=f"{key}_next", icon=":material/chevron_right:", disabled=page >= pages,
              on_click=_set_page, args=(key, page + 1), use_container_width=True)


def _api_problem(error, what):
    """Mensaje de error sin romper la pantalla (403: sin permiso de administrador)."""
    st.error(NO_PERMISSION if error.status == 403 else f"No se pudo cargar {what}. {error}")


def _full_name(data):
    return f"{data.get('first_name') or ''} {data.get('last_name') or ''}".strip() or data.get("email") or "Sin nombre"


def admin_verification(user):
    """Verificaciones pendientes (GET /auth/admin/verifications/), detalle con la cédula y
    decisión (POST /auth/verification/{id}/approve|reject/)."""
    section("Verificación de profesionales")

    if st.session_state.pop("_verif_done", False):
        st.session_state["verif_profile_id"] = None  # decisión registrada: vuelve a la lista
    with st.expander("Buscar por id del perfil profesional"):
        pid = st.number_input("Id del perfil profesional", min_value=1, step=1, value=None, key="verif_profile_id")

    if pid:
        _verification_detail(int(pid))
    else:
        _verification_list()


def _open_verification(pid):
    st.session_state["verif_profile_id"] = pid


def _close_verification():
    st.session_state["verif_profile_id"] = None


def _verification_list():
    page = st.session_state.get("_verif_page", 1)
    try:
        data = api_client.list_pending_verifications(page, VERIF_PAGE_SIZE)
    except api_client.ApiError as error:
        _api_problem(error, "las verificaciones pendientes")
        return

    total = data["count"]
    if not total:
        empty_state("", "No hay verificaciones pendientes",
                    "Cuando un profesional se registre o suba su cédula, aparecerá aquí para revisarlo.")
        return

    st.markdown(
        f'<div class="results-count"><b>{total}</b> profesional{"es" if total != 1 else ""} '
        f'esperan revisión</div>',
        unsafe_allow_html=True,
    )
    for item in data["results"]:
        pid = item["id"]
        trades = ", ".join(t.get("category") or "" for t in item.get("trades") or []) or "Sin oficios"
        docs = (f'Cédula: frente {"cargado" if item.get("has_id_card_front") else "falta"} · '
                f'reverso {"cargado" if item.get("has_id_card_back") else "falta"}')
        with st.container(border=True):
            st.markdown(f"**{escape(_full_name(item))}** · perfil #{pid}")
            st.markdown(
                f'<div class="admin-row-meta">{escape(item.get("email") or "")} · {escape(item.get("commune") or "Sin comuna")}'
                f' · {escape(trades)}<br>{docs}</div>',
                unsafe_allow_html=True,
            )
            st.button("Revisar", key=f"verif_open_{pid}", icon=":material/visibility:",
                      on_click=_open_verification, args=(pid,))
    _pager("_verif_page", page, total, VERIF_PAGE_SIZE)


def _verification_detail(pid):
    st.button("Volver a la lista", key="verif_back", icon=":material/arrow_back:", on_click=_close_verification)

    try:
        data = api_client.get_pending_verification(pid)
    except api_client.ApiError as error:
        if error.status == 403:
            st.error(NO_PERMISSION)
            return
        data = None
        if error.status == 404:
            st.info(f"El perfil #{pid} no está entre los pendientes (puede que ya se haya resuelto). "
                    "Igual puedes revisar su cédula y registrar una decisión.")
        else:
            st.error(f"No se pudo cargar el detalle. {error}")

    if data:
        with st.container(border=True):
            st.markdown(f"#### {escape(_full_name(data))} · perfil #{pid}")
            rows = [
                ("Correo", data.get("email")), ("Teléfono", data.get("phone")), ("RUT", data.get("rut")),
                ("Comuna", data.get("commune")), ("Dirección", data.get("address")),
                ("Titular", data.get("headline")),
                ("Comunas de cobertura", ", ".join(data.get("coverage_communes") or [])),
            ]
            st.markdown("  \n".join(f"**{label}:** {escape(str(value))}" for label, value in rows if value))
            if data.get("bio"):
                st.caption(data["bio"])
            for trade in data.get("trades") or []:
                specs = ", ".join(trade.get("specialties") or []) or "sin especialidades"
                line = (f"**{escape(trade.get('category') or '')}** · {trade.get('years_experience') or 0} años · "
                        f"{escape(specs)}")
                if trade.get("certification"):
                    line += f" · [Ver certificación]({trade['certification']})"
                st.markdown(line)
            st.caption(
                f"Cédula: frente {'cargado' if data.get('has_id_card_front') else 'falta'} · "
                f"reverso {'cargado' if data.get('has_id_card_back') else 'falta'}"
            )

    c1, c2 = st.columns(2)
    for col, side, label in ((c1, "front", "Frente"), (c2, "back", "Reverso")):
        with col:
            st.markdown(f"**{label} de la cédula**")
            if st.button(f"Ver {label.lower()}", key=f"view_doc_{side}_{pid}"):
                try:
                    doc_data, kind, name = api_client.download_verification_document(pid, side)
                except api_client.ApiError as error:
                    st.error(str(error))
                else:
                    st.session_state[f"_doc_{side}_{pid}"] = (doc_data, kind, name)
            doc = st.session_state.get(f"_doc_{side}_{pid}")
            if doc:
                doc_data, kind, name = doc
                if kind.startswith("image/"):
                    try:
                        st.image(doc_data)
                    except Exception:
                        st.caption("No se pudo mostrar la imagen: descárgala para revisarla.")
                else:
                    st.caption(f"Archivo {name}: descárgalo para revisarlo.")
                st.download_button("Descargar", doc_data, file_name=name, mime=kind, key=f"download_doc_{side}_{pid}")

    reason = st.text_area(
        "Motivo de la decisión",
        max_chars=MAX_TEXTO,
        placeholder="Obligatorio al rechazar. Se le informa al profesional.",
        key=f"verif_reason_{pid}",
    )
    a1, a2 = st.columns(2)
    if a1.button("Aprobar verificación", type="primary", key=f"admin_approve_{pid}", icon=":material/check:"):
        _decide(pid, "approve", reason)
    if a2.button("Rechazar verificación", key=f"admin_reject_{pid}", icon=":material/close:"):
        if not reason.strip():
            st.warning("Escribe el motivo del rechazo.")
        else:
            _decide(pid, "reject", reason)

    security_note("La cédula es privada: se descarga solo con una cuenta de administrador del equipo (is_staff).")


def _decide(pid, decision, reason):
    try:
        api_client.decide_verification(pid, decision, reason)
    except api_client.ApiError as error:
        st.error(f"No se pudo registrar la decisión. {error}")
        return
    for side in ("front", "back"):
        st.session_state.pop(f"_doc_{side}_{pid}", None)
    st.session_state["_verif_done"] = True  # el id se limpia en la próxima ejecución (antes del campo)
    flash("Profesional aprobado." if decision == "approve" else "Profesional rechazado.",
          "success" if decision == "approve" else "warning")
    st.rerun()


def admin_users(user):
    """Cuentas (GET /auth/admin/accounts/, paginada), detalle y cambio de estado con motivo
    (POST /auth/admin/accounts/{id}/status/)."""
    section("Cuentas de usuarios")

    page = st.session_state.get("_accounts_page", 1)
    try:
        data = api_client.list_accounts(page, ACCOUNTS_PAGE_SIZE)
    except api_client.ApiError as error:
        _api_problem(error, "las cuentas")
        data = None

    rows = data["results"] if data else []
    if data and not data["count"]:
        empty_state("", "Aún no hay cuentas", "Las cuentas aparecerán aquí cuando las personas se registren.")
    elif rows:
        st.markdown(f'<div class="results-count"><b>{data["count"]}</b> cuentas</div>', unsafe_allow_html=True)
        st.dataframe(
            [{
                "Id": r["id"],
                "Nombre": _full_name(r),
                "Correo": r.get("email") or "",
                "Rol": ROLES.get(API_ROLES.get(r.get("role")), r.get("role") or ""),
                "Estado": api_client.ESTADOS_CUENTA.get(r.get("account_status"), r.get("account_status") or ""),
                "Último ingreso": _fecha(r.get("last_login")),
            } for r in rows],
            hide_index=True,
            use_container_width=True,
            key="accounts_table",
        )
        _pager("_accounts_page", page, data["count"], ACCOUNTS_PAGE_SIZE)

    # ---------- Ver una cuenta y cambiar su estado ----------
    st.markdown("#### Ver o cambiar una cuenta")
    labels = {r["id"]: f"#{r['id']} · {_full_name(r)} · {r.get('email') or ''}" for r in rows}
    c1, c2 = st.columns([2, 1])
    picked = c1.selectbox("Cuenta de esta página", list(labels), index=None, format_func=labels.get,
                          placeholder="Elige una cuenta", key="account_pick") if labels else None
    typed = c2.number_input("O escribe su id", min_value=1, step=1, value=None, key="account_user_id")
    uid = int(typed) if typed else picked
    if not uid:
        st.caption("Elige una cuenta de la tabla o escribe su id para ver su estado y cambiarlo.")
        return

    try:
        account = api_client.get_account(uid)
    except api_client.ApiError as error:
        if error.status == 403:
            st.error(NO_PERMISSION)
        else:
            st.error(f"No se pudo cargar la cuenta #{uid}. {error}")
        return

    current = account.get("account_status")
    with st.container(border=True):
        st.markdown(f"**{escape(_full_name(account))}** · cuenta #{uid}")
        status_badge(api_client.ESTADOS_CUENTA.get(current, current or "—"))
        st.markdown(
            f'<div class="admin-row-meta">{escape(account.get("email") or "")} · '
            f'{escape(ROLES.get(API_ROLES.get(account.get("role")), account.get("role") or ""))}'
            f' · registrada el {_fecha(account.get("date_joined"))[:10]} · último ingreso {_fecha(account.get("last_login"))}</div>',
            unsafe_allow_html=True,
        )

    if account.get("professional_profile_id"):
        st.button("Ver strikes de urgencias", key="account_go_strikes", icon=":material/emergency:",
                  on_click=_open_strikes, args=(uid,))

    if uid == user["id"]:
        st.info("Es tu propia cuenta: no puedes cambiar su estado.")
        return

    with st.form("account_status_form", clear_on_submit=True):
        status = st.selectbox(
            "Nuevo estado",
            list(api_client.ESTADOS_CUENTA),
            format_func=lambda s: api_client.ESTADOS_CUENTA[s],
            key="account_status",
        )
        reason = st.text_area(
            "Motivo (obligatorio)",
            max_chars=MAX_TEXTO,
            placeholder="Se registra en la bitácora del backend y se le notifica al usuario.",
            key="account_reason",
        )
        confirm = st.checkbox("Confirmo que quiero cambiar el estado de esta cuenta", key="account_confirm")
        sent = st.form_submit_button("Cambiar estado", type="primary")

    if sent:
        if not reason.strip():
            st.warning("Escribe el motivo.")
        elif not confirm:
            st.warning("Marca la confirmación para cambiar el estado.")
        elif status == current:
            st.info(f"La cuenta ya está {api_client.ESTADOS_CUENTA.get(status, status).lower()}.")
        else:
            try:
                result = api_client.set_account_status(uid, status, reason)
            except api_client.ApiError as error:
                st.error(f"No se pudo cambiar el estado. {error}")
                return
            flash(f"Cuenta #{result.get('id', uid)}: {api_client.ESTADOS_CUENTA.get(result.get('account_status'), status)}.")
            st.rerun()

    st.caption(
        "Ojo: hoy una cuenta **suspendida** puede seguir usando una sesión ya abierta hasta que venza; "
        "**desactivada** corta la sesión de inmediato (pedido al backend)."
    )


MODERATION_PAGE_SIZE = 10
AUTHOR_FILTERS = {"Todos": None, "Clientes (sobre profesionales)": "CLIENT", "Profesionales (sobre clientes)": "PROFESSIONAL"}
VISIBILITY_FILTERS = {"Visibles y ocultos": None, "Solo visibles": True, "Solo ocultos": False}
ROL_PERSONA = {"CLIENT": "Cliente", "PROFESSIONAL": "Profesional", "ADMIN": "Administrador"}
SANCIONES = {"SUSPENDED": "Suspender la cuenta", "BLOCKED": "Bloquear la cuenta"}


def _reset_moderation_page():
    st.session_state["_moderation_page"] = 1


def _rating_visibility(rid, action):
    # Callback: oculta o muestra el comentario antes de redibujar
    try:
        api_client.admin_rating_visibility(rid, action, "Comentario ocultado por moderación." if action == "hide"
                                           else "Comentario vuelto a mostrar por moderación.")
    except api_client.ApiError as error:
        flash(f"No se pudo cambiar el comentario #{rid}. {error}", "warning")
        return
    flash(f"Comentario #{rid} {'ocultado' if action == 'hide' else 'visible otra vez'}.")


def admin_moderation(user):
    """Comentarios de las calificaciones (GET /admin/ratings/) para detectar malos tratos: quién
    escribe y a quién, las notas, alertas (reportado, trato 1–2, palabras ofensivas), ocultar o
    mostrar (POST .../hide|show/) y sancionar a quien escribe (POST /auth/admin/accounts/{id}/status/)."""
    section("Moderación de comentarios")
    st.caption(
        "Revisa lo que escriben clientes y profesionales al calificarse. «Requieren revisión» junta los "
        "comentarios reportados, los que ponen 1 o 2 en trato y los que tienen palabras ofensivas o "
        "amenazas. Las alertas son solo una ayuda: nada se oculta ni se sanciona solo."
    )

    c1, c2, c3 = st.columns([1.2, 1.4, 1.2])
    show = c1.radio("Mostrar", ["Requieren revisión", "Todos"], key="moderation_scope", on_change=_reset_moderation_page)
    author = c2.selectbox("Quién escribe", list(AUTHOR_FILTERS), key="moderation_author", on_change=_reset_moderation_page)
    visible = c3.selectbox("Visibilidad", list(VISIBILITY_FILTERS), key="moderation_visible", on_change=_reset_moderation_page)
    text = st.text_input("Buscar en los comentarios", key="moderation_q", placeholder="Ej.: grosero, gritó, no llegó",
                         on_change=_reset_moderation_page)

    page = st.session_state.get("_moderation_page", 1)
    try:
        data = api_client.admin_list_ratings(page, MODERATION_PAGE_SIZE, review=show == "Requieren revisión",
                                             author_role=AUTHOR_FILTERS[author], visible=VISIBILITY_FILTERS[visible], q=text)
    except api_client.ApiError as error:
        _api_problem(error, "los comentarios")
        return

    if not data["count"]:
        empty_state("", "No hay comentarios con estos filtros",
                    "Cuando un comentario sea reportado o tenga señales de mal trato, aparecerá en «Requieren revisión».")
        return

    st.markdown(f'<div class="results-count"><b>{data["count"]}</b> comentarios</div>', unsafe_allow_html=True)
    for rating in data["results"]:
        _moderation_card(user, rating)
    _pager("_moderation_page", page, data["count"], MODERATION_PAGE_SIZE)


def _moderation_card(user, rating):
    rid = rating["id"]
    author_role = ROL_PERSONA.get(rating.get("author_role"), rating.get("author_role") or "")
    target_role = ROL_PERSONA.get(rating.get("target_role"), rating.get("target_role") or "")
    author_status = rating.get("author_account_status") or "ACTIVE"

    with st.container(border=True, key=f"moderation_{rid}"):
        st.markdown(
            f"**{escape(rating.get('author_full_name') or rating.get('author_name') or 'Usuario')}** ({author_role}) "
            f"→ **{escape(rating.get('target_full_name') or 'Usuario')}** ({target_role})"
        )
        st.caption(
            f"Comentario #{rid} · Solicitud #{rating.get('visit')} · {_fecha(rating.get('created_at'))} · "
            f"Calidad {rating.get('quality')}/5 · Puntualidad {rating.get('punctuality')}/5 · Trato {rating.get('treatment')}/5"
        )

        alerts = []
        if rating.get("is_reported"):
            alerts.append("Reportado" + (f": «{rating['report_reason']}»" if rating.get("report_reason") else ""))
        if rating.get("low_treatment"):
            alerts.append(f"Trato {rating.get('treatment')}/5")
        if rating.get("flagged_terms"):
            alerts.append("Palabras de alerta: " + ", ".join(rating["flagged_terms"]))
        if alerts:
            st.warning(" · ".join(alerts), icon=":material/flag:")

        st.markdown(f"> {escape(rating.get('comment') or '')}")

        badges = st.columns([1, 1, 3])
        with badges[0]:
            status_badge("Visible" if rating.get("is_visible", True) else "Oculto")
        with badges[1]:
            status_badge(f"Cuenta {api_client.ESTADOS_CUENTA.get(author_status, author_status).lower()}")

        actions = st.columns(2)
        if rating.get("is_visible", True):
            actions[0].button("Ocultar comentario", key=f"moderation_hide_{rid}", icon=":material/visibility_off:",
                              on_click=_rating_visibility, args=(rid, "hide"), use_container_width=True)
        else:
            actions[0].button("Volver a mostrar", key=f"moderation_show_{rid}", icon=":material/visibility:",
                              on_click=_rating_visibility, args=(rid, "show"), use_container_width=True)

        if rating.get("author") == user["id"] or rating.get("author_role") == "ADMIN":
            return
        with actions[1].popover(f"Sancionar a {author_role.lower()}", icon=":material/gavel:", use_container_width=True):
            _sanction_form(rating)


def _sanction_form(rating):
    rid, uid = rating["id"], rating["author"]
    name = rating.get("author_full_name") or "esta persona"
    st.markdown(f"**Sancionar a {escape(name)}**")
    st.caption("Cambia el estado de su cuenta. Queda en la bitácora y la persona recibe una notificación con el motivo.")
    with st.form(f"moderation_sanction_{rid}", clear_on_submit=True):
        status = st.selectbox("Sanción", list(SANCIONES), format_func=SANCIONES.get, key=f"moderation_status_{rid}")
        reason = st.text_area("Motivo (obligatorio)", max_chars=MAX_TEXTO, key=f"moderation_reason_{rid}",
                              value=f"Malos tratos en el comentario #{rid} de la solicitud #{rating.get('visit')}.")
        confirm = st.checkbox("Confirmo la sanción", key=f"moderation_confirm_{rid}")
        sent = st.form_submit_button("Aplicar sanción", type="primary", key=f"moderation_apply_{rid}")
    if not sent:
        return
    if not reason.strip():
        st.warning("Escribe el motivo.")
    elif not confirm:
        st.warning("Marca la confirmación para aplicar la sanción.")
    elif status == rating.get("author_account_status"):
        st.info(f"La cuenta ya está {api_client.ESTADOS_CUENTA.get(status, status).lower()}.")
    else:
        try:
            api_client.set_account_status(uid, status, reason)
        except api_client.ApiError as error:
            st.error(f"No se pudo aplicar la sanción. {error}")
            return
        flash(f"{name}: cuenta {api_client.ESTADOS_CUENTA.get(status, status).lower()}.")
        st.rerun()


def admin_claims(user):
    """Reclamos de posventa (GET /api/claims/: todos) y resolución con mediación."""
    section("Reclamos y mediación")

    try:
        claims = requests_api.list_claims()
    except api_client.ApiError as error:
        st.error(f"No se pudieron cargar los reclamos. {error}")
        return

    if not claims:
        empty_state("", "No existen reclamos", "Aquí aparecerán los reclamos de posventa de los clientes.")
        return

    for claim in claims:
        cid = claim["id"]
        with st.container(border=True):
            st.markdown(f"### Reclamo #{cid}")
            status_badge(claim["status"])
            st.caption(f"Solicitud #{claim['visit']} · abierto el {claim['created_at']}")
            st.write(f"**Motivo:** {claim['description']}")
            if claim["professional_response"]:
                st.write(f"**Respuesta del profesional:** {claim['professional_response']}")
            if claim["admin_resolution"]:
                st.write(f"**Resolución:** {claim['admin_resolution']}")

            if claim["raw_status"] != "RESOLVED":
                resolution = st.text_area(
                    "Resolución / mediación",
                    max_chars=MAX_TEXTO,
                    key=f"claim_resolution_{cid}",
                )
                if st.button("Resolver reclamo", key=f"save_claim_{cid}"):
                    if not resolution.strip():
                        st.warning("Escribe la resolución.")
                        continue
                    try:
                        requests_api.claim_action(cid, "resolve", resolution=resolution.strip())
                    except api_client.ApiError as error:
                        st.error(f"No se pudo resolver el reclamo. {error}")
                        continue
                    flash(f"Reclamo #{cid} resuelto.")
                    st.rerun()


def _set_ticket_status(tid, status):
    """Cambia un ticket entre «Abierto» y «En revisión» (PATCH /api/tickets/{id}/status/)."""
    try:
        api_client.set_ticket_status(tid, status)
    except api_client.ApiError as error:
        flash(f"No se pudo cambiar el estado del ticket #{tid}. {error}", "error")
        return
    label = api_client.ESTADOS_TICKET.get(status, status)
    flash(f"Ticket #{tid} marcado como «{label}».")


def admin_support(user):
    """Bandeja de soporte: todos los tickets de clientes y profesionales (GET /api/tickets/?status=&category=),
    con quién lo envió, su conversación (GET/POST .../messages/) y «Responder y resolver» (POST .../resolve/)."""
    from views.support import OPEN_TICKET_KEY, _toggle_ticket, ticket_header, ticket_thread

    section("Bandeja de soporte")

    labels = {"Abiertos": "OPEN", "En revisión": "IN_REVIEW", "Resueltos": "RESOLVED", "Todos": None}
    chosen = st.radio("Mostrar", list(labels), horizontal=True, key="support_filter")
    categories = {"Todos los tipos": None, **{v: k for k, v in api_client.CATEGORIAS_TICKET.items()}}
    category = st.selectbox("Tipo", list(categories), key="support_category_filter")

    try:
        tickets = api_client.list_tickets(labels[chosen], categories[category])
    except api_client.ApiError as error:
        st.error(f"No se pudo cargar la bandeja. {error}")
        return

    if not tickets:
        empty_state("", "No hay tickets", "Cuando un cliente o un profesional escriba a soporte, aparecerá aquí.")
        return

    open_id = st.session_state.get(f"{OPEN_TICKET_KEY}_admin")
    for ticket in tickets:
        tid = ticket["id"]
        with st.container(border=True, key=f"admin_ticket_{tid}"):
            ticket_header(ticket, viewer_is_admin=True)
            is_open = open_id == tid
            if not is_open:
                st.write(ticket.get("description", ""))
                if ticket.get("response"):
                    st.write(f"**Respuesta de soporte:** {ticket['response']}")
            st.button(
                "Ocultar conversación" if is_open else "Ver conversación y responder",
                key=f"support_toggle_admin_{tid}",
                icon=":material/expand_less:" if is_open else ":material/forum:",
                on_click=_toggle_ticket,
                args=("admin", tid),
            )
            if is_open:
                ticket_thread(ticket, True, "admin")
            if ticket.get("status") == "OPEN":
                st.button("Marcar «En revisión»", key=f"support_review_{tid}", icon=":material/pending_actions:",
                          help="Indica que ya lo estás viendo; el usuario lo ve como «En revisión».",
                          on_click=_set_ticket_status, args=(tid, "IN_REVIEW"))
            elif ticket.get("status") == "IN_REVIEW":
                st.button("Volver a «Abierto»", key=f"support_reopen_{tid}", icon=":material/undo:",
                          on_click=_set_ticket_status, args=(tid, "OPEN"))
            if ticket.get("status") != "RESOLVED":
                response = st.text_area("Respuesta final al usuario", max_chars=MAX_TEXTO, key=f"support_reply_{tid}")
                if st.button("Responder y resolver", type="primary", key=f"support_resolve_{tid}"):
                    if not response.strip():
                        st.warning("Escribe la respuesta.")
                        continue
                    try:
                        api_client.resolve_ticket(tid, response)
                    except api_client.ApiError as error:
                        st.error(f"No se pudo responder el ticket. {error}")
                        continue
                    flash(f"Ticket #{tid} respondido y resuelto. El usuario recibe una notificación.")
                    st.rerun()


STRIKE_ACCOUNT_KEY = "_strike_account_id"


def _open_strikes(uid):
    st.session_state[STRIKE_ACCOUNT_KEY] = uid
    st.session_state["strike_account_input"] = uid
    st.session_state["admin_navigation"] = "Urgencias"
    st.session_state["_admin_prev_menu"] = "Urgencias"


def _strike_line(strike):
    return (
        f"**Strike #{strike['id']}** · {escape(strike.get('professional_name') or '')} · "
        f"{_fecha(strike.get('created_at'))} · "
        f"{api_client.ESTADOS_STRIKE.get(strike.get('status'), strike.get('status'))} · "
        f"{api_client.ESTADOS_APELACION.get(strike.get('appeal_status') or '', strike.get('appeal_status'))}"
    )


def _strike_action(strike_id, action, reason, success):
    if not reason.strip():
        st.warning("Escribe el motivo.")
        return
    try:
        result = api_client.admin_strike_action(strike_id, action, reason)
    except api_client.ApiError as error:
        st.error(f"No se pudo actualizar el strike. {error}")
        return
    summary = result.get("summary") or {}
    if summary.get("suspended_until") is None and action == "revoke":
        success += " Si tenía una suspensión vigente por este strike, se levantó."
    flash(success)
    st.rerun()


def admin_urgent(user):
    """Apartado urgente: apelaciones de strikes y gestión de strikes por profesional
    (GET/POST /api/admin/urgent/strikes/ y POST .../{id}/revoke|reject-appeal/)."""
    section("Urgencias: strikes y apelaciones")
    st.caption(
        "Un profesional recibe un strike si no acepta una solicitud urgente en 3 horas. Con 3 strikes "
        "se suspende su servicio urgente por 1 mes. Quitar un strike que causó la suspensión vigente la levanta."
    )

    # ---------- Apelaciones pendientes ----------
    st.markdown("#### Apelaciones pendientes")
    try:
        appeals = api_client.admin_list_strikes(appeal_status="PENDING") or []
    except api_client.ApiError as error:
        _api_problem(error, "las apelaciones")
        appeals = []
    if not appeals:
        st.caption("No hay apelaciones pendientes.")
    for strike in appeals:
        sid = strike["id"]
        with st.container(border=True):
            st.markdown(_strike_line(strike))
            st.write(f"**Motivo del strike:** {strike.get('reason') or ''}")
            if strike.get("appeal_ticket_id"):
                st.caption(f"Ticket de soporte #{strike['appeal_ticket_id']} (el mensaje del profesional está en «Soporte»).")
            reason = st.text_input("Respuesta al profesional", max_chars=MAX_TEXTO, key=f"appeal_reason_{sid}")
            c1, c2 = st.columns(2)
            if c1.button("Aceptar apelación (quitar strike)", key=f"appeal_accept_{sid}", type="primary",
                         use_container_width=True):
                _strike_action(sid, "revoke", reason, f"Apelación del strike #{sid} aceptada.")
            if c2.button("Rechazar apelación", key=f"appeal_reject_{sid}", use_container_width=True):
                _strike_action(sid, "reject-appeal", reason, f"Apelación del strike #{sid} rechazada.")

    # ---------- Strikes de un profesional ----------
    st.markdown("#### Strikes de un profesional")
    uid = st.number_input(
        "Id de la cuenta del profesional (columna «Id» en «Usuarios»)",
        min_value=1, step=1, value=st.session_state.get(STRIKE_ACCOUNT_KEY), key="strike_account_input",
    )
    if not uid:
        st.caption("Escribe el id de la cuenta para ver, agregar o quitar strikes.")
        return

    try:
        account = api_client.get_account(int(uid))
    except api_client.ApiError as error:
        st.error(f"No se pudo cargar la cuenta #{int(uid)}. {error}")
        return
    pid = account.get("professional_profile_id")
    if not pid:
        st.info("Esa cuenta no tiene perfil profesional.")
        return

    try:
        data = api_client.admin_list_strikes(professional_id=pid) or {}
    except api_client.ApiError as error:
        _api_problem(error, "los strikes")
        return

    suspended_until = data.get("suspended_until")
    c1, c2, c3 = st.columns(3)
    c1.metric("Profesional", _full_name(account) or f"#{uid}")
    c2.metric("Strikes vigentes", f"{data.get('active_strikes', 0)} de {data.get('strike_limit', 3)}")
    c3.metric("Suspendido hasta", _fecha(suspended_until)[:16] if suspended_until else "—")
    st.caption("Atiende urgencias: " + ("sí" if data.get("accepts_urgent") else "no"))

    with st.form("add_strike_form", clear_on_submit=True):
        reason = st.text_area("Motivo del strike (obligatorio)", max_chars=MAX_TEXTO, key="add_strike_reason")
        sent = st.form_submit_button("Agregar strike", type="primary")
    if sent:
        if not reason.strip():
            st.warning("Escribe el motivo.")
        else:
            try:
                result = api_client.admin_add_strike(pid, reason)
            except api_client.ApiError as error:
                st.error(f"No se pudo agregar el strike. {error}")
                return
            summary = result.get("summary") or {}
            flash(
                f"Strike agregado. Strikes vigentes: {summary.get('active_strikes', '?')}."
                + (" El profesional quedó suspendido de urgencias por 1 mes." if summary.get("suspended_until") else "")
            )
            st.rerun()

    strikes = data.get("strikes") or []
    if not strikes:
        st.caption("Este profesional no tiene strikes.")
        return
    for strike in strikes:
        sid = strike["id"]
        with st.container(border=True):
            st.markdown(_strike_line(strike))
            st.write(strike.get("reason") or "")
            if strike.get("revoke_reason"):
                st.caption(f"Anulado: {strike['revoke_reason']}")
            if strike.get("status") != "REVOKED":
                with st.expander("Quitar este strike"):
                    reason = st.text_input("Motivo (obligatorio)", max_chars=MAX_TEXTO, key=f"revoke_reason_{sid}")
                    if st.button("Quitar strike", key=f"revoke_strike_{sid}", type="primary"):
                        _strike_action(sid, "revoke", reason, f"Strike #{sid} anulado.")


# ------------------------------------------------------------
# Contenidos del centro profesional (GET/POST/PATCH/DELETE /api/admin/professional-center/content/)
# ------------------------------------------------------------

CONTENT_EDIT_KEY = "_content_editing"
MAX_TITULO_CONTENIDO = 160


def _content_payload(prefix):
    """Datos del formulario de contenido, o None (con el error mostrado) si algo no sirve."""
    title = (st.session_state.get(f"{prefix}_title") or "").strip()
    url = (st.session_state.get(f"{prefix}_url") or "").strip()
    if not title:
        st.error("Escribe el título.")
        return None
    if not url.lower().startswith(("http://", "https://")):
        st.error("El enlace debe empezar con http:// o https://.")
        return None
    module = next(k for k, v in api_client.MODULOS_CONTENIDO.items() if v == st.session_state.get(f"{prefix}_module"))
    return {
        "title": title,
        "description": (st.session_state.get(f"{prefix}_description") or "").strip(),
        "module": module,
        "url": url,
        "is_external": bool(st.session_state.get(f"{prefix}_external")),
        "is_visible": bool(st.session_state.get(f"{prefix}_visible")),
        "order": int(st.session_state.get(f"{prefix}_order") or 0),
    }


def _content_fields(prefix, content=None):
    """Campos del formulario de contenido (vacíos para uno nuevo, con sus valores para editar)."""
    content = content or {}
    modules = list(api_client.MODULOS_CONTENIDO.values())
    current = api_client.MODULOS_CONTENIDO.get(content.get("module"), modules[0])
    st.text_input("Título", value=content.get("title", ""), max_chars=MAX_TITULO_CONTENIDO, key=f"{prefix}_title")
    c1, c2 = st.columns(2)
    c1.selectbox("Módulo", modules, index=modules.index(current), key=f"{prefix}_module")
    c2.number_input("Orden dentro del módulo", min_value=0, max_value=999, step=1,
                    value=int(content.get("order") or 0), key=f"{prefix}_order")
    st.text_input("Enlace", value=content.get("url", ""), placeholder="https://www.youtube.com/watch?v=…",
                  key=f"{prefix}_url")
    st.text_area("Descripción", value=content.get("description", ""), max_chars=MAX_TEXTO, key=f"{prefix}_description")
    c3, c4 = st.columns(2)
    c3.checkbox("Es un sitio externo (YouTube, SII, etc.)", value=bool(content.get("is_external", True)),
                key=f"{prefix}_external")
    c4.checkbox("Visible para los profesionales", value=bool(content.get("is_visible", True)), key=f"{prefix}_visible")


def _content_visibility(cid, title, visible):
    try:
        if visible:
            api_client.admin_update_content(cid, {"is_visible": True})
        else:
            api_client.admin_hide_content(cid)
    except api_client.ApiError as error:
        flash(f"No se pudo actualizar «{title}». {error}", "error")
        return
    flash(f"«{title}» " + ("vuelve a estar visible." if visible else "quedó oculto para los profesionales."))


def _toggle_content_edit(cid):
    st.session_state[CONTENT_EDIT_KEY] = None if st.session_state.get(CONTENT_EDIT_KEY) == cid else cid


def admin_contents(user):
    """Contenidos del Centro de Desarrollo Profesional: agregar, editar, ocultar y volver a publicar."""
    section("Contenidos del centro profesional")
    st.caption(
        "Guías, videos y enlaces que ven los profesionales en «Desarrollo profesional». Ocultar un "
        "contenido no lo borra: deja de mostrarse y se puede volver a publicar. Cada cambio queda en la trazabilidad."
    )

    with st.expander("Agregar contenido", icon=":material/add:"):
        with st.form("content_new_form"):
            _content_fields("content_new")
            created = st.form_submit_button("Agregar contenido", type="primary", key="content_new_send")
        if created:
            payload = _content_payload("content_new")
            if payload:
                try:
                    result = api_client.admin_create_content(payload)
                except api_client.ApiError as error:
                    st.error(f"No se pudo agregar el contenido. {error}")
                else:
                    for field in ("title", "module", "order", "url", "description", "external", "visible"):
                        st.session_state.pop(f"content_new_{field}", None)
                    flash(f"Contenido «{result.get('title', payload['title'])}» agregado.")
                    st.rerun()

    try:
        contents = api_client.admin_list_content()
    except api_client.ApiError as error:
        _api_problem(error, "los contenidos")
        return

    modules = {"Todos los módulos": None, **{v: k for k, v in api_client.MODULOS_CONTENIDO.items()}}
    c1, c2 = st.columns(2)
    module = modules[c1.selectbox("Módulo", list(modules), key="content_module_filter")]
    visibility = c2.selectbox("Visibilidad", ["Todos", "Visibles", "Ocultos"], key="content_visibility_filter")
    shown = [
        c for c in contents
        if (module is None or c.get("module") == module)
        and (visibility == "Todos" or bool(c.get("is_visible", True)) == (visibility == "Visibles"))
    ]
    visible_total = sum(1 for c in contents if c.get("is_visible", True))
    st.caption(f"{_plural(len(contents), 'contenido', 'contenidos')} · {visible_total} visibles · "
               f"{len(contents) - visible_total} ocultos")

    if not shown:
        empty_state("", "No hay contenidos con estos filtros", "Agrega uno o cambia los filtros.")
        return

    editing = st.session_state.get(CONTENT_EDIT_KEY)
    for content in sorted(shown, key=lambda c: (c.get("module", ""), c.get("order", 0), c.get("id", 0))):
        cid = content["id"]
        visible = bool(content.get("is_visible", True))
        with st.container(border=True, key=f"admin_content_{cid}"):
            st.markdown(f"**{escape(content.get('title') or '')}**")
            status_badge("Visible" if visible else "Oculto")
            st.caption(" · ".join(filter(None, [
                api_client.MODULOS_CONTENIDO.get(content.get("module"), content.get("module")),
                f"Orden {content.get('order', 0)}",
                "Sitio externo" if content.get("is_external") else "",
            ])))
            if content.get("description"):
                st.write(content["description"])
            if content.get("url"):
                st.link_button("Abrir enlace", content["url"], icon=":material/open_in_new:")
            actions = st.columns(2)
            actions[0].button("Cerrar edición" if editing == cid else "Editar", key=f"content_edit_{cid}",
                              icon=":material/edit:", on_click=_toggle_content_edit, args=(cid,))
            if visible:
                actions[1].button("Ocultar", key=f"content_hide_{cid}", icon=":material/visibility_off:",
                                  on_click=_content_visibility, args=(cid, content.get("title"), False))
            else:
                actions[1].button("Volver a publicar", key=f"content_show_{cid}", icon=":material/visibility:",
                                  on_click=_content_visibility, args=(cid, content.get("title"), True))
            if editing == cid:
                with st.form(f"content_edit_form_{cid}"):
                    _content_fields(f"content_{cid}", content)
                    saved = st.form_submit_button("Guardar cambios", type="primary", key=f"content_save_{cid}")
                if saved:
                    payload = _content_payload(f"content_{cid}")
                    if payload:
                        try:
                            api_client.admin_update_content(cid, payload)
                        except api_client.ApiError as error:
                            st.error(f"No se pudo guardar. {error}")
                        else:
                            st.session_state[CONTENT_EDIT_KEY] = None
                            flash(f"Contenido «{payload['title']}» actualizado.")
                            st.rerun()


# ------------------------------------------------------------
# Trazabilidad (GET /api/admin/audit-log/)
# ------------------------------------------------------------

AUDIT_PAGE_SIZE = 20


def _reset_audit_page():
    st.session_state["_audit_page"] = 1


def admin_audit(user):
    """Trazabilidad: lo que hicieron los administradores (bitácora del backend), con filtros."""
    section("Trazabilidad")
    st.caption(
        "Registro de las acciones de los administradores: verificaciones, cambios de cuenta, moderación, "
        "reclamos, tickets, strikes, contenidos y cada vez que alguien abre una cédula. No se puede editar ni borrar."
    )

    actions = {"Todas las acciones": None, **{v: k for k, v in api_client.ACCIONES_BITACORA.items()}}
    c1, c2 = st.columns([2, 1])
    action = actions[c1.selectbox("Acción", list(actions), key="audit_action", on_change=_reset_audit_page)]
    account = c2.number_input("ID de cuenta afectada", min_value=0, step=1, value=0, key="audit_user",
                              help="Muestra solo las acciones sobre esa cuenta (0 = todas).", on_change=_reset_audit_page)
    c3, c4 = st.columns(2)
    date_from = c3.date_input("Desde", value=None, format="DD-MM-YYYY", key="audit_from", on_change=_reset_audit_page)
    date_to = c4.date_input("Hasta", value=None, format="DD-MM-YYYY", key="audit_to", on_change=_reset_audit_page)
    if date_from and date_to and date_from > date_to:
        st.warning("La fecha «Desde» es posterior a «Hasta».")
        return

    page = st.session_state.get("_audit_page", 1)
    try:
        data = api_client.admin_audit_log(page, AUDIT_PAGE_SIZE, action=action, user_id=account or None,
                                          date_from=date_from, date_to=date_to)
    except api_client.ApiError as error:
        _api_problem(error, "la trazabilidad")
        return

    entries = data.get("results", [])
    if not entries:
        empty_state("", "Sin registros", "No hay acciones de administradores con estos filtros.")
        return

    st.caption(_plural(data.get("count", len(entries)), "acción registrada", "acciones registradas"))
    rows = [{
        "Fecha": _fecha(entry.get("created_at")),
        "Administrador": entry.get("administrator_name") or entry.get("administrator_email")
        or f"#{entry.get('administrator')}",
        "Acción": api_client.ACCIONES_BITACORA.get(entry.get("action"), entry.get("action")),
        "Sobre": f"{api_client.OBJETOS_BITACORA.get(entry.get('target_type'), entry.get('target_type'))} "
                 f"#{entry.get('target_id')}",
        "Motivo": entry.get("reason") or "",
    } for entry in entries]
    st.dataframe(rows, hide_index=True, use_container_width=True, key="audit_table",
                 column_config={"Motivo": st.column_config.TextColumn(width="large")})
    _pager("_audit_page", page, data.get("count", len(entries)), AUDIT_PAGE_SIZE)
