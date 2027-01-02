from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "list_backups",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def list_backups_command(cli, /, session_id, response):
    backups = response.content["data"]["msg"]

    print("\n".join(map(str, backups)) if backups else "no backup.")
