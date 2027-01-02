from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "disconnect",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def disconnect_command(cli, /, session_id, response):
    del cli.client.sessions[session_id]

    if (cli.active_session == session_id):
        cli.leave_session()
    cli.succeed("ok, session closed")
