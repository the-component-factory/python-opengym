# Python: openGym

[![GitHub Release][releases-shield]][releases]
[![Python Versions][python-versions-shield]][pypi]
![Project Stage][project-stage-shield]
![Project Maintenance][maintenance-shield]
[![License][license-shield]](LICENSE.md)

[![Build Status][build-shield]][build]
[![Code Coverage][codecov-shield]][codecov]

Asynchronous Python client for [openGym](https://github.com/DuarteSantos8/openGym), the self-hosted gym and body-weight tracker.

## About

This package reads a profile from an openGym server with a scoped API token. It gives the body weight, the goal weight and the finished workouts. It can also log a weigh-in.

Make a token in openGym under **Settings → Integrations → API tokens**. Give it **See** for the categories you want to read. The server must run with API tokens on, which is the default.

A weigh-in follows the rules of the openGym app: a day holds several readings, a reading at the same time on the same day is corrected, and the day's value follows the "Daily value" setting of the profile. The client writes only the weigh-ins, over the revision it read, and retries once when another device wrote in between.

## Installation

```bash
pip install aioopengym
```

## Usage

```python
import asyncio
from datetime import datetime

from aioopengym import OpenGymClient


async def main() -> None:
    async with OpenGymClient("https://gym.example.com", "ogt_...") as client:
        info = await client.get_token_info()
        print(info.user.name, info.token.scopes)

        response = await client.get_profile()
        if response.state is not None:
            print(response.state.latest_weight())
            print(response.state.last_workout())
            print(response.state.workout_count(7))

        # Needs "Change directly" for body weight. The weight is in the
        # unit of the profile, the moment in local time with a time zone.
        await client.add_weight(80.4, datetime.now().astimezone())


asyncio.run(main())
```

## Changelog & Releases

This repository keeps a change log using [GitHub's releases][releases]
functionality. The format of the log is based on
[Keep a Changelog][keepchangelog].

Releases are based on [Semantic Versioning][semver], and use the format
of `MAJOR.MINOR.PATCH`. In a nutshell, the version will be incremented
based on the following:

- `MAJOR`: Incompatible or major changes.
- `MINOR`: Backwards-compatible new features and enhancements.
- `PATCH`: Backwards-compatible bugfixes and package updates.

## Contributing

This is an active open-source project. We are always open to people who want to
use the code or contribute to it.

We've set up a separate document for our
[contribution guidelines](.github/CONTRIBUTING.md).

Thank you for being involved! :heart_eyes:

## Setting up development environment

This Python project is fully managed using the [uv][uv] dependency manager. But also relies on the use of NodeJS for certain checks during development.

You need at least:

- Python 3.13+
- [uv][uv-install]
- NodeJS 12+ (including NPM)

To install all packages, including all development requirements:

```bash
npm install
uv sync --all-groups
```

As this repository uses the [prek][prek] framework, all changes
are linted and tested with each commit. You can run all checks and tests
manually, using the following command:

```bash
uv run prek run --all-files
```

To run just the Python tests:

```bash
uv run pytest
```

## Authors & contributors

The content is by [Joost Lekkerkerker][joostlek].

For a full list of all authors and contributors,
check [the contributor's page][contributors].

## License

MIT License

Copyright (c) 2026 Joost Lekkerkerker

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

[build-shield]: https://github.com/the-component-factory/python-opengym/actions/workflows/tests.yaml/badge.svg
[build]: https://github.com/the-component-factory/python-opengym/actions
[codecov-shield]: https://codecov.io/gh/the-component-factory/python-opengym/branch/master/graph/badge.svg
[codecov]: https://codecov.io/gh/the-component-factory/python-opengym
[commits-shield]: https://img.shields.io/github/commit-activity/y/the-component-factory/python-opengym.svg
[commits]: https://github.com/the-component-factory/python-opengym/commits/master
[contributors]: https://github.com/the-component-factory/python-opengym/graphs/contributors
[joostlek]: https://github.com/joostlek
[keepchangelog]: http://keepachangelog.com/en/1.0.0/
[license-shield]: https://img.shields.io/github/license/the-component-factory/python-opengym.svg
[maintenance-shield]: https://img.shields.io/maintenance/yes/2026.svg
[poetry-install]: https://python-poetry.org/docs/#installation
[poetry]: https://python-poetry.org
[prek]: https://prek.j178.dev/
[uv]: https://docs.astral.sh/uv/
[uv-install]: https://docs.astral.sh/uv/getting-started/installation/
[project-stage-shield]: https://img.shields.io/badge/project%20stage-experimental-yellow.svg
[python-versions-shield]: https://img.shields.io/pypi/pyversions/aioopengym
[releases-shield]: https://img.shields.io/github/release/the-component-factory/python-opengym.svg
[releases]: https://github.com/the-component-factory/python-opengym/releases
[semver]: http://semver.org/spec/v2.0.0.html
[pypi]: https://pypi.org/project/aioopengym/
