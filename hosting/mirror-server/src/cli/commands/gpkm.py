from json import loads

from ...network.message_json import JSONMessage
from ..middlewares.check_refused import check_refused
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "get_package_metadata",
        "data": {"session_id": "$session_id", "package_name": "$package_name", "location_hash": "$location_hash"}
    }), default_json_payload_filler,
    [check_refused]
)
def gpkm_command(cli, /, session_id, package_name, location_hash, response):
    print(
        cli.style.fields(
            (name, ", ".join(value) if isinstance(value, list) else value)
            for name, value in loads(response.content).items()
        )
    )
