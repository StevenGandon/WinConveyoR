from ...network.message_json import JSONMessage
from ..middlewares.check_refused import check_refused
from ..network_command_wrapper import default_json_payload_filler, network_command


@network_command(
    JSONMessage({
        "action": "get_package_listing",
        "data": {"session_id": "$session_id", "package_name": "$package_name"}
    }), default_json_payload_filler,
    [check_refused]
)
def gpkl_command(cli, /, session_id, package_name, response):
    rows = [line.split() for line in response.content.splitlines() if line]

    print(cli.style.table(("VERSION", "ARCHITECTURE", "MACHINE", "HASH"), rows) if rows else "no build.")
