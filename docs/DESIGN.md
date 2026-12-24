# Design

How the page looks and why, so a change starts from decisions already made. The colours live in `:root` in web/style.css; this file says how to use them.

## What the owner likes
- Calm and simple. Information spread out, not squeezed into one screen or a dense dashboard.
- Normal scrolling. No scroll effects, and no animation beyond small fades and the drawn balls appearing.
- Soft accents. Bright teal was "too bold".
- Real black in dark mode and warm cream in light mode, following the device's setting.
- Each device's own system font. No web fonts, no serif headlines.

## Tried and dropped
All on September 24, 2026, within two hours, before the page came back to cards:
- an editorial look with serif headlines
- an Apple-style page of scrolling sections
- a one-screen dashboard with a comparison table and a single chart

Later, full-width charts stacked one above the other (October 7) went back to side by side a day later. Redesigns were turned down as "too similar", "too complicated" or "too bold", so show clearly different mockups side by side and let the owner pick before changing the code.

## Colour
| Use | Light | Dark |
|---|---|---|
| Background | `#f5f1e8` cream | `#000000` true black |
| Card | `#fcfaf5` | `#101011` |
| Text, secondary, caption | `#1d1b17`, `#5f594f`, `#726c63` | `#f5f5f7`, `#a1a1a6`, `#808084` |
| Lotto Max (sage) | `#4d7d6b` | `#a9cbbc` |
| Lotto 6/49 (sand) | `#a9693a` | `#e2c393` |

- One accent per game, everywhere it appears: name, bar, value, chart line, simulator. Nothing else is coloured except status (green, amber, red).
- Chart lines are brighter above the minimum and softer below it, changing exactly at the line. Keep the two shades close.
- Every caption stays at 4.5:1 contrast or better on every background.

## Layout, top to bottom
1. The verdict: one big sentence, the two games as bars, the minimum as a dashed tick.
2. Big prizes / All prizes.
3. The two game cards side by side, the better one first.
4. The two charts side by side.
5. Try a draw.

Cards have 22px corners (18px in the pairs on phones). The pairs stay side by side on a phone: rows stack and type shrinks instead. The page is at most 1000px wide, and the verdict and simulator 640px.

## Words
- Short, plain sentences. A heading says the answer ("Play Lotto Max", "Skip for now").
- Money to the cent per $1; jackpots as $85M.
- One explanation line under a heading at most. When the page felt dense, the fix was fewer words.
