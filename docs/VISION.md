# Board recognition

Pipeline: `vision/capture.py` → `board_detect.py` → `squares.py` → `recognizer.py` (+ `templates.py`) → python-chess validation.

1. **Capture**: `mss` grabs the selected region in physical pixels. Electron converts the drawn rectangle from DIPs with `screen.dipToScreenRect`, so display scaling (125 %, 150 %…) is handled.
2. **Detection**: edge-line profiles and a lattice search find the 8×8 grid without assuming a theme, size or scale. Detection is refined at full resolution and verified by the alternating light/dark square pattern. A detection confidence is returned; "no board" is an explicit result.
3. **Squares**: each square is normalized against its own background colour, so light and dark themes, highlights and last-move tints are tolerated. Features: occupancy, foreground mask, piece luminance.
4. **Classification**: occupancy uses an Otsu split across the 64 squares. Piece colour comes from the luminance of the piece pixels. Piece type comes from template matching against:
   - the **generic** bank, silhouettes rendered from chess glyph fonts, which works on common piece sets;
   - a **calibrated** bank captured from your own board in the starting position, for close matching of your theme and piece style.
5. **Orientation**: inferred from where each side's pieces and pawns sit; it can be set manually in Settings, and a calibration profile supplies a default when the inference is weak.
6. **Side to move**: from a last-move highlight (exactly two tinted squares), or from the check rule (the side not to move cannot be in check). In live watch it comes from the move inferred between two positions. Otherwise it is assumed and shown as such, so the user can correct it.
7. **Validation**: python-chess checks the position. Castling rights are inferred only where king and rook stand on their original squares. Impossible positions (wrong king count, pawns on the back rank, the side not to move in check) are reported as `invalid` with reasons.

Each result carries an overall confidence, a per-square confidence and a list of low-confidence squares. Below the threshold (default 75 %, adjustable in Settings), or when invalid, the position opens in the editor for confirmation. Uploaded images always do.

Change detection for live watch compares a small, aspect-preserving signature of the board crop cell by cell, taking the maximum mean difference over an 8×8 grid. A single pawn move therefore registers even on small boards, while animations are ignored until the frame is stable.

The test suite covers synthetic boards in several themes (green, brown, blue, gray, purple), board sizes of 300–520 px embedded in screenshots, flipped orientation, last-move highlights, an unseen font, calibration, and invalid boards. The sample board in the setup wizard is read at about 0.77 confidence in roughly 370 ms.
