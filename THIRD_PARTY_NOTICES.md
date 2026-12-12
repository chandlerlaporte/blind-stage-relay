# Third-party notices

ChessVision AI's own source code is released under the MIT License (see `LICENSE`).
The Windows installer also contains the third-party components below, each under its own license.

## Licensing of the distributed application

- **Stockfish** runs as a separate program. ChessVision starts it as a child process and talks to it over the UCI text protocol. It is shipped unmodified, together with its license.
- **python-chess** is licensed under the GNU GPL v3 and is imported by the ChessVision backend. The backend as distributed in the installer is therefore a combined work, and it is distributed under the terms of the GNU GPL v3. ChessVision's own code is MIT-licensed, which is GPL-compatible. The complete corresponding source code is the ChessVision source repository together with the upstream sources linked below.

## Components

| Component | Version | License | Source |
|---|---|---|---|
| Stockfish | 18 (`sf_18`) | GNU GPL v3 | https://github.com/official-stockfish/Stockfish/tree/sf_18 |
| python-chess | 1.11.2 | GNU GPL v3 | https://github.com/niklasf/python-chess |
| CPython (Windows, NuGet `python`) | 3.13.17 | PSF License | https://www.python.org/ |
| OpenCV (`opencv-python-headless`) | 5.1.0.95 | Apache 2.0 | https://github.com/opencv/opencv-python |
| NumPy | 2.5.5 | BSD 3-Clause | https://numpy.org/ |
| FastAPI | 0.168.0 | MIT | https://github.com/fastapi/fastapi |
| Starlette | (FastAPI dependency) | BSD 3-Clause | https://github.com/encode/starlette |
| Uvicorn | 0.56.0 | BSD 3-Clause | https://github.com/encode/uvicorn |
| httptools | 0.9.0 | MIT | https://github.com/MagicStack/httptools |
| websockets | 17.4 | BSD 3-Clause | https://github.com/python-websockets/websockets |
| Pydantic / pydantic-core | 2.14.4 | MIT | https://github.com/pydantic/pydantic |
| Anthropic Python SDK | 2.20.0 | MIT | https://github.com/anthropics/anthropic-sdk-python |
| httpx, httpcore, anyio, sniffio, h11, idna, certifi, distro, jiter, typing-extensions | (SDK dependencies) | BSD / MIT / Apache 2.0 / MPL 2.0 (certifi) / PSF | see each package's metadata in `resources/python/Lib/site-packages/*.dist-info` |
| python-mss | 10.2.0 | MIT | https://github.com/BoboTiG/python-mss |
| Pillow | 13.0.0 | MIT-CMU (HPND) | https://github.com/python-pillow/Pillow |
| colorama | 0.4.6 | BSD 3-Clause | https://github.com/tartley/colorama |
| Electron (incl. Chromium, Node.js) | 45.7.0 | MIT; Chromium: BSD and others (see `LICENSES.chromium.html` in the install folder) | https://github.com/electron/electron |
| React, React DOM | 19.3 | MIT | https://github.com/facebook/react |
| lucide-react | 1.90 | ISC | https://github.com/lucide-icons/lucide |
| zod | 4.6 | MIT | https://github.com/colinhacks/zod |
| Tailwind CSS (build-time) | 4.3 | MIT | https://github.com/tailwindlabs/tailwindcss |
| Lichess chess-openings (opening names and lines) | 2026 snapshot | CC0 1.0 (public domain) | https://github.com/lichess-org/chess-openings |
| DejaVu Sans (piece glyphs) | 2.37 | Bitstream Vera / Arev font license (`resources/assets/fonts/DejaVu-LICENSE.txt`) | https://dejavu-fonts.github.io/ |

The full license texts are included with each Python package (its `*.dist-info/LICENSE*` file). The Stockfish license is in `resources/stockfish/COPYING.txt`.

## Stockfish

Stockfish is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY. The binary bundled here is the unmodified official release build `stockfish-windows-x86-64-avx2.exe` from https://github.com/official-stockfish/Stockfish/releases/tag/sf_18. Its exact corresponding source code is the `sf_18` tag of that repository. ChessVision AI is not affiliated with the Stockfish project.

## Trademarks

Chess.com and Lichess are trademarks of their respective owners. ChessVision AI is not affiliated with, endorsed by, or connected to them. ChessVision AI does not interact with their websites or services: it reads only pixels from a screen region that you select. Claude and Anthropic are trademarks of Anthropic PBC.
