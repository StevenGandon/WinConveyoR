def switch_session_command(cli, /, session_id = None):
    if (session_id is None):
        cli.leave_session()
        return
    if (session_id not in cli.client.sessions):
        cli.fail("invalid session, see list_sessions.")
        return
    cli.open_session(session_id)
