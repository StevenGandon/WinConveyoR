from ...common.terminal import plural
from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "write",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def write_command(cli, /, session_id, response):
    data = response.content["data"]

    cli.succeed(
        f"ok, {plural(data['edited_instance_count'], 'build')}"
        f" of {plural(data['edited_package_count'], 'package')} written"
    )
