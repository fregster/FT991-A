# Saira (SIL Open Font License 1.1)

These are unmodified copies of four static instances of **Saira**. They are vendored so that
generated TFT images (`[[generated]]` records, ADR 0009) build offline and reproducibly.

| file | `fonts.py` name | used for | SHA-256 |
|---|---|---|---|
| `Saira-Italic.ttf` | `saira-italic` | VFO digits | `15d791a2fa34e78359162c064cc8c6a123bed7b3c4f3a9ece5614cb6a776f403` |
| `Saira-Medium.ttf` | `saira-medium` | scale labels and tiles | `ae6f6306d708cffea60df1cf98940ebef1036740d918dc6466d4735048c950d7` |
| `SairaSemiCondensed-Italic.ttf` | `saira-semicondensed-italic` | New-layout VFO-A digits (first choice) | `9810606edfea37a104441f0bb096640c53215d7879135510db7903e4ee29d647` |
| `SairaCondensed-Italic.ttf` | `saira-condensed-italic` | New-layout VFO-A digits (fallback) | `d8e7229bd960c892ca400217a28a10083c5f2cf6e931b6fe85b4355bac05a2b9` |
| `OFL.txt` | | the licence | `f2665d4718b452b3818a877191355ac884a6b9b419d35408fe7ee487e9e8f30f` |

- **Source:** https://github.com/googlefonts/Saira at commit
  `1916f2a575479b626238d9842126e63aa208eebf`. That is the same commit as the upstream
  project, https://github.com/Omnibus-Type/Saira. The files come from `Saira/fonts/ttf/`,
  and the licence is `OFL.txt` at the repository root.
- **Copyright** 2020 The Saira Project Authors. The licence is in `OFL.txt` next to the
  fonts. Saira declares no Reserved Font Name.
- **Pins:** `src/ft991a/fonts.py` pins each font by SHA-256, and a build refuses any other
  file. To add a font or a weight, add the file, its licence, a row here and a pin in
  `fonts.py`, with tests.
- **Release bundles:** a bundle carries each font its products draw with, unmodified, with
  this README and `OFL.txt` next to it (ADR 0010).
- **Built images:** an image built from these fonts holds rendered bitmaps, not Font
  Software. It is never committed, like every other built image.
