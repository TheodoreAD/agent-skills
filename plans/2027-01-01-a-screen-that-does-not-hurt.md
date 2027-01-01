---
status: blocked on decisions 23 and 24
updated: 2027-01-01
---

# A screen that does not hurt

## Context

The user has migraines. White text, above all bold white, makes their eyes uncomfortable; the boxes
around Crowley's cards pull the eye more than what is in them. Dark ground stays. Wanted: a tried
dark theme rather than an invented one, the best readable UI font, and the TV (Samsung QN90B 55
inch, QE55QN90BATXXH) set so that it adds no glare. Cascadia Code Nerd Font stays wherever text is
monospace; the terminal font is not up for research.

### Words

- **Brightness** is how much light leaves the screen; **contrast** is how far apart text and ground
  are. Both are at work here.
- **Halation** is light text seeming to glow or bleed into a dark ground. Bold text has more lit
  pixels, so it does more of it.
- **Lc** is the contrast number of APCA, which follows how light and dark are seen. **WCAG** is the
  older ratio, which APCA's authors say overstates contrast for dark colours.

## What the sources say

- APCA:
  [Lc 90 preferred and Lc 75 the minimum for body text](https://git.apcacontrast.com/documentation/APCA_in_a_Nutshell);
  Lc 90 is also its suggested maximum for very large bold text and large areas of colour, and the
  [dark mode maximum is marked preliminary](https://git.apcacontrast.com/documentation/APCAeasyIntro.html).
- APCA:
  [WCAG 2 far overstates contrast for dark colours](https://github.com/Myndex/SAPC-APCA/blob/master/documentation/WhyAPCA.md).
- Nielsen Norman Group, [a review of others' studies](https://www.nngroup.com/articles/dark-mode/):
  people with normal vision perform better in light mode; one study found no difference in fatigue;
  some people with cloudy eyes do better in dark. It is not about migraine.
- Nothing read here tests a dark theme against migraine. Nothing below is medical advice.

## Measured on Crowley

Lc against the page ground, computed with the APCA-W3 0.1.9 formula.

| theme                 | ground  | body    | bold | quiet   | border  | accent  | body Lc | quiet Lc | licence |
| --------------------- | ------- | ------- | ---- | ------- | ------- | ------- | ------- | -------- | ------- |
| **Crowley now**       | #101116 | #eceae2 | same | #adb0bb | #3a3d49 | #7cc4ff | 94      | 59       | own     |
| **GitHub Dimmed**     | #212830 | #d1d7e0 | same | #b7bdc8 | #3d444d | #6cb6ff | 79      | 63       | MIT     |
| **Everforest soft**   | #333c43 | #d3c6aa | same | #9da9a0 | #4d5960 | #7fbbb3 | 65      | 46       | MIT     |
| **Catppuccin Frappé** | #303446 | #c6d0f5 | same | #a5adce | #51576d | #8caaee | 72      | 52       | MIT     |

- For scale: pure white on today's ground is Lc 107.
- Sources of the values: [primer/primitives](https://github.com/primer/primitives),
  [everforest](https://github.com/sainnhe/everforest),
  [catppuccin/palette](https://github.com/catppuccin/palette), all cloned into the research library.
  Dimmed's quiet text is its own neutral step 10, one lighter than its default muted #9198a1 (Lc 43,
  too faint).
- Looked at and not drawn: [Rosé Pine Moon](https://github.com/rose-pine/palette) (#232136, text
  #e0def4, MIT; brighter text than Dimmed) and
  [Gruvbox Material soft](https://github.com/sainnhe/gruvbox-material) (#32302f, text #d4be98, MIT;
  close to Everforest).
- Everforest soft and Frappé fall under APCA's Lc 75 for body text. Dimmed is the recommendation.
- The themed drawings also thin every border from 2px to 1px and drop the coloured frame around the
  row that is open. That, more than the colour, is what quiets the boxes.

## Fonts

| font                           | why                                                                                               | licence | get it                                       |
| ------------------------------ | ------------------------------------------------------------------------------------------------- | ------- | -------------------------------------------- |
| **Segoe UI**                   | what Crowley uses now on Windows                                                                  | Windows | installed                                    |
| **Atkinson Hyperlegible Next** | [made by the Braille Institute to tell letters apart](https://www.brailleinstitute.org/freefont/) | OFL 1.1 | google/fonts, `ofl/atkinsonhyperlegiblenext` |
| **Inter**                      | large x-height, drawn for screens                                                                 | OFL 1.1 | google/fonts, `ofl/inter`                    |
| **Source Sans 3**              | narrower, calm strokes                                                                            | OFL 1.1 | google/fonts, `ofl/sourcesans3`              |

- The notes on Inter and Source Sans 3 are general knowledge, not from a source read here. Their
  files and OFL texts are in the research library, under `assets/google-fonts--*`.
- No study was found that compares these at a distance. The user's eyes decide; Atkinson is the
  recommendation, since telling letters apart at a distance is what it was drawn for.
- A web page can use any of them: installed on the computer, or served by the page itself. Herdr's
  `ui_font` takes any installed font (Geist ships and is the default).

## Herdr and the Claude Code window

Told by the herdr-tsukimori session on 2027-01-01, from the app's manual and a demo window.

- Look lives in `~/.config/herdr-app/settings.json`, a layout's root node and `themes/<name>.json`
  (background, foreground, selection, cursor, 16 ANSI colours, and named UI colours incl. `border`).
- **Bold is not brighter there**: same colour, only heavier. Claude Code's bold looks strong because
  it is weight 700 against a body of 300. `font_weight_bold: 500` softens it clearly.
  `~/.claude/settings.json` needs no change.
- The terminal font is already CaskaydiaCove Nerd Font Mono; it stays.
- The mods already changed (told by the same session): a type scale of 11, 12.5 and 14 px, and
  timeline card text at 80% of the theme's foreground. A theme with a softer foreground stacks on
  that 80%, so look at the timeline again when the theme is applied, and drop the 80% if it is then
  too faint.

## The screen

Samsung's e-Manual for this model
([PDF](https://downloadcenter.samsung.com/content/UM/202404/20240424184404691/BN81-22795C-670_EM_OSNDVBEUB_EU_ENG_240419.0.pdf),
in the research library from an archived copy). The TV did not answer on the network, so nothing was
read from it. The PC sent 3840x2160 at 30 Hz.

Paths start at Menu > Settings > All Settings.

| setting                                          | path                                          | set to                                          |
| ------------------------------------------------ | --------------------------------------------- | ----------------------------------------------- |
| **Contrast Enhancer**                            | Picture > Expert Settings                     | off (done by the user)                          |
| **Local Dimming**                                | Picture > Expert Settings                     | Standard (the user found Low unpleasant)        |
| **Brightness**                                   | Picture > Expert Settings                     | 15 of 50 now; keep what is comfortable          |
| **Contrast**                                     | Picture > Expert Settings                     | 40 to 45, from 50: 50 is the largest difference |
| **Sharpness**                                    | Picture > Expert Settings                     | low, so letters get no bright outline           |
| **Colour Tone**                                  | Picture > Expert Settings                     | a warm one                                      |
| **Peak Brightness**                              | Picture > Expert Settings                     | off, if shown                                   |
| **HDMI Black Level**                             | Connection > External Device Manager          | try if the picture stays milky                  |
| **Input Signal Plus**                            | Connection > External Device Manager          | on, once the HDMI path allows it                |
| **Adaptive Picture**                             | General & Privacy > Intelligent Mode Settings | off, or EyeComfort for evenings                 |
| **Brightness Optimisation**, **Motion Lighting** | General & Privacy > Power and Energy Saving   | off, so brightness holds still                  |

- **The HDMI switch is what holds 30 Hz**: it works only with Input Signal Plus off, and then 4K at
  50/60 Hz comes only as 4:2:0 (manual p. 205), which smears coloured text. Keep 30 Hz and sharp, or
  run the PC's cable straight to the TV, or use a switch that passes HDMI 2.0.
- Naming the input PC (Connected Devices > the port > Edit) offers the picture modes Graphic and
  Entertain (manual p. 143).
- RTINGS reports, in a [review](https://www.rtings.com/tv/reviews/samsung/qn90b-qled) read only as a
  search summary, that the backlight flickers at 120 Hz in some picture modes and in Game Mode.
  Leave Game Mode off. [UNVERIFIED: which mode flickers least; flicker matters for migraine]

### Screen, Windows or theme?

- **Only the screen**: the refresh rate and colour sampling, Contrast Enhancer, local dimming glow
  around bright text, the backlight's brightness, sharpening, flicker. These happen after the PC.
- **Theme and font**: ground, text, bold weight, borders, accent, in each program that has a theme.
- **Windows**: dark mode, text size and scaling, Night light for warmth. It does not change a page
  or a program that brings its own white.

So: set the screen once, then let themes do the colour. Themes alone cannot undo a screen that
redraws contrast.

## The dev vault note

`30-resources/my-screens-and-their-settings.md`, not edited from here:

- "With Input Signal Plus off, a port is limited to 60 Hz" is wrong. It gives 4K at 30 Hz in full
  colour, and 60 Hz only as 4:2:0.
- "A washed-out picture points to HDMI Black Level" is a guess stated as fact: the picture turned
  milky when Contrast Enhancer went off, which lowers contrast by itself.
- "Web summaries, not the manual" can now cite the e-Manual.

## What to apply where, once picked

- **Crowley, here** (`skills/plan-conveyor/scripts/desk.css`): the `:root` colours; the hard-coded
  `#14151b`, `#17273a`, `#2d2314`, `#4c9a5b`; borders 2px and 4px down to 1px where they only frame;
  `--line` for the open row; `font-family` on `body`, with the font file served by the page if it is
  not installed. Then `tests/browser`.
- **Herdr** (the mods' repo and the user's Windows setup, not here): a `themes/<name>.json` with the
  same values, `ui_font`, `font_weight_bold: 500`.
- **Windows Terminal** (the Windows setup): the theme's 16 colours; the font stays.

## Open questions

The theme is decision 23 and the font decision 24, both on Crowley. Nothing is built before the
answers. As one round the page hid the pictures behind a press, so they are two cards.

Decision 23 came back without a pick on 2027-01-01: the thin borders of GitHub Dimmed are liked, and
the theme waits for `plans/2027-01-01-what-vs-code-and-pycharm-did-in-2026.md`.

## Recommended direction

GitHub Dimmed with 1px borders, Atkinson Hyperlegible Next for interface text, bold at weight 500 in
Herdr.
