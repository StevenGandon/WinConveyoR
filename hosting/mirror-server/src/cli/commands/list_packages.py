from ...common.terminal import plural
from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "list_packages",
        "data": {"session_id": "$session_id"}
    }), default_json_payload_filler,
    [check_response, check_status]
)
def list_packages_command(cli, /, session_id, response):
    packages = response.content["data"]["packages"]

    print("\n".join((*packages, "", f"{plural(len(packages), 'package')}.")) if packages else "no package.")
