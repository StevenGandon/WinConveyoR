from ...network.message_json import JSONMessage
from ..middlewares.check_refused import check_refused
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "get_listing",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_refused]
)
def gl_command(cli, /, session_id, response):
    rows = [line.split() for line in response.content.splitlines() if line]

    print(cli.style.table(("NAME", "LATEST", "CHECKSUM"), rows) if rows else "no package.")
