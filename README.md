# TrueNas Gotify Adapter

TrueNas does not natively provide a way to send alerts and notifications to a Gotify server. This repo 'abuses' the TrueNas Slack alert integration and provides a fake slack webhook endpoint to forward alerts to a Gotify server.
Note that Slack is not required at all for this integration to work.

## Installation
1. Apps -> Discover Apps -> Custom App
    - Enter an Application Name, e.g. "truenas-gotify"
    - _Image Repository_: ghcr.io/ztube/truenas-gotify-adapter
    - _Image Tag_: main
    - Environment Variables:
        - _Name_: GOTIFY\_URL
        - _Value_: [your gotify url] e.g.https://gotify.example.com/
        - _Name_: GOTIFY\_TOKEN
        - _Value_: [your gotify app token] e.g. cGVla2Fib29v

    - Network Configuration: 
        - Check _"Host Network"_
    - Save

OR

1. Apps -> Discover Apps -> Custom App -> Install via YAML
```yaml
services:
  gotify-truenas-adapter:
    container_name: gotify-truenas-adapter
    image: ghcr.io/ztube/truenas-gotify-adapter:main
    restart: unless-stopped
    environment:
      - GOTIFY_URL=<your gotify url> # e.g. https://gotify.example.com/
      - GOTIFY_TOKEN=<your gotify app token> # e.g. cGVla2Fib29v
    network_mode: host
```

1. System -> Alert Settings -> Add
    - _Type_: Slack
    - _Webhook URL_: http://localhost:31662
    - Click _Send Test Alert_ to test the connection
    - Save

## Development and CI

Pull requests and pushes to `main` run Python linting, syntax checks, and
black-box notification tests. CI also builds the Docker image and runs the same
tests against the container. Images are published only after both jobs pass on
a push to `main`; pull requests do not publish images or need registry secrets.

Run the Python checks locally:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/python -m compileall -q truenas-gotify.py tests
.venv/bin/python -m unittest discover -s tests -v
```

Run the container smoke tests on Linux with Docker:

```sh
docker build -t truenas-gotify-adapter:test .
ADAPTER_IMAGE=truenas-gotify-adapter:test python3 -m unittest discover -s tests -v
```

Tests need port `31662` free. They start a local mock Gotify server and verify
both webhook routes, title/body extraction, the Gotify token header, and
upstream error status propagation. No real credentials or TrueNAS/Gotify
installation are needed. This tests the adapter's HTTP contract, not TrueNAS's
actual Slack integration or Gotify's delivery to clients.
