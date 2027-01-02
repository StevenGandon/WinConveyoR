def get_permissions_name(session):
    permissions_name = []

    if (session.has_flags(1 << 0)):
        permissions_name.append("Admin")
    if (session.has_flags(1 << 1)):
        permissions_name.append("User")
    return (permissions_name)

def list_sessions_command(cli):
    rows = [
        (
            f"{session_id:x}",
            ", ".join(get_permissions_name(session)),
            "active" if session_id == cli.active_session else "",
        )
        for session_id, session in cli.client.sessions.items()
    ]

    print(cli.style.table(("SESSION", "RIGHTS", ""), rows) if rows else "no session.")
