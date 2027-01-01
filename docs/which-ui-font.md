---
description: "Which UI text font reads best from a distance: criteria, candidates, measured x-heights, adoption, licences, Nerd Font icons."
created: 2027-01-01
---

# Which UI font

## In short

No measurement picks one font of the eight on card 24: the reader's eyes decide.

- Tallest small letters: Inter, then Noto Sans and Open Sans. Segoe UI is lower (x-height 0.50 of
  the size, against 0.55).
- Hardest to confuse I, l and 1: Atkinson Hyperlegible Next and IBM Plex Sans, then Noto Sans.
- Most used on web pages among them: Roboto, then Open Sans.
- A text font needs no Nerd Font patch on a web page: name a symbol font after it.
- In Herdr that holds for terminals, and by its source not for the text of mod panels.

## Criteria

1. **Small letters that are large.** Legibility of print is a matter of the visual angle of the
   x-height, and reading stays at full speed from about 0.2 degrees up
   ([Legge and Bigelow 2011](https://pmc.ncbi.nlm.nih.gov/articles/PMC3428264/)). At 3 m that is an
   x-height of about 1 cm. At one set size, a font with a taller x-height gets there sooner.
2. **Not condensed.** In a study of words read at a glance, larger and regular-width text was read
   faster than smaller and condensed
   ([NN/g on the MIT AgeLab study](https://www.nngroup.com/articles/glanceable-fonts/)).
3. **I, l, 1 and O, 0 told apart**, which
   [Atkinson Hyperlegible](https://www.brailleinstitute.org/freefont/) was drawn for.
4. **Renders well on Windows.**
   [Hinting](https://learn.microsoft.com/en-us/typography/truetype/hinting) matters at small sizes
   and low resolutions, and less on a dense screen.
5. **Used professionally**, counted where a count exists.
6. **Free to install and to serve from a page**, on Windows, Mac and Ubuntu.

## The eight on the card

x-height and width are shares of the font size, measured from the font files at weight 400. Width is
the average letter of English text: more means shorter lines of words.

| font                           | x-height | width | I and l apart     | hinted | licence | Nerd Fonts patches it |
| ------------------------------ | -------- | ----- | ----------------- | ------ | ------- | --------------------- |
| **Segoe UI**                   | 0.500    | 0.449 | barely            | yes    | Windows | no                    |
| **Atkinson Hyperlegible Next** | 0.496    | 0.447 | yes, and 0 barred | no     | OFL     | its monospace only    |
| **IBM Plex Sans**              | 0.516    | 0.454 | yes               | yes    | OFL     | its monospace only    |
| **Geist**                      | 0.530    | 0.473 | l has a tail      | no     | OFL     | its monospace only    |
| **Inter**                      | 0.546    | 0.480 | barely            | no     | OFL     | no                    |
| **Noto Sans**                  | 0.536    | 0.479 | I has bars        | no     | OFL     | yes                   |
| **Open Sans**                  | 0.535    | 0.474 | barely            | yes    | OFL     | no                    |
| **Roboto**                     | 0.528    | 0.449 | barely            | yes    | OFL     | its monospace only    |

- "Hinted" says whether the file carries TrueType hinting instructions.
- Inter has [a feature that tells the letters apart](https://rsms.me/inter/), off by default and so
  not in the drawing.
- The OFL fonts install on all three systems, and a page can serve them itself. Geist also ships
  inside Herdr.
- Segoe UI is Windows' own
  [interface font since Vista](https://learn.microsoft.com/en-us/typography/font-list/segoe-ui), and
  its files
  [may not be copied to a web server](https://learn.microsoft.com/en-us/typography/fonts/font-faq).
  On Ubuntu a page falls back to another font.

## Who uses them

Each number measures what its line says, and they cannot be added up or compared across lines.

- **Roboto** — declared in the CSS of about 10 percent of web pages, and 9.2 percent of desktop
  Google Fonts requests
  ([HTTP Archive, Web Almanac 2025](https://almanac.httparchive.org/en/2025/fonts)).
- **Open Sans** — declared on 5.0 to 5.6 percent of pages; 3.3 percent of those requests (same
  source).
- **Inter** — declared on 1.4 to 1.5 percent of pages (same source);
  [GNOME's interface font](https://release.gnome.org/48/) and
  [GitLab's](https://design.gitlab.com/product-foundations/type-fundamentals/) are versions of it.
- **Segoe UI** — the primary typeface of
  [Microsoft's Fluent design system](https://fluent2.microsoft.design/typography).
- **IBM Plex Sans** — the typeface of
  [IBM's Carbon design system](https://carbondesignsystem.com/guidelines/typography/overview/).
- **Geist** — [Vercel's](https://vercel.com/font), and Herdr's default.
- **Atkinson Hyperlegible** — the Braille Institute's.
- **Noto Sans** — no count found for its Latin.

## Looked at and left out

- **Source Sans 3** — on the earlier card. x-height 0.486, the lowest measured, though the
  [US government's design system](https://designsystem.digital.gov/components/typography/) uses its
  forerunner.
- **Red Hat Text** (0.488), **Figtree** (0.500), **Lato** (0.506), **Public Sans** (0.517), **Fira
  Sans** (0.527) — no gain over one of the eight.
- **Lexend** — tall and very wide (0.495), so less text on a screen.
- **Verdana** — tall and wide with distinct letters, but Microsoft's: not for a page to serve.
- **San Francisco** — Apple offers it [for Apple platforms](https://developer.apple.com/fonts/).

## Nerd Font icons

The advice was that a text font needs no patch, because a symbol font can stand behind it.

- **A web page: holds, if the symbol font is named.** In Chromium on Windows, icons behind Inter or
  Segoe UI alone were empty boxes, and came through once a font holding them followed in
  `font-family`. The test used an installed Nerd Font as that second font. For a machine without
  one, the page serves
  [Symbols Nerd Font](https://github.com/ryanoasis/nerd-fonts/tree/master/patched-fonts/NerdFontsSymbolsOnly)
  itself.
- **Herdr 0.1.21 terminals: holds.** Herdr ships Symbols Nerd Font and draws terminal icons from it,
  whatever the font (`src/terminal.rs`, `icon_glyph`).
- **Herdr's `ui_font`: does not hold, by its source.** It takes one name and passes no fallback list
  (`src/window.rs`), and Windows' own fallback is not expected to find a font that an app carries.
  An icon in a mod panel's text would be a box. Not seen on screen, and Linux and Mac were not
  checked. No mod installed on the machine checked draws one.
- Of the eight, only Noto Sans comes patched ([nerd-fonts](https://github.com/ryanoasis/nerd-fonts),
  `patched-fonts/`). Patched proportional fonts outside the eight include Ubuntu, Ubuntu Sans, Arimo
  and Overpass.

## How the cards were drawn

The text of one real card in GitHub Dimmed with 1px borders, 360 CSS pixels wide at twice the
density, 17px body, headless Chromium on Windows with grayscale smoothing. Fonts from
[google/fonts](https://github.com/google/fonts), Segoe UI as installed.
