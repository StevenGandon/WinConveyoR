from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "purge_package",
        "data": {"session_id": "$session_id", "package_name": "$package_name"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def purge_pkg_command(cli, /, session_id, package_name, response):
    cli.succeed(response.content["data"]["msg"])
