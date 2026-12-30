# Brand

`icon.png` (256x256) and `icon@2x.png` (512x512) are an original, generic
design made for this project: a dual monitor showing a waveform on one screen
and a red tally border on the other. It is not the Blackmagic Design logo. The
Blackmagic Design, SmartView and SmartScope names and marks belong to
Blackmagic Design; this project is not affiliated with or endorsed by
Blackmagic Design.

The copies Home Assistant actually reads live in
`custom_components/blackmagic_smartview/brand/`. This folder holds the same
files as source material for anyone forking the project.

Home Assistant 2026.3 and newer serve brand images from that folder, and local
files take priority over the central brands CDN. Nothing needs to be
configured. To use different artwork on your own installation, replace the
files in `custom_components/blackmagic_smartview/brand/` with your own PNGs and
restart Home Assistant.

| File | Size | Required |
| --- | --- | --- |
| `icon.png` | 256 x 256 | yes |
| `icon@2x.png` | 512 x 512 | no |
| `logo.png` | shortest side 128 to 256 pixels | no |
| `logo@2x.png` | shortest side 256 to 512 pixels | no |

Requirements, following the Home Assistant brands image specification:

- PNG only. Home Assistant serves these files from disk, so a link to an image
  elsewhere on the web cannot be used.
- Only the files above and their `dark_` variants (for a dark background) may
  be in that folder. Anything else, a readme included, is reported by
  Home Assistant's checks and refused by the HACS store.
- The icon must be square. Leave out the logo files and the icon is used as
  the logo as well; an `@2x` file needs its normal size file next to it.
- Transparency is preferred, and the image should be trimmed so there is no
  empty space around the subject.
- Do not use Home Assistant branded images here.

Whether you may use a manufacturer's mark is between you and that manufacturer.
