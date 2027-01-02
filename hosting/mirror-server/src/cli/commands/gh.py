from ...network.message_json import JSONMessage
from ..middlewares.check_refused import check_refused
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "get_hash",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_refused]
)
def gh_command(cli, /, session_id, response):
    print(response.content)
