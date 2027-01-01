---
status: in-progress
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

The criteria, the eight candidates, who uses them and what Nerd Font icons need are in
[which-ui-font](../docs/which-ui-font.md). The eight are on decision 24, four as options and four by
name; the advice is that it is a matter of taste.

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

- **Crowley, here** (`skills/plan-conveyor/scripts/desk.css`): the colours are applied (2027-01-01),
  all named in `:root`, with 1px frames and the open row told by a grey ground with no frame. From
  the theme: ground #121314, panel #191a1b, popup #202122, selected row #2c2d2e, text #bfbfbf, quiet
  #8c8c8c, lines #2a2b2c. Accent #a7b4c6 (on it #121314), picked #333536, stronger border #333536,
  as in the Herdr theme the user runs (`vscode-2026-dark.json`, sent by herdr-tsukimori). Hold
  #d8be87 and done #a6bd91 are that theme's yellow and green; the other picked tint #2d2314 is
  Crowley's. Text is Atkinson Hyperlegible Next, then Geist, then the system's, both served from
  `scripts/fonts/` with their licences; monospace is Cascadia where installed.
- **Herdr** (the mods' repo and the user's Windows setup, not here): a `themes/<name>.json` with the
  same values, `ui_font`, `font_weight_bold: 500`. `ui_font` takes no fallback list, so a mod that
  draws Nerd Font icons in its text would need a patched font (by the source, not seen on screen).
- **Windows Terminal** (the Windows setup): the theme's 16 colours; the font stays.

## Open questions

Left: the user's verdict on the colours and font on Crowley.

Decision 23 came back without a pick on 2027-01-01: the thin borders of GitHub Dimmed are liked. It
is asked again with VS Code's two dark themes, measured in `docs/vscode-and-pycharm-in-2026.md`.

[DECISION: 2027-01-01, decision 23, answered C: Crowley takes VS Code's newest dark theme, 2026
Dark, with thin borders. Applied together with the font, once decision 24 is answered.]

[DECISION: 2027-01-01, head office: Crowley's colours are applied without waiting for the font.]

[DECISION: 2027-01-01, the user, on 2026 Dark tried in Herdr, as the head office passed it on: "i
didn't like the colors at all. the grays and darker backgrounds were nice though". So only its
grounds, greys, text and thin borders are taken; no saturated VS Code colour.] Of the mix with Herdr
graphite's softer colours they said "it looks better now".

[DECISION: 2027-01-01, the user in chat, on the font (decision 24), as the head office passed it on:
"let's try atkinson. the fallback is geist [...] atkinson is more legible".]

## Recommended direction

The grounds, greys and 1px lines of VS Code 2026 Dark, the softer colours of Herdr's graphite,
Atkinson Hyperlegible Next then Geist for text, Cascadia for monospace; bold at weight 500 in Herdr.
