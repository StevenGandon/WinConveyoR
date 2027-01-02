def check_status(cli, args, response):
    if (response.content["code"] != 0):
        cli.fail(f"command failed: {response.content['data'].get('msg', 'unknown_error').replace('_', ' ')}")
        return (False, response)
    return (True, response)
