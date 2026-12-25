# Third-party licences

Versions are those pinned in `requirements.txt` (runtime) and `requirements-dev.txt` (development and test only; not needed to run the app). Licence data is read from each package's installed metadata. Full licence texts ship inside each package's `*.dist-info` folder and are available at the listed source.

## Vendored files

| File | Version | Licence | Source |
|---|---|---|---|
| `frontend/vendor/chart.umd.js` | Chart.js 4.4.7 | MIT (header retained in file) | https://www.chartjs.org |
| `backend/app/assets/fonts/DejaVuSans.ttf`, `DejaVuSans-Bold.ttf` | DejaVu Fonts 2.37 | Bitstream Vera licence / public domain changes (full text: `backend/app/assets/fonts/LICENSE-DejaVu.txt`) | https://github.com/dejavu-fonts/dejavu-fonts/releases/tag/version_2_37 |

## Runtime dependencies

| Package | Version | Licence | Source |
|---|---|---|---|
| alembic | 1.20.1 | MIT | https://alembic.sqlalchemy.org |
| annotated-doc | 0.0.5 | MIT | https://github.com/fastapi/annotated-doc |
| annotated-types | 0.8.0 | MIT | https://github.com/annotated-types/annotated-types |
| anyio | 4.15.1 | MIT | https://github.com/agronholm/anyio |
| argon2-cffi | 25.1.0 | MIT | https://pypi.org/project/argon2-cffi/ |
| argon2-cffi-bindings | 26.1.0 | MIT | https://pypi.org/project/argon2-cffi-bindings/ |
| certifi | 2026.10.23 | MPL-2.0 | https://github.com/certifi/python-certifi |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| click | 8.5.0 | BSD-3-Clause | https://github.com/pallets/click/ |
| cryptography | 50.0.2 | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography |
| defusedxml | 0.7.1 | PSFL | https://github.com/tiran/defusedxml |
| et-xmlfile | 2.0.0 | MIT | https://foss.heptapod.net/openpyxl/et_xmlfile |
| fastapi | 0.162.0 | MIT | https://github.com/fastapi/fastapi |
| fonttools | 4.68.0 | MIT | http://github.com/fonttools/fonttools |
| fpdf2 | 2.8.9 | LGPL-3.0-only | https://py-pdf.github.io/fpdf2/ |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| httpcore | 1.0.9 | BSD-3-Clause | https://www.encode.io/httpcore/ |
| httpx | 0.28.1 | BSD-3-Clause | https://github.com/encode/httpx |
| idna | 3.20 | BSD-3-Clause | https://github.com/kjd/idna |
| mako | 1.4.3 | MIT | https://www.makotemplates.org/ |
| markupsafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| openpyxl | 3.1.5 | MIT | https://openpyxl.readthedocs.io |
| opentelemetry-api | 1.45.1 | Apache-2.0 | https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api |
| pillow | 13.0.0 | MIT-CMU | https://python-pillow.org |
| pycparser | 3.12 | BSD-3-Clause | https://github.com/eliben/pycparser |
| pydantic | 2.14.1 | MIT | https://github.com/pydantic/pydantic |
| pydantic-core | 2.50.1 | MIT | https://github.com/pydantic/pydantic |
| pydantic-settings | 2.16.2 | MIT | https://github.com/pydantic/pydantic-settings |
| pyjwt | 2.15.1 | MIT | https://github.com/jpadilla/pyjwt |
| python-dotenv | 1.2.4 | BSD-3-Clause | https://github.com/theskumar/python-dotenv |
| sqlalchemy | 2.1.6 | MIT | https://www.sqlalchemy.org |
| starlette | 1.10.0 | BSD-3-Clause | https://github.com/Kludex/starlette |
| typing-extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| typing-inspection | 0.4.4 | MIT | https://github.com/pydantic/typing-inspection |
| tzdata | 2026.6 | Apache-2.0 | https://github.com/python/tzdata |
| uvicorn | 0.54.0 | BSD-3-Clause | https://uvicorn.dev/ |

Notes:
- **fpdf2 (LGPL-3.0-only)** is used unmodified as a separately installed library; it is not copied into this repository. Keep it replaceable (do not bundle it into a frozen executable) to stay within the LGPL.
- **certifi (MPL-2.0)** is used unmodified.
- **pillow (MIT-CMU)** is a dependency of fpdf2.
- **cryptography** is dual licensed (Apache-2.0 or BSD-3-Clause); the project uses it under either.

## Development and test dependencies

| Package | Version | Licence | Source |
|---|---|---|---|
| boolean-py | 5.0 | BSD-2-Clause | https://github.com/bastikr/boolean.py |
| build | 1.6.1 | MIT | https://build.pypa.io |
| cachecontrol | 0.14.4 | Apache-2.0 | https://pypi.org/project/CacheControl/ |
| charset-normalizer | 3.5.2 | MIT | https://pypi.org/project/charset-normalizer/ |
| colorama | 0.4.6 | BSD License | https://github.com/tartley/colorama |
| cyclonedx-python-lib | 11.12.0 | Apache-2.0 | https://github.com/CycloneDX/cyclonedx-python-lib/#readme |
| filelock | 4.2.4 | MIT | https://github.com/tox-dev/py-filelock |
| iniconfig | 2.3.1 | MIT | https://github.com/pytest-dev/iniconfig |
| license-expression | 30.4.4 | Apache-2.0 | https://github.com/aboutcode-org/license-expression |
| markdown-it-py | 4.2.0 | MIT License | https://github.com/executablebooks/markdown-it-py |
| mdurl | 0.1.2 | MIT License | https://github.com/executablebooks/mdurl |
| msgpack | 1.2.4 | Apache-2.0 | https://msgpack.org/ |
| packageurl-python | 0.17.6 | MIT | https://github.com/package-url/packageurl-python |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pip | 26.2.2 | MIT | https://pip.pypa.io/ |
| pip-api | 0.0.35 | Apache Software License | https://pypi.org/project/pip-api/ |
| pip-audit | 2.10.1 | Apache Software License | https://pypi.org/project/pip-audit/ |
| pip-requirements-parser | 32.0.1 | MIT | https://github.com/nexB/pip-requirements-parser |
| pip-tools | 7.6.2 | BSD-3-Clause | https://github.com/jazzband/pip-tools/ |
| platformdirs | 4.13.7 | MIT | https://github.com/tox-dev/platformdirs |
| pluggy | 1.7.0 | MIT | https://github.com/pytest-dev/pluggy |
| py-serializable | 2.1.0 | Apache-2.0 | https://github.com/madpah/serializable#readme |
| pygments | 2.21.0 | BSD-2-Clause | https://pygments.org |
| pyparsing | 3.3.3 | MIT | https://github.com/pyparsing/pyparsing/ |
| pyproject-hooks | 1.3.3 | MIT | https://github.com/pypa/pyproject-hooks |
| pytest | 9.2.0 | MIT | https://docs.pytest.org/en/latest/ |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich |
| setuptools | 84.2.1 | MIT | https://github.com/pypa/setuptools |
| sortedcontainers | 2.4.0 | Apache 2.0 | http://www.grantjenks.com/docs/sortedcontainers/ |
| tomli | 2.5.0 | MIT | https://github.com/hukkin/tomli |
| tomli-w | 1.2.0 | MIT License | https://github.com/hukkin/tomli-w |
| urllib3 | 2.8.0 | MIT | https://pypi.org/project/urllib3/ |
| wheel | 0.48.0 | MIT | https://github.com/pypa/wheel |
