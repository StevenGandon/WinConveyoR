from ...network.message_json import JSONMessage
from ...network.session import Session
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "connect",
        "data": {"password": "$password"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def connect_command(cli, /, password, response):
    if ("session_id" not in response.content["data"]):
        cli.fail("missing session_id in response.")
        return

    session = response.content["data"]["session_id"]
    cli.client.sessions[session] = Session(cli.client, session_id=session)
    cli.client.sessions[session].set_flags(1 << 0)
    cli.client.sessions[session].set_flags(1 << 1)
    cli.open_session(session)
    cli.succeed("ok, session opened as administrator")
