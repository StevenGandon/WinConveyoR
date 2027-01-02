from base64 import b64encode
from json import load

from ...common.progress import ProgressLine
from ...network.message_json import JSONMessage
from ..middlewares.check_response import check_response
from ..middlewares.check_status import check_status


def add_pkg_command(cli, /, session_id, package_data, package_archive):
    try:
        with open(package_data) as fp:
            data = load(fp)
    except ValueError as e:
        cli.fail(f"{package_data} is not an infos_ file made by wcrpackager. ({e})")
        return
    with open(package_archive, 'rb') as fp:
        archive = b64encode(fp.read()).decode("utf-8")

    message = JSONMessage(
        {"action": "add_package", "data": {"session_id": session_id, "package_data": data, "package_archive": archive}}
    )
    try:
        with ProgressLine("Sending", cli.style) as progress:
            cli.client.write(message, on_progress=progress)
        response = cli.client.read()
    except ConnectionError:
        cli.fail("server connection close without giving a response.")
        cli.close()
        return

    for check in (check_response, check_status):
        valid, response = check(cli, {}, response)
        if (not valid):
            return
    cli.succeed(response.content["data"]["msg"])
