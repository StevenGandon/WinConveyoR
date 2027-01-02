from json import loads

from ...network.message_json import JSONMessage
from .check_status import check_status


def check_refused(cli, args, response):
    """For the commands answered by raw text: only a refusal is a message with a code."""
    try:
        content = loads(response.content)
    except ValueError:
        return (True, response)
    if (isinstance(content, dict) and "code" in content and "action" in content):
        return (check_status(cli, args, JSONMessage(content)))
    return (True, response)
