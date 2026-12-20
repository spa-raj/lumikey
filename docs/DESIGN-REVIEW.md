# Design review: Lumikey 0.2

A review of the GTK 4 / libadwaita app, done with three passes: design critique, a WCAG 2.1 AA accessibility audit, and a UX copy review. Fixes listed here shipped in 0.2.1.

## Design direction

Lumikey is a native GNOME/Ubuntu app, so everything except the keyboard follows libadwaita: system font, system light/dark scheme, the user's accent colour, boxed lists, combo rows and switches. The one distinctive element is the **keyboard stage**. It's a dark, physical-looking drawing of the Sequencer where every cap shows its live colour and light pools on the plate around it. The stage stays dark in light mode on purpose, because it depicts a real object. OMEN red appears only in the app icon.

## Critique

| Finding | Severity | Change |
|---|---|---|
| The stage took about 45% of the window on every tab, pushing settings below the fold | 🟡 Moderate | The stage slides away on Settings and stays on Lighting and Macros, where the keys matter |
| "Add layer" was a bare + icon, hard to find for the main action | 🟡 Moderate | Labelled "Add layer" button with an icon |
| Opening a layer showed the name field first, though choosing the effect and keys is the main job | 🟢 Minor | Order is now effect, keys, effect settings, then name |
| A whole-keyboard layer outlined all 113 keys, drowning the preview in rings | 🟢 Minor | No rings when a layer covers every key; the caption says so instead |
| Effect descriptions were developer notes ("firmware 'Ghosting'") | 🟢 Minor | Plain one-line descriptions |

What works: the live stage makes every change visible at once, onboard effects get an animated preview even though they run on the keyboard, and layers map cleanly onto libadwaita expander rows.

## Accessibility (WCAG 2.1 AA)

| # | Issue | Criterion | Severity | Change |
|---|---|---|---|---|
| 1 | Unlit key legends were 4.1:1 against the cap | 1.4.3 Contrast | 🟡 Major | Brightened to 8.6:1; lit keys stay above 6.8:1 |
| 2 | Long legends (Backspace, PrtSc) shrank to about 8 px on small windows | 1.4.4 Resize text | 🟢 Minor | 9 px minimum |
| 3 | Keys on the stage could only be picked with a mouse | 2.1.1 Keyboard | 🔴 Critical | Stage is focusable: arrow keys move between keys, Space or Enter selects, with the accent ring as focus indicator. Key groups remain as toggle buttons |
| 4 | The stage had no accessible name | 4.1.2 Name, Role, Value | 🟡 Major | Role "image" with a label explaining the keyboard controls; the focused key is announced |
| 5 | Colour buttons and icon-only buttons had no accessible names | 4.1.2 | 🟡 Major | Labelled ("Colour 1", "Remove step", …) |

Contrast check:

| Element | Ratio | Required | Pass |
|---|---|---|---|
| Unlit key legend on cap | 8.6:1 | 4.5:1 | ✅ |
| Lit legend (red / blue / white) | 7.7 / 6.8 / 11.6:1 | 4.5:1 | ✅ |
| Stage caption on stage | 7.3:1 | 4.5:1 | ✅ |
| Selection ring (default blue accent) on plate | 5.1:1 | 3:1 | ✅ |

Everything else comes from libadwaita widgets, which carry their own roles, focus handling and contrast. Not yet tested with Orca; that's the next step.

## UX copy

| Before | After | Why |
|---|---|---|
| Start service | Start Lumikey | Names the thing the user knows |
| Not saved: … | Couldn't save: … | Says what happened, in plain words |
| Delete profile? / Cancel / Delete | Delete "Gaming"? / Keep profile / Delete profile | Names the profile; buttons say what they do |
| Rename dialog button "Save" | Rename (Create, Duplicate in the other dialogs) | The button repeats the action |
| Key code 191 | Learned (key code 191) | Leads with the state the user cares about |
| No key press seen. Try again. | No key press came through in 10 seconds. Press Learn and try again. | What happened plus how to fix it |
| No layers yet. Use + to add… | No layers yet. Add a layer to light your keys: a solid colour, a wave, ripples and more. | Points at the labelled button |

Terms are used consistently: "Layers" and "Onboard effect" for the two lighting modes, "macro" and "step" for macros, "profile" everywhere.
