# Desk Approver — idle faces (design)

Approved from the two-face mockup.

## Why
When no agent needs you the screen shows a session list that isn't useful. It should be a beautiful desk clock that steps aside only when an agent needs you.

## Behaviour
- **Home is a face**: Braun-inspired analog clock (black dial, ticks, numerals, white hands, sweeping yellow second hand; no brand marks) or StandBy-style calendar (light, month grid, today circled, big decorative day numeral, time top-right). Swipe left/right switches; choice persists (NVS).
- **Interruptions**: approval request → card (as today). Any session `waiting` → session list.
- **Tap the face** → session list. List/detail return to the face after 20 s untouched when nothing is waiting.
- Small green dot on the face while any session is `running`.
- Night (22:00–07:00): backlight 25 % on the face. Face never dims to 8 %.
- Time from the Mac: deskd sends `{"t":"time","local":<epoch seconds of local wall time>}` on board-up and every 60 s; board advances with millis. Until synced, hands are hidden and the face shows "Waiting for Mac".

## Approaches
1. **Native LVGL (chosen)** — dial pre-rendered once to a PSRAM canvas, hands as anti-aliased `lv_line`s, ~20 fps second-hand sweep; calendar laid out live.
2. Rotated hand images — prettier shapes, too slow to rotate per frame on this chip.
3. Mac-rendered frames over serial — too slow, dies when Mac sleeps.

## Builder's calls
Exact colours and sizes; digits-only Geist Medium ~220 px for the calendar numeral; frame rate fallback to 4 Hz ticking if 20 fps sweep costs too much.
