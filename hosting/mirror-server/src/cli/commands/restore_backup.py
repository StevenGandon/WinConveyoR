from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "restore_backup",
        "data": {"session_id": "$session_id", "backup_name": "$backup_name"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def restore_backup_command(cli, /, session_id, backup_name, response):
    cli.succeed(response.content["data"]["msg"])
