from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "remove_package",
        "data": {"session_id": "$session_id", "package_name": "$package_name", "package_hash": "$package_hash"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def remove_pkg_command(cli, /, session_id, package_name, package_hash, response):
    cli.succeed(response.content["data"]["msg"])
