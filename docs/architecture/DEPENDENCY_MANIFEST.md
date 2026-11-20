# Architecture Pass 10A · Dependency manifest

The verified Python inputs apply to Ubuntu 24.04 x86-64 and CPython 3.12. They produced two byte-identical candidate wheels on the WSL development host. This is an offline Python artifact foundation. Native operating-system and desktop dependency closures remain blockers. [Platform inventory](PLATFORM_INVENTORY.md), [Offline procedure](../operations/OFFLINE_BUILD.md)

## Dependency separation

| Scope | Declaration and consumption |
| --- | --- |
| Runtime | `pyproject.toml` declares Python `>=3.12,<3.13` and `cryptography>=50.0.2`. The reviewed runtime lock pins cryptography 50.0.2 and its CPython dependencies cffi and pycparser. The packaged crypto adapter imports AES-GCM. Checkout provisioning also uses X.509 and key APIs. No Flask, browser, model, desktop or test dependency enters runtime metadata. [Runtime lock](../../requirements/offline/runtime.txt) |
| Build and installation | Setuptools is the existing build backend. The offline build pins pip, setuptools, wheel and packaging and disables build isolation after loading those inputs. Ubuntu's venv bootstrap supplies the same distro pip payload recorded below. [Build lock](../../requirements/offline/build.txt) |
| Test | The project test extra declares pytest. The test lock fixes pytest and its four Linux CPython dependencies. Tests use the locked runtime crypto stack separately. [Test lock](../../requirements/offline/test.txt) |
| Development | A disposable source environment can install the build and test sets. There is no separate required Python editor/lint extra. The Tauri, JS and OS build prerequisites belong to the independent desktop graph. Existing example and legacy tools have no dependency claim on the candidate. |

## Exact wheel inputs

The hash attribute in the linked locks is authoritative for copying and verifying each wheel. For cached files, the cache key identifies the local pip HTTP response body. Its retained response metadata identified the PyPI project, version and wheel type. The verification reused those bytes and did not fetch artifacts or independently establish upstream signatures. The Ubuntu pip wheel came from the installed distro package.

| Filename | SHA-256 | Source on the development host |
| --- | --- | --- |
| `pip-24.0-py3-none-any.whl` | `e995a37590643450898cfa5bd5113831a547506cd545c335a409339d0c1e87ab` | Ubuntu `python3-pip-whl` `24.0+dfsg-1ubuntu1.3`, `/usr/share/python-wheels/` |
| `setuptools-84.2.1-py3-none-any.whl` | `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2` | PyPI cached response `6f58315105f89fee1362c31502969537488db877c79a9478a63bd668` |
| `wheel-0.48.0-py3-none-any.whl` | `3217dcc807155e45db462d7ef2431f5ddda0d7273b700d05a67b271ceb1287ab` | PyPI cached response `d8cd8c62e690ab29b773948431329e5f9e2455966700cac81c8b0ff3` |
| `packaging-26.3-py3-none-any.whl` | `d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c` | PyPI cached response `b11909f451f61fb29636217082b1c638b177c59eac335e0200a136e6` |
| `cryptography-50.0.2-cp311-abi3-manylinux_2_34_x86_64.whl` | `9dab55f57c74c3cad24c323bacbbd04be4705ba6eb0d92e920b1fc4837ed5079` | PyPI cached response `0479ce859c7c6e6995bb29588985f020b02188d79a9e0a811760e423` |
| `cffi-2.1.1-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl` | `c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf` | PyPI cached response `d1d70e19c64596a9968ee2a810a42c02f22d841a008ee76f9709094f` |
| `pycparser-3.12-py3-none-any.whl` | `a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e` | PyPI cached response `b4dc47ae9d349a950bbc69678b6f001f8a20486e60aee5a2e1823fed` |
| `pytest-9.2.0-py3-none-any.whl` | `07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588` | PyPI cached response `25603daf65c6bff9032b0bd6188db919b28c8f70c749b7077d1e2521` |
| `iniconfig-2.3.1-py3-none-any.whl` | `9121e2c1fdb355232495be3194c8dfe87ccc2d5dee45947b78e68f499790d7a7` | PyPI cached response `b8e6d5935f9ced55635d32bdf46f328b37f77b0474abe35d0a0dbc83` |
| `pluggy-1.7.0-py3-none-any.whl` | `7dd7b0d8832ba3cb632c306926ded123429211b83641b35dc5c41ad2d34f9bec` | PyPI cached response `a72cce8e1aca1480f778f44ec8ebe2335486756b4169be34aed313c0` |
| `pygments-2.21.0-py3-none-any.whl` | `2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9` | PyPI cached response `004f51e4cdaa64d7951a6294c47f410a2290cde6415bd52c394181fd` |

## Native contract and open inputs

| Boundary | Observed Ubuntu package versions or required native artifact |
| --- | --- |
| CPython and venv | Observed `python3.12` and `python3.12-venv` `3.12.3-1ubuntu0.15`. Require shipped CPython standard modules including SSL, SQLite, ctypes and pwd. The observed executable uses glibc loader, libc/libm, zlib and Expat. Ubuntu's interpreter and standard-library packages supply their own OS dependency closure. Observed `libc6` `2.39-0ubuntu8.8`, `zlib1g` `1:1.3.dfsg-3.1ubuntu2.1`, `libexpat1` `2.6.1-2ubuntu0.4`. |
| TLS, SQLite and ctypes | `_ssl` uses `libssl.so.3` and `libcrypto.so.3` from `libssl3t64` `3.0.13-0ubuntu3.12`. `_sqlite3` uses `libsqlite3.so.0` from `libsqlite3-0` `3.45.1-1ubuntu2.7`. `_ctypes` uses `libffi.so.8` from `libffi8` `3.4.6-1build1`. |
| Crypto wheels | The inspected cryptography extension uses `libgcc_s.so.1` from `libgcc-s1` `14.2.0-4ubuntu2~24.04.1` and glibc. Its bundled OpenSSL is separate from Python TLS. The cffi extension links libc and libpthread from the glibc stack. Source builds and their headers and toolchains are outside the selected Python route. |
| Native authentication | `libpam0g` provides `libpam.so.0` and `libpam_misc.so.0`, with PAM modules and the selected native service policy. Observed PAM packages are `1.5.3-5ubuntu5.6`. Loader closure includes `libaudit1` `1:3.1.2-2.1build1.1` and `libcap-ng0` `0.8.4-2build2`. The selected native PAM configuration still needs its exact module dependency closure and owner verification. |
| Native OS and desktop blockers | Installed Ubuntu packages are observed inputs. The inspected apt cache contains a partial set with older versions of some dependencies. An exact signed Ubuntu image and package snapshot or mirror manifest with hashes has not been supplied. Missing Rust/Cargo toolchain artifacts, vendored Rust dependencies, npm locks/cache and WebKitGTK and other native development packages prevent an offline Tauri build. The final native bundle dependency graph and exact package versions await approved qualification. |

The observed native versions describe the development host. No native package was downloaded or installed, and the Python wheel verification does not substitute for a pinned native OS input manifest. [Desktop source and platform prerequisites](PLATFORM_INVENTORY.md#tauri-prerequisite-and-configuration-audit)
